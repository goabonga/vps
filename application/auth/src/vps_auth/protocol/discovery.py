# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the provider says of itself (OpenID Connect Discovery, 3 and RFC 8414, 2)."""

from vps_auth.protocol.clients import DEVICE_GRANT, SCOPES
from vps_auth.protocol.tokens import ALGORITHM, CLASSES


def document(
    issuer: str, devices: bool = False, challenge: bool = False
) -> dict[str, object]:
    """Only what is really there. Introspection is not on the Internet: it is not named."""
    methods = ["client_secret_basic", "client_secret_post"]
    grants = ["authorization_code", "refresh_token"]
    more: dict[str, object] = {}
    if devices:
        # RFC 8628, 4. Its clients have no secret.
        methods, grants = [*methods, "none"], [*grants, DEVICE_GRANT]
        more["device_authorization_endpoint"] = f"{issuer}/device_authorization"
    if challenge:
        # OAuth 2.0 for First-Party Applications (draft 04), 8.
        more["authorization_challenge_endpoint"] = f"{issuer}/authorize-challenge"
    return {
        **more,
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/authorize",
        "token_endpoint": f"{issuer}/token",
        "userinfo_endpoint": f"{issuer}/userinfo",
        "jwks_uri": f"{issuer}/jwks.json",
        "revocation_endpoint": f"{issuer}/revoke",
        "end_session_endpoint": f"{issuer}/logout",
        "scopes_supported": list(SCOPES),
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": grants,
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": [ALGORITHM],
        "token_endpoint_auth_methods_supported": methods,
        "revocation_endpoint_auth_methods_supported": methods,
        "code_challenge_methods_supported": ["S256"],
        "prompt_values_supported": ["none", "login", "consent", "select_account"],
        "acr_values_supported": list(CLASSES),
        "claims_supported": [
            *(
                "iss",
                "sub",
                "aud",
                "exp",
                "iat",
                "auth_time",
                "nonce",
                "sid",
                "amr",
                "acr",
            ),
            *("email", "email_verified", "roles"),
        ],
        "claims_parameter_supported": False,
        "request_parameter_supported": False,
        # True when it is not said.
        "request_uri_parameter_supported": False,
        "backchannel_logout_supported": True,
        "backchannel_logout_session_supported": True,
        # RFC 9207, 3.
        "authorization_response_iss_parameter_supported": True,
    }
