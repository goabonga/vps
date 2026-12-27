// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** A workflow as many projects have one: tags that move, exact versions, a pinned commit. */
export const EXAMPLE = `name: ci
on: push

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 24
      - run: npm ci && npm test
      - uses: aquasecurity/trivy-action@0.28.0
        with:
          scan-type: fs
      - uses: pypa/gh-action-pypi-publish@release/v1
      - uses: my-company/deploy@v2
`;
