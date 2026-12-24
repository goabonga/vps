// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useState } from "react";

import type { Client, Decision, Space, Version, VersionSummary } from "./client";
import { DecisionForm } from "./DecisionForm";
import { byComponent, byReason, type Filter, FILTERS, fixesOf, keeps } from "./group";
import { link } from "./route";
import { day, moment, t } from "./texts";
import { Danger, ErrorNote, ExampleTag, LevelBadge, LevelCounts, Pending, StatusTag } from "./ui";
import { useAction, useData } from "./useData";

const SKIPPED_SHOWN = 50;

type Found = Version["findings"][number];

export function DecisionText({ decision }: { decision: Decision }) {
  return (
    <>
      <StatusTag status={decision.status} />
      {decision.fixed_in && <> {t.in(decision.fixed_in)}</>}
      {decision.justification && <>: {t.justifications[decision.justification]}</>}
      {decision.detail && <>. {decision.detail}</>}
      {decision.author && <span className="muted"> ({decision.author})</span>}
    </>
  );
}

function Row({
  finding,
  form,
}: {
  finding: Found;
  /** The form of a decision about this vulnerability alone. */
  form: (close: () => void) => React.ReactNode;
}) {
  const [deciding, setDeciding] = useState(false);
  const fixes = fixesOf(finding);
  const { severity } = finding;
  return (
    <li>
      <details className="finding">
        <summary>
          <LevelBadge level={severity.level} />
          <span className="mono finding-key">{finding.key}</span>
          <span className="finding-text">{finding.summary}</span>
          <StatusTag status={finding.status} />
        </summary>
        <div className="finding-body">
          <dl>
            <dt>{t.sourceTitle}</dt>
            <dd>
              <ul className="plain">
                {finding.sources.map((source) => (
                  <li key={source.id}>
                    <a
                      href={`https://osv.dev/vulnerability/${source.id}`}
                      rel="noreferrer noopener"
                      target="_blank"
                    >
                      {source.id}
                    </a>
                    , {source.name}
                    {source.licence && ` (${source.licence})`}
                  </li>
                ))}
              </ul>
              {finding.published && (
                <p>
                  {t.published(day(finding.published))},{" "}
                  {finding.later ? t.afterShipping : t.beforeShipping}
                </p>
              )}
            </dd>
            <dt>{t.namesTitle}</dt>
            <dd className="mono">{finding.names.join(", ")}</dd>
            <dt>{t.severityTitle}</dt>
            <dd>
              {t.level[severity.level]}
              {severity.score !== null && ` (CVSS ${severity.score})`}, {t.origin[severity.origin]}{" "}
              {severity.source}
              {severity.vector && <div className="mono small">{severity.vector}</div>}
            </dd>
            <dt>{t.fixTitle}</dt>
            <dd>{fixes.length ? t.fixedIn(fixes.join(" ; ")) : t.noFix}</dd>
            <dt>{t.journal}</dt>
            <dd>
              {finding.history.length ? (
                <ol className="plain">
                  {finding.history.map((decision) => (
                    <li key={decision.at + decision.status + decision.detail}>
                      <time dateTime={decision.at}>{moment(decision.at)}</time>{" "}
                      <DecisionText decision={decision} />
                    </li>
                  ))}
                </ol>
              ) : (
                t.journalEmpty
              )}
            </dd>
          </dl>
          {deciding ? (
            form(() => setDeciding(false))
          ) : (
            <button type="button" onClick={() => setDeciding(true)}>
              {t.decide}
              <span className="hidden">: {finding.key}</span>
            </button>
          )}
        </div>
      </details>
    </li>
  );
}

function Group({
  name,
  findings,
  form,
}: {
  name: string;
  findings: Found[];
  form: (vulnerabilities: string[], close: () => void) => React.ReactNode;
}) {
  const [deciding, setDeciding] = useState(false);
  return (
    <section className="group">
      <header>
        <h2>
          <span className="mono">{name}</span>{" "}
          <span className="muted">{t.byPackage(findings.length)}</span>
        </h2>
        {findings.length > 1 && !deciding && (
          <button type="button" onClick={() => setDeciding(true)}>
            {t.decideAll(findings.length)}
            <span className="hidden">: {name}</span>
          </button>
        )}
      </header>
      {deciding &&
        form(
          findings.map((finding) => finding.key),
          () => setDeciding(false),
        )}
      <ul className="findings">
        {findings.map((finding) => (
          <Row key={finding.key} finding={finding} form={(close) => form([finding.key], close)} />
        ))}
      </ul>
    </section>
  );
}

function NotChecked({ version }: { version: Version }) {
  if (!version.skipped_list.length) {
    return null;
  }
  return (
    <section>
      <h2>{t.skippedTitle}</h2>
      <p>{t.skippedText}</p>
      {byReason(version.skipped_list).map(([reason, items]) => (
        <details key={reason} className="finding">
          <summary>
            {items.length} {t.reason[reason]}
          </summary>
          <p className="mono small finding-body">
            {items
              .slice(0, SKIPPED_SHOWN)
              .map((item) => `${item.name} ${item.version}`.trim())
              .join(", ")}
            {items.length > SKIPPED_SHOWN && ` ${t.andMore(items.length - SKIPPED_SHOWN)}`}
          </p>
        </details>
      ))}
    </section>
  );
}

const isChanging = ([version]: readonly [Version, Space]) => version.asked;

export function VersionPage({ client, id }: { client: Client; id: string }) {
  const read = useCallback(
    () => Promise.all([client.version(id), client.space()] as const),
    [client, id],
  );
  const { value, error, reload } = useData(read, isChanging);
  const [filter, setFilter] = useState<Filter>("open");
  const [recorded, setRecorded] = useState(0);
  const action = useAction();

  if (!value) {
    return <Pending code={error} retry={reload} />;
  }
  const [version, space] = value;
  const versions: VersionSummary[] =
    space.products.find((product) => product.id === version.product.id)?.versions ?? [];
  const shown = version.findings.filter((finding) => keeps(filter, finding));
  const later = version.found - version.known_at_shipping;

  const form = (vulnerabilities: string[], close: () => void) => (
    <DecisionForm
      client={client}
      vulnerabilities={vulnerabilities}
      version={version.id}
      versions={versions}
      cancel={close}
      done={(count) => {
        setRecorded(count);
        close();
        reload();
      }}
    />
  );
  const exportVex = () =>
    action.run(async () => {
      const address = URL.createObjectURL(await client.vex(id));
      const anchor = document.createElement("a");
      anchor.href = address;
      anchor.download = `vex-${version.name}.cdx.json`;
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(address), 10_000);
    });

  return (
    <>
      <p className="where">
        <a href={link(client.key)}>{space.name}</a> / {version.product.name}{" "}
        {version.product.demo && <ExampleTag />}
      </p>
      <header className="version-head">
        <h1>
          <span className="hidden">{t.versionTitle("")}</span>
          <span className="version-name">{version.name}</span>
        </h1>
        <p>
          {t.shipped(day(version.shipped_on))}
          {version.customers !== null && `, ${t.customers(version.customers)}`}
        </p>
        <div className="actions">
          <a className="button primary" href={link(client.key, "report", id)}>
            {t.report}
          </a>
          <button type="button" disabled={action.busy} onClick={exportVex}>
            {t.vex}
          </button>
        </div>
      </header>
      <ErrorNote code={error} retry={reload} />
      <ErrorNote code={action.error} />
      <p role="status" className={recorded ? "note" : "hidden"}>
        {recorded ? t.recorded(recorded) : ""}
      </p>

      {version.waiting ? (
        <section className="empty">
          <h2>{t.waiting}</h2>
          <p>{t.stateWaiting}</p>
        </section>
      ) : version.found === 0 ? (
        <p className="lead">{t.stateNone}</p>
      ) : (
        <>
          <p className="lead">{t.state(version.known_at_shipping, later)}</p>
          <LevelCounts counts={version.open} />
          <div className="choices" role="group" aria-label={t.filter}>
            {FILTERS.map((one) => (
              <button
                type="button"
                key={one}
                aria-pressed={one === filter}
                onClick={() => setFilter(one)}
              >
                {t.filters[one]} {version.findings.filter((finding) => keeps(one, finding)).length}
              </button>
            ))}
          </div>
          {shown.length ? (
            byComponent(shown).map((group) => <Group key={group.name} {...group} form={form} />)
          ) : (
            <p>{t.noneHere}</p>
          )}
        </>
      )}

      <NotChecked version={version} />

      <section className="settings">
        <dl>
          <dt>{t.meta.components}</dt>
          <dd>{version.components}</dd>
          <dt>{t.meta.checked}</dt>
          <dd>{version.checked_at ? moment(version.checked_at) : "…"}</dd>
          <dt>{t.meta.uploaded}</dt>
          <dd>{moment(version.uploaded_at)}</dd>
          <dt>{t.meta.format}</dt>
          <dd>{version.format}</dd>
          <dt>{t.meta.digest}</dt>
          <dd className="mono small">{version.digest}</dd>
        </dl>
        <Danger
          label={t.deleteVersion}
          question={t.deleteVersionSure(version.name)}
          busy={action.busy}
          action={() =>
            action.run(async () => {
              await client.deleteVersion(id);
              window.location.hash = link(client.key);
            })
          }
        />
      </section>
    </>
  );
}
