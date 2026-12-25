// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useId, useState } from "react";

/** Where a file is dropped, or chosen with the keyboard. */
export function DropZone({ busy, onFile }: { busy: boolean; onFile: (file: File) => void }) {
  const id = useId();
  const [over, setOver] = useState(false);

  return (
    <div
      className={over ? "drop drop-over" : "drop"}
      aria-busy={busy}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        const file = event.dataTransfer.files[0];
        if (file && !busy) {
          onFile(file);
        }
      }}
    >
      <input
        id={id}
        type="file"
        accept=".pdf,.xml,application/pdf,application/xml,text/xml"
        disabled={busy}
        onChange={(event) => {
          const file = event.target.files?.[0];
          // The same file can be chosen again, once corrected.
          event.target.value = "";
          if (file) {
            onFile(file);
          }
        }}
      />
      <label htmlFor={id}>
        <strong>{busy ? "Reading both faces…" : "Choose an invoice"}</strong>
        <span>or drop it here. Factur-X PDF, CII or UBL XML, 5 MB at most.</span>
      </label>
    </div>
  );
}
