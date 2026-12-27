// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris

import { useId, useState } from "react";

/** To print the sheet, or to show it in another site. */
export function Share({ hash, title }: { hash: string; title: string }) {
  const id = useId();
  const [copied, setCopied] = useState(false);
  const address = `${window.location.origin}/embed${hash}`;
  const escaped = title.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  const code = `<iframe src="${address}" title="${escaped}" width="100%" height="1100" loading="lazy" style="border:0"></iframe>`;
  return (
    <section className="share">
      <h2>Show this sheet elsewhere</h2>
      <p>
        It fits on a few printed pages, or in the page of another site, where it follows the new
        results. The display that the law asks of a town hall is still the official bulletin.
      </p>
      <button type="button" onClick={() => window.print()}>
        Print
      </button>
      <label htmlFor={id}>Code to paste in a page</label>
      <textarea id={id} readOnly rows={3} value={code} onFocus={(event) => event.target.select()} />
      <button
        type="button"
        onClick={() => {
          navigator.clipboard
            .writeText(code)
            .then(() => setCopied(true))
            .catch(() => setCopied(false));
        }}
      >
        Copy the code
      </button>
      <span role="status">{copied && " Copied."}</span>
    </section>
  );
}
