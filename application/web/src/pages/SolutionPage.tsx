// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type ReactNode, useEffect, useState } from "react";

import { type Account, type Api, type Catalogue, codeOf, type Doc, explain } from "../api";
import type { Solution, Version } from "../api";
import { day, size } from "../format";
import { Markdown } from "../markdown";
import { Command, Notice } from "../ui";
import { verification } from "../verification";

function VersionEntry({
  version,
  signers,
  action,
}: {
  version: Version;
  signers: string[];
  action: ReactNode;
}) {
  return (
    <li>
      <h3>
        {version.number} <small>{day(version.published_at)}</small>
      </h3>
      <Markdown text={version.changelog} />
      {action}
      <details>
        <summary>Contents and verification of the zip</summary>
        <p>
          {version.files.length} files, {size(version.size)}. SHA-256:{" "}
          <code className="long">{version.sha256}</code>
        </p>
        <ul className="files">
          {version.files.map((file) => (
            <li key={file}>
              <code>{file}</code>
            </li>
          ))}
        </ul>
        {signers.length > 0 && (
          <>
            <p>
              Run this in the directory of the zip. The answer must start with “Good "chevetre"
              signature”.
            </p>
            <Command
              text={verification(version, signers)}
              label={`Check version ${version.number}`}
            />
          </>
        )}
      </details>
    </li>
  );
}

export function SolutionPage({
  solution,
  catalogue,
  download,
}: {
  solution: Solution;
  catalogue: Catalogue;
  /** The button of a former version, or of the last one. */
  download: (former?: Version) => ReactNode;
}) {
  const last = solution.versions[0];
  return (
    <>
      <header className="page">
        <p className="back">
          <a href="#/">Catalogue</a>
        </p>
        <h1>{solution.title}</h1>
        <p className="lead">{solution.summary}</p>
        <div className="actions">{download()}</div>
      </header>
      <div className="columns">
        <section aria-labelledby="contents">
          <h2 id="contents">In the zip</h2>
          <ul>
            {solution.contents.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="requirements">
          <h2 id="requirements">What you need</h2>
          <ul>
            {solution.requirements.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <p>Licence: {solution.license}</p>
        </section>
        <section aria-labelledby="docs">
          <h2 id="docs">Documentation</h2>
          <ul>
            {last.docs.map((doc) => (
              <li key={doc.slug}>
                <a href={`#/solution/${solution.slug}/${last.number}/${doc.slug}`}>{doc.title}</a>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <section aria-labelledby="versions">
        <h2 id="versions">Versions</h2>
        <ol className="versions" reversed>
          {solution.versions.map((version, index) => (
            <VersionEntry
              key={version.number}
              version={version}
              signers={catalogue.signers}
              action={index > 0 && download(version)}
            />
          ))}
        </ol>
      </section>
    </>
  );
}

/** A page of the documentation of a version. `refused` says what to do when it is not open. */
export function DocPage({
  api,
  solution,
  version,
  page,
  account,
  refused,
}: {
  api: Api;
  solution: Solution;
  version: Version;
  page: string;
  account?: Account | null;
  refused: (code: string) => ReactNode;
}) {
  const path = `/docs/${solution.slug}/${version.number}/${page}`;
  const [read, setRead] = useState<{ path: string; doc?: Doc; error?: unknown }>();
  // Asking for the delivery opens the page: it is read again.
  const asked = account?.subscription.must_ask_delivery;

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<Doc>(path, controller.signal)
      .then((doc) => setRead({ path, doc }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          setRead({ path, error });
        }
      });
    return () => controller.abort();
  }, [api, path, asked]);

  const root = `#/solution/${solution.slug}`;
  const now = read?.path === path ? read : undefined;
  return (
    <div className="doc">
      <nav aria-label="Documentation">
        <p className="back">
          <a href={root}>{solution.title}</a>
        </p>
        <p>Version {version.number}</p>
        <ul>
          {version.docs.map((doc) => (
            <li key={doc.slug}>
              <a
                href={`${root}/${version.number}/${doc.slug}`}
                aria-current={doc.slug === page ? "page" : undefined}
              >
                {doc.title}
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <article>
        <h1>{version.docs.find((doc) => doc.slug === page)?.title ?? "Unknown page"}</h1>
        {!now && <p role="status">Loading…</p>}
        {now?.doc && (
          <Markdown text={now.doc.text.replace(/^# .*\n/, "")} docs={`${root}/${version.number}`} />
        )}
        {now?.error !== undefined &&
          (refused(codeOf(now.error)) ?? <Notice kind="error">{explain(now.error)}</Notice>)}
      </article>
    </div>
  );
}
