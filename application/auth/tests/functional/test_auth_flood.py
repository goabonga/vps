# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Many requests at the same time: who is known here, and the programs, are still answered."""

import re
import socket
import threading
import time
from base64 import b64encode
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth_sockets import FORM, Serve, ask, connect, is_open, rest
from auth_world import ISSUER, ME, PASSWORD, SECRETS, TOOL, Browser, World
from sqlalchemy.exc import OperationalError

from vps_auth.main import create
from vps_auth.sending import Sender
from vps_auth.service import Service
from vps_auth.watch import CROWD
from vps_auth.web import challenge, connections, lines
from vps_auth.web.context import PLACE

OTHER, HELD = "other@mail.test", "/held"


class Crowd:
    """Requests whose answer waits for the test, and a server with a few places."""

    def __init__(self, world: World, serve: Serve) -> None:
        self.world, self.free = world, threading.Event()
        world.public.add_api_route(HELD, lambda: self.free.wait(20))
        self.port = serve(world.public, 200)
        self.pool = ThreadPoolExecutor(40)
        self.asked: list[Future[int]] = []

    def come(self, *addresses: str, more: str = "") -> None:
        for address in addresses:
            head = f"X-Forwarded-For: {address}\r\n{more}"
            self.asked.append(self.pool.submit(ask, self.port, HELD, head))
        time.sleep(0.3)

    def answers(self) -> list[int]:
        """Of the ones that ended."""
        return [item.result() for item in self.asked if item.done()]


@pytest.fixture
def few(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(connections, "PAGES", (2, 4))
    monkeypatch.setattr(connections, "PROGRAMS", (2, 4))
    monkeypatch.setattr(connections, "KNOWN", (3, 4))
    # The ones that wait are still there at the end of a test, on a slow machine too.
    monkeypatch.setattr(lines, "WAITS", 25.0)


@pytest.fixture
def crowd(few: None, make_world: Callable[..., World], serve: Serve) -> Iterator[Crowd]:
    world = make_world()
    world.open_account()
    made = Crowd(world, serve)
    yield made
    made.free.set()
    made.pool.shutdown()


def cookies(browser: Browser) -> str:
    return "; ".join(f"{name}={value}" for name, value in browser.cookies.items())


def post(port: int, path: str, content: str, more: str) -> bytes:
    size = f"Content-Length: {len(content)}\r\nConnection: close\r\n"
    head = f"POST {path} HTTP/1.1\r\nHost: a.test\r\n{FORM}{size}{more}\r\n"
    return rest(connect(port, head + content))


def waits(opened: Any) -> bool:
    """No byte of an answer came."""
    opened.setblocking(False)
    try:
        opened.recv(1, socket.MSG_PEEK)
    except BlockingIOError:
        return True
    except ConnectionError:
        pass
    return False


def strangers(count: int) -> list[str]:
    return [f"198.51.100.{number}" for number in range(count)]


def test_the_files_of_the_pages_come_whole(
    make_world: Callable[..., World], serve: Serve
) -> None:
    """Behind the gateway, from a real server: it listens to the caller while it sends a file."""
    folder = Path(connections.__file__).parent / "assets"
    files = {path.name: path.read_bytes() for path in folder.iterdir()}
    assert {"style.css", "passkeys.js"} <= files.keys()
    address = f"http://127.0.0.1:{serve(make_world().public, 200)}"
    headers = {"X-Forwarded-For": "192.0.2.9"}
    with httpx.Client(base_url=address, headers=headers) as client:
        for name, content in list(files.items()) * 10:
            assert client.get(f"/assets/{name}").content == content
            size = client.head(f"/assets/{name}").headers["content-length"]
            assert int(size) == len(content)


def test_a_flood_of_strangers_leaves_who_is_known_here(crowd: Crowd) -> None:
    known = cookies(crowd.world.signed_in())
    crowd.come(*strangers(6))
    from_new = "X-Forwarded-For: 192.0.2.50\r\n"
    refused = rest(
        connect(crowd.port, f"GET /account HTTP/1.1\r\nHost: a.test\r\n{from_new}\r\n")
    )
    assert b" 503 " in refused.partition(b"\r\n")[0]
    assert b"\r\nretry-after: 2\r\n" in refused.lower()
    # The same address, with the browser where somebody signed in.
    assert ask(crowd.port, "/account", f"{from_new}Cookie: {known}\r\n") == 200
    # What everybody reads.
    for path in ("/jwks.json", "/.well-known/openid-configuration"):
        assert ask(crowd.port, path, from_new) == 200
    # And the servers of the applications, in both ways to prove who they are.
    use = "grant_type=authorization_code&code=unknown&redirect_uri=a&code_verifier=b"
    pair = b64encode(f"app:{SECRETS['app']}".encode()).decode()
    basic = f"{from_new}Authorization: Basic {pair}\r\n"
    in_form = f"{use}&client_id=app&client_secret={SECRETS['app']}"
    for content, more in ((use, basic), (in_form, from_new)):
        assert b"invalid_grant" in post(crowd.port, "/token", content, more)
    assert crowd.answers() == []


def test_a_slow_server_of_emails_keeps_no_page(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The place is free once the answer has left, whatever the email takes."""
    world = crowd.world
    sent: list[str] = []

    def send(_: Any, to: str, *__: str) -> None:
        crowd.free.wait(20)
        sent.append(to)

    monkeypatch.setattr(type(world.mailbox), "send", send)
    world.delivers = False
    sender = Sender(world.service)
    sender.start()
    browser = world.browser()
    csrf = re.findall(r'name="csrf" value="(\w+)"', browser.get("/sign-up").text)[0]
    more = f"Cookie: {cookies(browser)}\r\nOrigin: {ISSUER}\r\n"
    # Three times more than there are places.
    for number in range(6):
        head = f"X-Forwarded-For: 198.51.100.{number}\r\n{more}"
        content = f"csrf={csrf}&email=a{number}%40mail.test"
        assert b" 200 " in post(crowd.port, "/sign-up", content, head)[:20]
    since = time.monotonic()
    assert ask(crowd.port, "/sign-in", "X-Forwarded-For: 192.0.2.50\r\n") == 200
    assert time.monotonic() - since < 5 and not sent
    crowd.free.set()
    until = time.monotonic() + 20
    while len(sent) < 6 and time.monotonic() < until:
        time.sleep(0.05)
    sender.stop()
    assert len(sent) == 6


def test_a_flood_of_programs_leaves_the_applications(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a right secret, they only wait for one another."""
    monkeypatch.setattr(Service, "throttle_address", lambda *_: crowd.free.wait(20))
    use = "grant_type=authorization_code&code=a&redirect_uri=a&code_verifier=b"

    def ask_as(address: str, secret: str) -> bytes:
        more = f"X-Forwarded-For: {address}\r\n"
        content = f"{use}&client_id=app&client_secret={secret}"
        return post(crowd.port, "/token", content, more)

    wrong = [crowd.pool.submit(ask_as, address, "no") for address in strangers(8)]
    time.sleep(0.3)
    assert sum(item.done() for item in wrong) == 2
    assert b"invalid_grant" in ask_as("192.0.2.50", SECRETS["app"])
    assert ask(crowd.port, "/sign-in") == 200
    crowd.free.set()
    assert sum(b"invalid_client" in item.result() for item in wrong) == 6


def test_people_do_not_wait_behind_the_server_that_calls_for_them(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On the page of an application: each one has the places of their own address."""
    known: Any = crowd.world.service.settings.clients
    known["ours"] = replace(known["ours"], authorization_challenge=True)
    monkeypatch.setattr(connections, "PAGES_FOR_ONE", 1)
    monkeypatch.setattr(challenge, "read_call", lambda *_: crowd.free.wait(20))

    def ask_for(person: str, secret: str = SECRETS["ours"]) -> bytes:
        content = f"client_id=ours&client_secret={secret}&client_address={person}"
        more = "X-Forwarded-For: 192.0.2.50\r\n"
        return post(crowd.port, "/authorize-challenge", content, more)

    first = crowd.pool.submit(ask_for, "198.51.100.7")
    time.sleep(0.3)
    assert b" 429 " in ask_for("198.51.100.7").partition(b"\r\n")[0]
    second = crowd.pool.submit(ask_for, "198.51.100.8")
    # Without the secret, whoever it names, it is the one that calls.
    wrong = [crowd.pool.submit(ask_for, f"198.51.100.{n}", "no") for n in range(8)]
    time.sleep(0.3)
    assert not first.done()
    assert not second.done()
    # The lines of the programs are another one: the same server still gets its tokens.
    more = "X-Forwarded-For: 192.0.2.50\r\n"
    use = f"grant_type=refresh_token&refresh_token=a&client_id=ours&client_secret={SECRETS['ours']}"
    assert b"invalid_grant" in post(crowd.port, "/token", use, more)
    crowd.free.set()
    for item in (first, second, *wrong):
        item.result()


def test_one_address_has_a_few_requests_at_the_same_time(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "PAGES_FOR_ONE", 3)
    crowd.come(*["198.51.100.7"] * 5)
    assert crowd.answers() == [429, 429]
    # Somebody else waits for one place, not behind all of them.
    crowd.come("198.51.100.8")
    crowd.free.set()
    assert [item.result() for item in crowd.asked].count(200) == 4


def test_a_large_network_is_one_caller(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Who has a /48 has 65536 networks of a home: together, four times what one has."""
    monkeypatch.setattr(connections, "PAGES_FOR_ONE", 1)
    crowd.come(*[f"2001:db8:7:{number:x}::1" for number in range(6)])
    assert crowd.answers() == [429, 429]
    crowd.come("2001:db8:8::1")
    assert crowd.answers() == [429, 429]


def test_who_sends_slowly_keeps_no_place(crowd: Crowd) -> None:
    head = "POST /sign-in HTTP/1.1\r\nHost: a.test\r\nContent-Length: 90\r\n"
    slow = [
        connect(crowd.port, f"{head}{FORM}X-Forwarded-For: {address}\r\n\r\ncsrf=")
        for address in strangers(10)
    ]
    time.sleep(0.3)
    assert ask(crowd.port, "/sign-in") == 200
    for item in slow:
        item.close()


def slow_body(port: int, address: str) -> Any:
    """The head comes, the body does not."""
    head = "POST /sign-in HTTP/1.1\r\nHost: a.test\r\nContent-Length: 90\r\n"
    return connect(port, f"{head}{FORM}X-Forwarded-For: {address}\r\n\r\ncsrf=")


def test_bodies_that_do_not_come_leave_for_the_next_ones(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "MOST_SENDING", 6)
    monkeypatch.setattr(connections, "SENDING_FOR_ONE", 3)
    many = [slow_body(crowd.port, "198.51.100.1") for _ in range(5)]
    time.sleep(0.2)
    # Refused at once, before the body.
    assert sorted(is_open(item) for item in many) == [False] * 2 + [True] * 3
    others = [slow_body(crowd.port, address) for address in strangers(20)[2:]]
    time.sleep(0.2)
    open_ones = [is_open(item) for item in [*many, *others]]
    assert open_ones == [False] * 17 + [True] * 6
    # A real form comes whole.
    browser = "X-Forwarded-For: 192.0.2.9\r\n"
    assert b" 403 " in post(crowd.port, "/sign-in", "csrf=a", browser).split(b"\r\n")[0]
    for item in (*many, *others):
        item.close()


def test_what_is_left_without_an_answer_is_always_a_small_number(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A proxy only lets some requests wait for one service: past them, it refuses everybody."""
    monkeypatch.setattr(connections, "MOST_SENDING", 20)
    addresses = strangers(60)
    left = []
    for path in (HELD, "/jwks.json"):
        for address in addresses:
            head = (
                f"GET {path} HTTP/1.1\r\nHost: a.test\r\nX-Forwarded-For: {address}\r\n"
            )
            left.append(connect(crowd.port, head + "\r\n"))
    left += [slow_body(crowd.port, address) for address in addresses]
    # The two places of the pages, the four that wait, and the bodies on their way.
    deadline = time.monotonic() + 4
    while (kept := sum(waits(item) for item in left)) > 2 + 4 + 20:
        assert time.monotonic() < deadline, kept
        time.sleep(0.1)
    for item in left:
        item.close()


def test_the_ones_that_wait_for_their_turn_do_not_fill_the_port(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "TOGETHER", 1)
    crowd.world.limit(requests_a_second=1)
    monkeypatch.setattr(connections, "MOST_LATE", 2)
    one = "X-Forwarded-For: 198.51.100.7\r\n"
    with ThreadPoolExecutor(6) as pool:
        asked = pool.map(lambda _: ask(crowd.port, "/jwks.json", one), range(6))
        assert sorted(asked) == [200, 200, 200, 429, 429, 429]


def test_a_known_account_has_a_few_places_for_all_its_browsers(crowd: Crowd) -> None:
    """A copy of the cookie, or many sign-ins, give no more than one."""
    world = crowd.world
    world.open_account(OTHER)
    made = [cookies(world.signed_in()) for _ in range(6)]
    other = cookies(world.signed_in(OTHER))
    crowd.come(*strangers(6))
    # Three with a place and one that waits: the account has four, and the next ones are
    # strangers.
    for number, known in enumerate(made):
        crowd.come(f"192.0.2.{number}", more=f"Cookie: {known}\r\n")
    assert crowd.answers() == [503, 503]
    # The next free place is for somebody else before it is for the fourth one.
    head = f"X-Forwarded-For: 192.0.2.60\r\nCookie: {other}\r\n"
    late = crowd.pool.submit(ask, crowd.port, "/account", head)
    time.sleep(0.2)
    assert not late.done()
    crowd.free.set()
    assert late.result() == 200


def place_in(browser: Browser) -> str | None:
    place: str | None = browser.cookies.get(PLACE)
    return place


def test_only_a_sign_in_gives_a_place(world: World) -> None:
    stranger = world.browser()
    code = world.call("/device_authorization", TOOL, scope="openid").json()["user_code"]
    for path in ("/sign-in", "/sign-up", "/recover", "/jwks.json"):
        stranger.get(path)
    stranger.submit("/sign-in", email=ME, password="wrong")
    stranger.submit("/recover", email=ME)
    stranger.submit("/sign-up", email=ME)
    stranger.get(f"/device?user_code={code}")
    assert place_in(stranger) is None

    browser = world.signed_in()
    secret = world.add_totp(browser)
    half = world.browser()
    half.submit("/sign-in", email=ME, password=PASSWORD)
    assert place_in(half) is None
    world.clock.advance(minutes=1)
    half.submit("/second-factor", code=world.code(secret))
    assert place_in(half)


def test_a_place_cannot_be_made_nor_kept_for_ever(crowd: Crowd) -> None:
    world = crowd.world
    browser = world.signed_in()
    right = place_in(browser)
    assert right
    name, until, proof = right.split("-")
    crowd.come(*strangers(6))

    def is_known(place: str) -> bool:
        more = f"X-Forwarded-For: 192.0.2.9\r\nCookie: {PLACE}={place}\r\n"
        return ask(crowd.port, "/recover", more) == 200

    assert is_known(right)
    later = str(int(until) + 1)
    wrong = [
        *(
            "",
            "-",
            "--",
            "a",
            f"{name}-{until}",
            f"{name}-{until}-",
            f"{name}--{proof}",
        ),
        *(f"{name}-{later}-{proof}", f"{'0' * 32}-{until}-{proof}", f"{right}0"),
        *(f"{name}-{until}-{'0' * 64}", f"{name}-a-{proof}", f"{name}-{until}-\u00e9"),
    ]
    assert not any(is_known(place) for place in wrong)
    # It opens nothing.
    alone = world.browser()
    alone.cookies.set(PLACE, right)
    assert alone.get("/account").headers["location"] == "/sign-in"
    world.clock.advance(days=91)
    assert not is_known(right)


def test_who_is_known_does_not_wait_for_the_database_of_the_others(
    world: World,
) -> None:
    """The connections of the strangers are all taken: here, they give an error."""

    class Taken:
        def __call__(self) -> Any:
            raise OperationalError("SELECT", {}, Exception("taken"))

        begin = __call__

    busy: Any = Taken()
    keyring = world.public.state.keyring
    strangers = replace(world.service, sessions=busy)
    known = world.signed_in()
    world.public = create(strangers, keyring, kept=world.service)
    again = world.browser()
    again.cookies = known.cookies
    assert again.get("/account").status_code == 200
    answer = world.call("/token", "app", grant_type="authorization_code", code="a")
    assert answer.status_code == 400
    refused = world.browser().submit("/recover", email=ME)
    assert refused.status_code == 503
    assert refused.headers["retry-after"] == "2"


def test_who_tried_too_many_times_is_told_when_to_come_back(world: World) -> None:
    for _ in range(61):
        refused = world.browser().get("/link?token=wrong")
    assert refused.status_code == 429 and refused.headers["retry-after"] == "60"


def test_requests_without_a_place_are_an_attack(
    crowd: Crowd, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "CROWD", replace(CROWD, times=5))
    crowd.come(*strangers(6))
    assert crowd.world.service.watch.attacks(CROWD) == 0
    crowd.come(*strangers(12)[6:])
    # Six have a place, or wait. The others are refused at once.
    assert crowd.answers().count(503) >= 6
    assert crowd.world.service.watch.attacks(CROWD) == 1
