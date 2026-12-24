# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails of another product than Chevetre."""

from typing import Any

from vps_api.chevetre.settings import Wording

YOU = "you@customer.example"


def test_the_emails_name_the_product_that_is_sold(shop: Any, mailbox: Any) -> None:
    shop.changes["wording"] = Wording(
        brand="Example", opened="Your keys", delivery="a first request", kept="Bye."
    )
    client, _ = shop.subscriber(YOU)
    assert client.post("/api/chevetre/delivery").status_code == 200
    assert client.post("/api/chevetre/cancellation").status_code == 200
    messages = mailbox.messages(YOU)
    assert len(messages) == 4
    said = "".join(one["Subject"] + mailbox.text(one) for one in messages)
    assert "Your Example subscription is open" in said
    assert "asked for a first request" in said
    assert "Chev" not in said
