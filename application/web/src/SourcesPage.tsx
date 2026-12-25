// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { t } from "./texts";

// The databases of OSV.dev whose texts are shown: https://google.github.io/osv.dev/data/
const CREDITS = [
  ["GitHub Advisory Database", "CC BY 4.0", "https://github.com/github/advisory-database"],
  ["PyPI Advisory Database", "CC BY 4.0", "https://github.com/pypa/advisory-database"],
  ["Python Software Foundation Database", "CC BY 4.0", "https://github.com/psf/advisory-database"],
  ["Go Vulnerability Database", "CC BY 4.0", "https://github.com/golang/vulndb"],
  ["Rust Advisory Database", "CC0 1.0", "https://github.com/rustsec/advisory-db"],
  ["Haskell Security Advisories", "CC0 1.0", "https://github.com/haskell/security-advisories"],
  [
    "RConsortium Advisory Database",
    "Apache 2.0",
    "https://github.com/RConsortium/r-advisory-database",
  ],
  ["OpenSSF Malicious Packages", "Apache 2.0", "https://github.com/ossf/malicious-packages"],
  ["OSS-Fuzz", "CC BY 4.0", "https://github.com/google/oss-fuzz-vulns"],
  ["Erlang Ecosystem Foundation CNA", "CC BY 4.0", "https://cna.erlef.org"],
  [
    "Drupal Advisory Database",
    "MIT",
    "https://github.com/DrupalSecurityTeam/drupal-advisory-database",
  ],
];

export function SourcesPage() {
  return (
    <div className="text">
      <h1>{t.sourcesTitle}</h1>
      {t.sources.map(([title, text]) => (
        <section key={title}>
          <h2>{title}</h2>
          <p>{text}</p>
        </section>
      ))}
      <h2>{t.creditsTitle}</h2>
      <p>{t.creditsText}</p>
      <table>
        <thead>
          <tr>
            {t.creditsColumns.map((title) => (
              <th key={title} scope="col">
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {CREDITS.map(([name, licence, address]) => (
            <tr key={name}>
              <td>
                <a href={address} rel="noreferrer noopener" target="_blank">
                  {name}
                </a>
              </td>
              <td>{licence}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
