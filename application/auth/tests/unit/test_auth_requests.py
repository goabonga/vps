# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The rules of the authorization request, without HTTP nor database."""

import base64
import string
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from hypothesis import given
from hypothesis import strategies as st

from vps_auth.protocol.authorization import (
    AuthorizationRequest,
    Returned,
    SignedIn,
    check,
    needs_consent,
    needs_sign_in,
)
from vps_auth.protocol.clients import Client, authenticate, digest, read_basic
from vps_auth.protocol.errors import ProtocolError, Untrusted
from vps_auth.protocol.parameters import decode, read
from vps_auth.protocol.pkce import challenge_of, check_challenge, check_verifier
from vps_auth.protocol.redirects import (
    add_parameters,
    check_registered,
    is_registered,
)

BACK = "https://app.test/back"
SECRET = "a" * 43
VERIFIER = "v" * 43
APP = Client("app", "App", digest(SECRET), frozenset({BACK}))
OURS = Client("ours", "Ours", digest(SECRET), frozenset({BACK}), first_party=True)
CLIENTS = {"app": APP, "ours": OURS}
VALID = {
    "client_id": "app",
    "redirect_uri": BACK,
    "response_type": "code",
    "scope": "openid email",
    "state": "state",
    "nonce": "nonce",
    "code_challenge": challenge_of(VERIFIER),
    "code_challenge_method": "S256",
}


def request(**changed: str) -> AuthorizationRequest:
    return check({**VALID, **changed}, CLIENTS)


def test_a_valid_request_is_read() -> None:
    read = request(max_age="60", prompt="login consent")

    assert (read.client, read.redirect_uri) == (APP, BACK)
    assert read.scopes == ("email", "openid")
    assert (read.state, read.nonce, read.max_age) == ("state", "nonce", 60)
    assert read.prompts == {"login", "consent"}


@pytest.mark.parametrize(
    "changed",
    [
        {"client_id": "unknown"},
        {"client_id": ""},
        {"redirect_uri": ""},
        {"redirect_uri": f"{BACK}/"},
        {"redirect_uri": f"{BACK}?more=1"},
        {"redirect_uri": f"{BACK}/../back"},
        {"redirect_uri": "https://APP.test/back"},
        {"redirect_uri": "https://app.test:443/back"},
        {"redirect_uri": "https://app.test@evil.test/back"},
        {"redirect_uri": "https://evil.test/back"},
    ],
)
def test_the_browser_never_goes_to_an_unknown_address(changed: dict[str, str]) -> None:
    """RFC 6749, 4.1.2.1 and RFC 9700, 4.1.3."""
    with pytest.raises(Untrusted):
        request(**changed)


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"response_type": "id_token"}, "unsupported_response_type"),
        ({"response_type": "code id_token"}, "unsupported_response_type"),
        ({"response_mode": "fragment"}, "invalid_request"),
        ({"scope": "email"}, "invalid_scope"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"code_challenge": VERIFIER[:-1]}, "invalid_request"),
        ({"prompt": "none login"}, "invalid_request"),
        ({"prompt": "unknown"}, "invalid_request"),
        ({"max_age": "-1"}, "invalid_request"),
        ({"max_age": "1.5"}, "invalid_request"),
        ({"max_age": "\u0661"}, "invalid_request"),
        ({"nonce": "a\nb"}, "invalid_request"),
        ({"request": "a.b.c"}, "request_not_supported"),
        ({"request_uri": "https://app.test"}, "request_uri_not_supported"),
        ({"registration": "{}"}, "registration_not_supported"),
    ],
)
def test_the_other_errors_go_back_to_the_client(
    changed: dict[str, str], code: str
) -> None:
    with pytest.raises(Returned) as error:
        request(**changed)
    assert (error.value.code, error.value.redirect_uri) == (code, BACK)
    assert error.value.state == "state"


@pytest.mark.parametrize("missing", ["code_challenge", "code_challenge_method"])
def test_pkce_is_required(missing: str) -> None:
    """RFC 9700, 2.1.1. Without a method, RFC 7636 means "plain"."""
    without = {name: value for name, value in VALID.items() if name != missing}
    with pytest.raises(Returned, match="code_challenge"):
        check(without, CLIENTS)


def test_an_unknown_parameter_is_ignored() -> None:
    """RFC 6749, 3.1."""
    assert request(unknown="value") == request()


def test_an_unknown_scope_is_ignored() -> None:
    assert request(scope="openid admin").scopes == ("openid",)


def test_a_repeated_parameter_is_an_error() -> None:
    """RFC 6749, 3.1: else two programs may each read another value."""
    with pytest.raises(ProtocolError, match="repeated"):
        decode("client_id=app&client_id=other")
    with pytest.raises(ProtocolError, match="repeated"):
        decode("client_id=&client_id=app")


def test_a_parameter_without_a_value_is_absent() -> None:
    assert decode("state=&nonce=1") == {"nonce": "1"}


@pytest.mark.parametrize("content", ["a=%ff", "a=%00", "a=" + "b" * 9000])
def test_what_cannot_be_read_is_an_error(content: str) -> None:
    with pytest.raises(ProtocolError):
        decode(content)


def test_there_are_not_too_many_parameters() -> None:
    with pytest.raises(ProtocolError, match="too many"):
        read((str(number), "1") for number in range(100))


@given(st.text(max_size=300))
def test_any_text_is_read_or_refused(content: str) -> None:
    try:
        found = decode(content)
    except ProtocolError:
        return
    assert all(found.values())


@given(
    st.dictionaries(
        st.sampled_from(sorted({*VALID, "prompt", "max_age", "response_mode"})),
        st.text(max_size=60),
    )
)
def test_any_request_is_accepted_whole_or_refused(changed: dict[str, str]) -> None:
    """Nothing but the three known errors, and never an address that is not declared."""
    try:
        read = check({**VALID, **changed}, CLIENTS)
    except Returned as error:
        assert error.redirect_uri == BACK
        assert error.state is None or error.state.isprintable()
    except Untrusted:
        assert changed.keys() & {"client_id", "redirect_uri"}
    else:
        assert read.redirect_uri == BACK
        assert "openid" in read.scopes


@given(st.text(alphabet=string.printable, max_size=80))
def test_only_the_declared_address_is_accepted(uri: str) -> None:
    assert is_registered(uri, APP.redirect_uris) == (uri == BACK)


@given(st.integers(0, len(BACK)), st.sampled_from("/.@\\#?:%* \t\n\x00aA0"))
def test_one_more_character_makes_another_address(place: int, added: str) -> None:
    assert not is_registered(BACK[:place] + added + BACK[place:], APP.redirect_uris)


@pytest.mark.parametrize(
    "uri",
    [
        "",
        "/back",
        "//app.test/back",
        "http://app.test/back",
        "http://localhost.evil.test/back",
        "javascript:alert(1)",
        "data:text/html,a",
        "app://back",
        "https://app.test/back#part",
        "https://app.test/*",
        "https://*.app.test/back",
        "https://user:pass@app.test/back",
        "https://app.test\\@evil.test/back",
        "https://app.test/a b",
        "https://app.test/\n",
        "https://app.test:port/back",
        "https://[app.test/back",
    ],
)
def test_a_client_cannot_declare_another_kind_of_address(uri: str) -> None:
    with pytest.raises(ValueError, match="'"):
        check_registered(uri)


@pytest.mark.parametrize(
    "uri", [BACK, f"{BACK}?a=b", "http://localhost:8001/a", "http://127.0.0.1:1/"]
)
def test_what_a_client_can_declare(uri: str) -> None:
    assert check_registered(uri) == uri


@given(st.text(alphabet=string.printable, min_size=1), st.booleans())
def test_what_is_added_is_read_as_it_was(state: str, query: bool) -> None:
    uri = add_parameters(f"{BACK}?kept=1" if query else BACK, {"state": state})
    parts = urlsplit(uri)
    found = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
    assert found == {**({"kept": ["1"]} if query else {}), "state": [state]}
    assert (parts.netloc, parts.path, parts.fragment) == ("app.test", "/back", "")


def test_the_example_of_rfc_7636() -> None:
    """Appendix B."""
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert challenge_of(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.mark.parametrize(
    ("verifier", "code"),
    [
        (None, "invalid_request"),
        ("short", "invalid_request"),
        ("v" * 129, "invalid_request"),
        ("v" * 42 + "é", "invalid_request"),
        ("w" * 43, "invalid_grant"),
        (challenge_of(VERIFIER), "invalid_grant"),
    ],
)
def test_another_verifier_is_refused(verifier: str | None, code: str) -> None:
    with pytest.raises(ProtocolError) as error:
        check_verifier(verifier, challenge_of(VERIFIER))
    assert error.value.code == code


def test_the_verifier_of_the_challenge_is_accepted() -> None:
    check_verifier(VERIFIER, check_challenge(challenge_of(VERIFIER), "S256"))


def basic(name: str, secret: str) -> str:
    return "Basic " + base64.b64encode(f"{name}:{secret}".encode()).decode()


def test_a_client_proves_who_it_is_in_one_way() -> None:
    form = {"client_id": "app", "client_secret": SECRET}

    assert authenticate(CLIENTS, None, form) is APP
    assert authenticate(CLIENTS, basic("app", SECRET), {}) is APP
    with pytest.raises(ProtocolError, match="two ways"):
        authenticate(CLIENTS, basic("app", SECRET), form)
    with pytest.raises(ProtocolError, match="client_id"):
        authenticate(CLIENTS, basic("app", SECRET), {"client_id": "ours"})


@pytest.mark.parametrize(
    ("header", "form"),
    [
        (None, {}),
        (None, {"client_id": "app"}),
        (None, {"client_id": "app", "client_secret": "b" * 43}),
        (None, {"client_id": "app", "client_secret": digest(SECRET)}),
        (None, {"client_id": "unknown", "client_secret": SECRET}),
        (basic("app", ""), {}),
        (basic("unknown", ""), {}),
        ("Basic", {}),
        ("Basic ???", {}),
        ("Bearer token", {"client_id": "app", "client_secret": SECRET}),
    ],
)
def test_who_does_not_prove_it_is_refused(
    header: str | None, form: dict[str, str]
) -> None:
    with pytest.raises(ProtocolError) as error:
        authenticate(CLIENTS, header, form)
    assert (error.value.code, error.value.status) == ("invalid_client", 401)


def test_the_secret_of_basic_is_encoded_as_in_a_form() -> None:
    """RFC 6749, 2.3.1."""
    assert read_basic(basic("app", urlencode({"": "a:b %é"})[1:])) == ("app", "a:b %é")


@pytest.mark.parametrize(
    "changed",
    [
        {"id": "App"},
        {"id": ""},
        # A device has no secret, no address, and is never accepted without a question.
        {"device": True},
        {"device": True, "redirect_uris": frozenset(), "secret_digest": "a"},
        {"device": True, "redirect_uris": frozenset(), "first_party": True},
        {"redirect_uris": frozenset({"https://app.test/*"})},
        {"post_logout_redirect_uris": frozenset({"http://app.test"})},
        {"backchannel_logout_uri": "http://app.test"},
        {"scopes": frozenset({"admin"})},
    ],
)
def test_a_client_that_would_be_weak_is_refused(changed: dict[str, object]) -> None:
    valid: dict[str, object] = {
        "id": "app",
        "name": "App",
        "secret_digest": "",
        "redirect_uris": frozenset({BACK}),
    }
    with pytest.raises(ValueError, match="."):
        Client(**{**valid, **changed})  # type: ignore[arg-type]


def test_when_the_user_signs_in() -> None:
    """OpenID Connect Core, 3.1.2.1 and 3.1.2.3."""
    now, since = 1000, SignedIn("me", 900)

    assert needs_sign_in(request(), None, now)
    assert not needs_sign_in(request(), since, now)
    assert needs_sign_in(request(prompt="login"), since, now)
    assert needs_sign_in(request(max_age="99"), since, now)
    assert not needs_sign_in(request(max_age="100"), since, now)
    assert needs_sign_in(request(), since, now, hinted="other")
    assert not needs_sign_in(request(), since, now, hinted="me")


def test_when_the_user_consents() -> None:
    everything = frozenset({"openid", "email"})

    assert needs_consent(request(), frozenset())
    assert needs_consent(request(), frozenset({"openid"}))
    assert not needs_consent(request(), everything)
    assert needs_consent(request(prompt="consent"), everything)
    assert not needs_consent(request(client_id="ours"), frozenset())
    assert needs_consent(request(client_id="ours", prompt="consent"), everything)
