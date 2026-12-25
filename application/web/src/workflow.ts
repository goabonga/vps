// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** What a pipeline runs when a release is published. The version is the name of its tag. */
export function workflow(origin: string): string {
  return `on:
  release:
    types: [published]

jobs:
  sillage:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v6
      - run: npx --yes @cyclonedx/cyclonedx-npm --package-lock-only --omit dev --output-file sbom.json
      - run: >-
          curl --fail-with-body --retry 3 --request PUT
          --header "Authorization: Bearer $SILLAGE_TOKEN"
          --header "Content-Type: application/json"
          --data-binary @sbom.json
          "${origin}/api/sillage/push/\${VERSION#v}"
        env:
          SILLAGE_TOKEN: \${{ secrets.SILLAGE_TOKEN }}
          VERSION: \${{ github.ref_name }}
`;
}
