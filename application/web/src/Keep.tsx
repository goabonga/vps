// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

// A route that is kept behind a secret link.

import { useState } from "react";

import { Copy } from "./Copy";
import { day, texts } from "./texts";

export type Saving = "saving" | "saved" | "failed";

interface Props {
  link: string | null;
  keptUntil: string | null;
  saving: Saving | null;
  onSave: () => void;
  onRemove: () => void;
}

export function Keep({ link, keptUntil, saving, onSave, onRemove }: Props) {
  const [sure, setSure] = useState(false);
  if (link === null) {
    return (
      <section className="keep" aria-labelledby="keep">
        <h2 id="keep">{texts.save}</h2>
        <p>{texts.saveText}</p>
        <button type="button" onClick={onSave} disabled={saving === "saving"}>
          {saving === "saving" ? texts.saving : texts.saveButton}
        </button>
      </section>
    );
  }
  return (
    <section className="keep" aria-labelledby="keep">
      <h2 id="keep">{texts.saved}</h2>
      <p className="link">
        <input readOnly value={link} aria-labelledby="keep" onFocus={(e) => e.target.select()} />
      </p>
      <p>{keptUntil && texts.savedText(day(keptUntil))}</p>
      <div className="actions">
        <Copy text={link} label={texts.copyLink} copied={texts.copied} />
        {sure ? (
          <>
            <span>{texts.removeSure}</span>
            <button type="button" className="danger" onClick={onRemove}>
              {texts.removeYes}
            </button>
            <button type="button" onClick={() => setSure(false)}>
              {texts.cancel}
            </button>
          </>
        ) : (
          <button type="button" className="quiet" onClick={() => setSure(true)}>
            {texts.remove}
          </button>
        )}
        <span role="status" className="small">
          {saving === "saving" && texts.saving}
          {saving === "saved" && texts.savedNow}
          {saving === "failed" && texts.notSaved}
        </span>
      </div>
    </section>
  );
}
