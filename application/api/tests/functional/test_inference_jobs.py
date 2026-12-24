# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The jobs, which only their customer sees, and which survive their process."""

import time
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select, update

from vps_api.chevetre.accounts import now
from vps_bdd.models.inference import Job, JobPicture

JOBS = "/api/v1/jobs"


def code(answer: httpx.Response, status: int) -> str:
    assert answer.status_code == status, answer.text
    return str(answer.json()["error"]["code"])


def sent(client: httpx.Client, photos: list[bytes], operation: str = "balance") -> str:
    """A job that is started."""
    opened = client.post(JOBS, json={"operation": operation})
    assert opened.status_code == 201, opened.text
    job = str(opened.json()["id"])
    for number, photo in enumerate(photos, 1):
        answer = client.put(f"{JOBS}/{job}/pictures/{number}", content=photo)
        assert answer.status_code == 200, answer.text
    assert client.post(f"{JOBS}/{job}/start").json()["state"] == "queued"
    return job


def ended(client: httpx.Client, job: str) -> dict[str, Any]:
    for _ in range(400):
        shown: dict[str, Any] = client.get(f"{JOBS}/{job}").json()
        if shown["state"] == "done":
            return shown
        time.sleep(0.03)
    raise AssertionError("the job never ended")


def test_a_series_is_done_without_waiting(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    job = sent(client, [photo, photo, photo])
    shown = ended(client, job)
    assert [one["state"] for one in shown["pictures"]] == ["done"] * 3
    # The light of each picture first, then each picture.
    calls = gateway.double.spaces["photo"].calls
    assert calls == ["/measure"] * 3 + ["/balance"] * 3
    assert sum(usage.amount for usage in gateway.usages()) == 600
    picture = client.get(f"{JOBS}/{job}/pictures/2")
    assert picture.headers["content-type"] == "image/jpeg"
    assert client.delete(f"{JOBS}/{job}").status_code == 200
    assert code(client.get(f"{JOBS}/{job}"), 404) == "job_not_found"


def test_nobody_sees_the_job_of_another(gateway: Any, photo: bytes) -> None:
    mine = gateway.customer("one@customer.example")
    other = gateway.customer("two@customer.example")
    job = sent(mine, [photo])
    ended(mine, job)
    requests = [
        other.get(f"{JOBS}/{job}"),
        other.get(f"{JOBS}/{job}/pictures/1"),
        other.put(f"{JOBS}/{job}/pictures/1", content=photo),
        other.post(f"{JOBS}/{job}/start"),
        other.delete(f"{JOBS}/{job}"),
        # The same answer as for a job that does not exist.
        other.get(f"{JOBS}/{uuid4()}"),
    ]
    assert {code(answer, 404) for answer in requests} == {"job_not_found"}
    assert mine.get(f"{JOBS}/{job}/pictures/1").status_code == 200


def test_a_job_stops_at_the_end_of_the_credits(gateway: Any, photo: bytes) -> None:
    client = gateway.customer(plan="small")
    shown = ended(client, sent(client, [photo] * 7, "upscale"))
    errors = [one["error"] for one in shown["pictures"]]
    assert errors == [None] * 5 + ["insufficient_quota"] * 2


def test_a_job_of_a_dead_process_is_taken_over(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    job = client.post(JOBS, json={"operation": "upscale"}).json()["id"]
    client.put(f"{JOBS}/{job}/pictures/1", content=photo)
    with gateway.sessions.begin() as session:
        session.execute(
            update(Job)
            .where(Job.id == UUID(job))
            .values(
                state="queued",
                runner="dead",
                runner_until=now() - timedelta(seconds=1),
                expires_at=now() + timedelta(hours=1),
            )
        )
    assert ended(client, job)["pictures"][0]["state"] == "done"


def test_the_pictures_of_a_job_do_not_stay(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    job = sent(client, [photo])
    ended(client, job)
    with gateway.sessions.begin() as session:
        session.execute(update(Job).values(expires_at=now() - timedelta(seconds=1)))
    # The next process deletes what is over when it starts.
    gateway.start()
    for _ in range(200):
        with gateway.sessions() as session:
            if not session.scalars(select(JobPicture.position)).all():
                break
        time.sleep(0.03)
    assert code(client.get(f"{JOBS}/{job}"), 404) == "job_not_found"


def test_a_job_has_an_order(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    job = client.post(JOBS, json={"operation": "upscale", "options": {"scale": 3}})
    path = f"{JOBS}/{job.json()['id']}"
    assert code(client.post(f"{path}/start"), 409) == "no_picture"
    assert code(client.get(f"{path}/pictures/1"), 404) == "picture_not_ready"
    assert code(client.put(f"{path}/pictures/21", content=photo), 400)
    client.put(f"{path}/pictures/1", content=photo)
    client.post(f"{path}/start")
    assert code(client.post(f"{path}/start"), 409) == "job_started"
    wrong = client.post(JOBS, json={"operation": "upscale", "options": {"scale": 9}})
    assert code(wrong, 400) == "invalid_options"
    assert code(client.post(JOBS, json={"operation": "chat"}), 404)
    for _ in range(6):
        last = client.post(JOBS, json={"operation": "upscale"})
    assert code(last, 409) == "too_many_jobs"
