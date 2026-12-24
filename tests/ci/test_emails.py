# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the HTML of the emails, made by scripts/emails.py. They need no host."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = sorted(ROOT.glob("kubernetes/components/*/config/*.html.tmpl"))


def test_the_html_is_the_one_of_its_source():
    run = subprocess.run([sys.executable, ROOT / "scripts/emails.py", "--check"], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda path: path.name)
def test_the_html_loads_nothing_and_can_be_read_by_everybody(template):
    html = template.read_text()
    assert not re.findall(r"<(?:img|script|link|iframe)\b|@import|@font-face|url\(|\bsrc=", html)
    # The other addresses are names of XML, that nobody calls.
    assert not [link for link in re.findall(r'href="([^"]*)"', html) if link != "{{ . }}"]
    assert '<html lang="en"' in html
    assert "<title>{{" in html
    assert 'name="color-scheme" content="light dark"' in html
    assert "max-width:600px" in html
    # Those between comments are for Outlook, and never leave: Go takes the comments out.
    assert all('role="presentation"' in table for table in re.findall(r"<table[^>]*>", re.sub(r"<!--.*?-->", "", html, flags=re.S)))


def test_there_is_a_template_to_check():
    assert TEMPLATES
