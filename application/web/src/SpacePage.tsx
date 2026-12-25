// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useState } from "react";

import { Changes } from "./Changes";
import type { Client, Space, VersionSummary } from "./client";
import { total } from "./levels";
import { link } from "./route";
import { scaleOf } from "./scale";
import { day, moment, t } from "./texts";
import { Copyable, Danger, ErrorNote, ExampleTag, LevelCounts, Pending } from "./ui";
import { useAction, useData } from "./useData";
import { Axis, Legend, type Scale, Wake } from "./Wake";

function Lane({
  version,
  scale,
  spaceKey,
}: {
  version: VersionSummary;
  scale: Scale;
  spaceKey: string;
}) {
  const count = total(version.open);
  const until = version.supported_until;
  const ended = until !== null && new Date(`${until}T23:59`) < new Date();
  return (
    <li className="lane">
      <div className="lane-name">
        <a className="version-name" href={link(spaceKey, "version", version.id)}>
          {version.name}
        </a>
        <span className="muted">
          {t.shipped(day(version.shipped_on))}
          {until && `, ${ended ? t.unsupported(day(until)) : t.supported(day(until))}`}
          {version.customers !== null && `, ${t.customers(version.customers)}`}
        </span>
      </div>
      <Wake trip={version} scale={scale} />
      <div className="lane-state">
        {version.waiting ? (
          <span className="muted">{t.waiting}</span>
        ) : count ? (
          <>
            <strong>{t.openCount(count)}</strong>
            <LevelCounts counts={version.open} />
          </>
        ) : (
          <span>{t.allClear}</span>
        )}
        {version.skipped > 0 && <span className="muted">{t.notChecked(version.skipped)}</span>}
        {version.asked && !version.waiting && <span className="muted">{t.asked}</span>}
      </div>
    </li>
  );
}

function ProductSection({
  product,
  client,
  reload,
}: {
  product: Space["products"][number];
  client: Client;
  reload: () => void;
}) {
  const { busy, error, run } = useAction();
  const scale = scaleOf(
    product.versions.map((version) => version.shipped_on),
    new Date(),
  );
  const exposed = product.versions
    .filter((version) => total(version.open) > 0)
    .reduce((sum, version) => sum + (version.customers ?? 0), 0);
  const asked = product.versions.some((version) => version.asked);

  return (
    <section className="product">
      <header>
        <div>
          <h3>
            {product.name} {product.demo && <ExampleTag />}
          </h3>
          {product.demo && <p className="muted">{t.exampleNote}</p>}
          {exposed > 0 && <p>{t.customersOpen(exposed)}</p>}
        </div>
        <div className="actions">
          <a className="button" href={link(client.key, "send", product.id)}>
            {t.send}
          </a>
          {product.versions.length > 0 && (
            <button
              type="button"
              disabled={busy || asked}
              onClick={() =>
                run(async () => {
                  await client.check(product.id);
                  reload();
                })
              }
            >
              {asked ? t.asked : t.check}
            </button>
          )}
          <a className="button" href={link(client.key, "product", product.id)}>
            {t.settings}
          </a>
        </div>
      </header>
      <ErrorNote code={error} />
      {product.versions.length ? (
        <>
          <ol className="lanes">
            {product.versions.map((version) => (
              <Lane key={version.id} version={version} scale={scale} spaceKey={client.key} />
            ))}
          </ol>
          <Axis scale={scale} />
          <Legend />
        </>
      ) : (
        <p>{t.noVersion}</p>
      )}
    </section>
  );
}

function SpaceSettings({
  space,
  client,
  renewed,
}: {
  space: Space;
  client: Client;
  renewed: (key: string) => void;
}) {
  const { busy, error, run } = useAction();
  const [shown, setShown] = useState(false);
  const here = window.location.href.split("#")[0];
  return (
    <section className="settings">
      <h2>{t.spaceTitle}</h2>
      <p>{t.spaceEnd(day(space.deleted_on))}</p>
      {shown && <Copyable label={t.keyLabel} text={here + link(client.key)} />}
      <div className="actions">
        {!shown && (
          <button type="button" onClick={() => setShown(true)}>
            {t.showKey}
          </button>
        )}
        <Danger
          label={t.renew}
          question={t.renewSure}
          busy={busy}
          action={() =>
            run(async () => {
              renewed((await client.renewKey()).key);
            })
          }
        />
        <Danger
          label={t.deleteSpace}
          question={t.deleteSpaceSure}
          busy={busy}
          action={() =>
            run(async () => {
              await client.deleteSpace();
              window.location.hash = "#/";
            })
          }
        />
      </div>
      <ErrorNote code={error} />
    </section>
  );
}

const isChanging = ([space]: readonly [Space, unknown]) =>
  space.products.some((product) => product.versions.some((version) => version.asked));

export function SpacePage({
  client,
  fresh,
  kept,
  renewed,
}: {
  client: Client;
  /** Whether the link was just made: it must be kept now. */
  fresh: boolean;
  kept: () => void;
  renewed: (key: string) => void;
}) {
  const [days, setDays] = useState(1);
  const read = useCallback(
    () => Promise.all([client.space(), client.changes(days)] as const),
    [client, days],
  );
  const { value, error, reload } = useData(read, isChanging);
  const example = useAction();

  if (!value) {
    return <Pending code={error} retry={reload} />;
  }
  const [space, changes] = value;
  const here = window.location.href.split("#")[0];
  const addExample = () =>
    example.run(async () => {
      await client.addExample();
      reload();
    });

  return (
    <>
      <p className="where">{space.name}</p>
      {fresh && (
        <section className="note note-key" aria-labelledby="key-title">
          <h2 id="key-title">{t.keyTitle}</h2>
          <p>{t.keyText}</p>
          <Copyable label={t.keyLabel} text={here + link(client.key)} />
          <button type="button" className="primary" onClick={kept}>
            {t.keyDone}
          </button>
        </section>
      )}
      <ErrorNote code={error} retry={reload} />
      {space.products.length > 0 ? (
        <>
          <Changes changes={changes} days={days} choose={setDays} spaceKey={client.key} />
          <p className="muted">
            {space.osv.outage_at
              ? t.outage(moment(space.osv.outage_at))
              : space.osv.answered_at
                ? t.answered(moment(space.osv.answered_at))
                : t.neverAnswered}
          </p>
          <h2>{t.products}</h2>
          {space.products.map((product) => (
            <ProductSection key={product.id} product={product} client={client} reload={reload} />
          ))}
        </>
      ) : (
        <section className="empty">
          <h1>{t.noProduct}</h1>
          <p>{t.noProductText}</p>
          <div className="actions">
            <a className="button primary" href={link(client.key, "send")}>
              {t.send}
            </a>
            <button type="button" disabled={example.busy} onClick={addExample}>
              {t.addExample}
            </button>
          </div>
        </section>
      )}
      <ErrorNote code={example.error} />
      <SpaceSettings space={space} client={client} renewed={renewed} />
    </>
  );
}
