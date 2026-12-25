# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is asked of Hugging Face about a Space: its state, its start and its pause.

The routes and the states are the ones of huggingface_hub 2.8.0, which would bring more than a
small service needs. Nothing of the answers goes in a message but the state and the status.
"""

from dataclasses import dataclass

import httpx

# The machine runs, or is about to: it may be billed.
RUNNING = "RUNNING"
UP = {"RUNNING", "RUNNING_BUILDING", "RUNNING_APP_STARTING", "APP_STARTING"}
BROKEN = {"NO_APP_FILE", "CONFIG_ERROR", "BUILD_ERROR", "RUNTIME_ERROR", "DELETING"}
OFF = {"PAUSED", "STOPPED", "SLEEPING"} | BROKEN

TIMEOUT = 10


class HubError(Exception):
    """final: asking again would change nothing."""

    def __init__(self, message: str, final: bool = False, status: int = 0) -> None:
        super().__init__(message)
        self.final = final
        self.status = status


@dataclass(frozen=True)
class Runtime:
    stage: str
    # None while the Space is paused.
    hardware: str | None
    requested: str | None
    sleeps_after: int | None

    @property
    def off(self) -> bool:
        """Nothing is billed. A state that is not known is believed to be billed."""
        return self.stage in OFF


class Hub:
    def __init__(self, client: httpx.Client, url: str, token: str) -> None:
        self.client = client
        self.url = url
        self.token = token

    def call(
        self, method: str, repository: str, path: str, body: object = None
    ) -> Runtime:
        try:
            answer = self.client.request(
                method,
                f"{self.url}/api/spaces/{repository}/{path}",
                headers={"Authorization": f"Bearer {self.token}"},
                json=body,
                timeout=TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise HubError(f"no answer ({type(error).__name__})") from error
        status = answer.status_code
        if status != 200:
            # 401 and 403: the token. 402: the payment. 404: no such Space, or no right to it.
            final = status in (400, 401, 402, 403, 404)
            raise HubError(f"Hugging Face answered {status}", final, status)
        try:
            data = answer.json()
            hardware = data.get("hardware") or {}
            return Runtime(
                str(data["stage"]),
                hardware.get("current"),
                hardware.get("requested"),
                data.get("gcTimeout"),
            )
        except (ValueError, KeyError, AttributeError) as error:
            raise HubError("an answer that is not understood") from error

    def runtime(self, repository: str) -> Runtime:
        return self.call("GET", repository, "runtime")

    def start(self, repository: str) -> Runtime:
        return self.call("POST", repository, "restart")

    def pause(self, repository: str) -> Runtime:
        return self.call("POST", repository, "pause")

    def sleep_after(self, repository: str, seconds: int) -> Runtime:
        return self.call("POST", repository, "sleeptime", {"seconds": seconds})
