// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback } from "react";

import type { Client, Version } from "./client";
import { byReason, fixesOf } from "./group";
import { total } from "./levels";
import { link } from "./route";
import { day, moment, t } from "./texts";
import { LevelBadge, LevelCounts, Pending } from "./ui";
import { useData } from "./useData";
import { DecisionText } from "./VersionPage";

const still = () => false;

/** What a vendor gives to a customer: made to be printed. */
export function ReportPage({ client, id }: { client: Client; id: string }) {
  const read = useCallback(() => client.version(id), [client, id]);
  const { value: version, error, reload } = useData<Version>(read, still);
  if (!version) {
    return <Pending code={error} retry={reload} />;
  }
  const sources = new Map(
    version.findings.flatMap((finding) =>
      finding.sources.map((source) => [source.name, source.licence] as const),
    ),
  );

  return (
    <article className="report">
      <div className="actions screen-only">
        <a className="button" href={link(client.key, "version", id)}>
          {t.back}
        </a>
        <button type="button" className="primary" onClick={() => window.print()}>
          {t.print}
        </button>
      </div>
      <h1>{t.reportTitle}</h1>
      <p className="lead">
        {version.product.name} <span className="version-name">{version.name}</span>
      </p>
      <p>
        {t.reportOn(day(new Date().toISOString()))}, {t.shipped(day(version.shipped_on))}
        {version.supported_until && `, ${t.supported(day(version.supported_until))}`}.
      </p>
      {version.product.demo && (
        <p>
          <strong>{t.reportExample}</strong>
        </p>
      )}
      {version.checked_at ? (
        <>
          <p>
            {t.reportText(
              version.product.name,
              version.name,
              version.components,
              moment(version.checked_at),
            )}
          </p>
          {version.findings.length ? (
            <>
              <p>{t.reportCount(version.findings.length, total(version.open))}</p>
              <LevelCounts counts={version.open} />
              <div className="scroll" tabIndex={0} role="region" aria-label={t.reportTitle}>
                <table>
                  <thead>
                    <tr>
                      {t.reportColumns.map((title) => (
                        <th key={title} scope="col">
                          {title}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {version.findings.map((finding) => (
                      <tr key={finding.key}>
                        <th scope="row">
                          <span className="mono">{finding.key}</span>{" "}
                          <LevelBadge level={finding.severity.level} />
                          <p>{finding.summary}</p>
                          {finding.published && (
                            <p className="muted">{t.published(day(finding.published))}</p>
                          )}
                        </th>
                        <td>
                          {finding.components.map((part) => (
                            <div key={part.package + part.version}>
                              {part.package} {part.version}
                            </div>
                          ))}
                          <p className="muted">
                            {fixesOf(finding).length
                              ? t.fixedIn(fixesOf(finding).join(" ; "))
                              : t.noFix}
                          </p>
                        </td>
                        <td>
                          {finding.history[0] ? (
                            <>
                              <DecisionText decision={finding.history[0]} />
                              <p className="muted">{day(finding.history[0].at)}</p>
                            </>
                          ) : (
                            t.reportNoPosition
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p>{t.reportNone}</p>
          )}
        </>
      ) : (
        <p>{t.waiting}.</p>
      )}
      {version.skipped_list.length > 0 && (
        <>
          <p>{t.reportSkipped(version.skipped_list.length)}</p>
          <ul>
            {byReason(version.skipped_list).map(([reason, items]) => (
              <li key={reason}>
                {items.length} {t.reason[reason]}
              </li>
            ))}
          </ul>
        </>
      )}
      <footer>
        <p>{t.reportLimits}</p>
        {sources.size > 0 && (
          <p>
            {t.reportSources} OSV.dev ;{" "}
            {[...sources]
              .map(([name, licence]) => (licence ? `${name} (${licence})` : name))
              .join(" ; ")}
            .
          </p>
        )}
        <p>
          {t.meta.digest}: <span className="mono small">{version.digest}</span>
        </p>
      </footer>
    </article>
  );
}
