// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Markdown } from "../src/markdown";

const show = (text: string) => render(<Markdown text={text} docs="#/solution/a/1.0.0" />).container;

describe("Markdown", () => {
  it("shows what a documentation is made of", () => {
    const page = show(
      "## Title\n\nA **word**, `ls <x>` and *another*.\n\n1. one\n2. two\n\n" +
        "```sh\nls && true\n```\n\n| a | b |\n| - | - |\n| c | d |\n\n> quoted\n",
    );

    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Title");
    expect(page.querySelector("p code")).toHaveTextContent("ls <x>");
    expect(page.querySelector("pre code")).toHaveTextContent("ls && true");
    expect(page.querySelectorAll("ol li")).toHaveLength(2);
    expect(screen.getByRole("cell", { name: "d" })).toBeVisible();
    expect(page.querySelector("blockquote")).toHaveTextContent("quoted");
  });

  it("never runs the HTML of a text", () => {
    const page = show('<img src=x onerror="alert(1)">\n\n<script>alert(1)</script>\n\na <b>b</b>');

    expect(page.querySelector("img, script, b")).toBeNull();
    expect(page).toHaveTextContent("<script>alert(1)</script>");
  });

  it("only follows an address of the web, or a page beside it", () => {
    show(
      "[a](https://example.org/x) [b](settings.md) [c](docs/settings.md) " +
        "[d](javascript:alert(1)) [e](../../x.md) [f](data:text/html,x)",
    );

    const links = screen.getAllByRole("link").map((link) => link.getAttribute("href"));
    const page = "#/solution/a/1.0.0/settings";
    expect(links).toEqual(["https://example.org/x", page, page]);
  });

  it("does not load an image of somewhere else", () => {
    const page = show("![an image](https://example.org/a.png)");

    expect(page.querySelector("img")).toBeNull();
    expect(page).toHaveTextContent("an image");
  });
});
