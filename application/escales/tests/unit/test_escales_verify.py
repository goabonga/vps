# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

from pathlib import Path

from vps_escales.rules import catalogue
from vps_escales.verify import evidence, main, page, plain, problems, requests


def test_marks_do_not_hide_a_quote() -> None:
    html = "<p>You <b>can’t</b>&nbsp;skip\n <code>18.2</code>.</p><script>no</script>"
    markdown = "You **can't** skip [`18.2`](https://example.org)."

    assert plain(html) == plain(markdown) == "You can't skip 18.2."


def test_the_quotes_are_written_without_marks() -> None:
    for app in catalogue().values():
        for name, item in evidence(app):
            assert item.quote == plain(item.quote), f"{app.id}/{name}"


def test_curl_is_asked_for_every_source_once() -> None:
    asked = "\n".join(requests(Path("pages")))
    sources = {item.source for app in catalogue().values() for _, item in evidence(app)}

    assert asked.count("url = ") == len(sources)
    assert "github.com" in asked and "/blob/" not in asked


def test_a_quote_that_is_gone_is_told(tmp_path: Path) -> None:
    items = [item for app in catalogue().values() for _, item in evidence(app)]
    for source in {item.source for item in items}:
        quotes = [item.quote for item in items if item.source == source]
        page(tmp_path, source).write_text("\n".join(quotes))
    assert main(["check", str(tmp_path)]) == 0

    backup = catalogue()["postgresql"].backup
    assert backup is not None
    page(tmp_path, backup.source).write_text("Something else.")

    assert "postgresql/backup" in "\n".join(problems(tmp_path))
    assert main(["check", str(tmp_path)]) == 1


def test_a_page_that_was_not_fetched_is_told(tmp_path: Path) -> None:
    assert all("was not fetched" in problem for problem in problems(tmp_path))


def test_the_command_explains_itself() -> None:
    assert main([]) == 2
