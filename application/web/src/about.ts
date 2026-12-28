// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/**
 * What the console says of its owner. Everything here is already public on
 * https://github.com/goabonga: nothing else goes in this file.
 */

export interface Project {
  name: string;
  url: string;
  about: string;
}

/** As /etc/issue: the name of the place, before the login. */
export const ISSUE = "vps, the console of goabonga";

/** As /etc/motd: 34 columns at most, that a phone shows whole. */
export const TITLE = String.raw`
__   ___ __  ___
\ \ / / '_ \/ __|
 \ V /| |_) \__ \
  \_/ | .__/|___/
      |_|`.slice(1);

export const OWNER = [
  "Chris (goabonga)",
  "FullStack DevOps Engineer",
  "High availability, scalability and security.",
  "Former pentester and malware analyst.",
  "Code since 1989, on a Sharp MZ 700.",
];

export const LINKS = [
  { name: "GitHub", url: "https://github.com/goabonga" },
  { name: "Source", url: "https://github.com/goabonga/vps" },
];

export const PROJECTS: Project[] = [
  {
    name: "multicz",
    url: "https://goabonga.github.io/multicz/",
    about: "versions each part of a monorepo on its own",
  },
  {
    name: "terragrunt-generator",
    url: "https://goabonga.github.io/terragrunt-generator/",
    about: "writes documented terragrunt.hcl files from Terraform modules",
  },
  {
    name: "tripack",
    url: "https://goabonga.github.io/tripack/",
    about: "a typed IoC container for Python",
  },
  {
    name: "cv-generator",
    url: "https://github.com/goabonga/cv-generator",
    about: "turns a Markdown file into a PDF CV",
  },
  {
    name: "terraform-provider-huggingface",
    url: "https://github.com/goabonga/terraform-provider-huggingface",
    about: "the Hugging Face Hub, for OpenTofu and Terraform",
  },
  {
    name: "flipper-llm",
    url: "https://github.com/goabonga/flipper-llm",
    about: "tiny language models on a Flipper Zero",
  },
];
