// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useState } from "react";

import type { Client, Space, Token } from "./client";
import { prefixesOf } from "./prefixes";
import { link } from "./route";
import { day, t } from "./texts";
import { Copyable, Danger, ErrorNote, Field, Pending } from "./ui";
import { useAction, useData } from "./useData";
import { workflow } from "./workflow";

const still = () => false;

function Tokens({ client, product, apiUrl }: { client: Client; product: string; apiUrl: string }) {
  const read = useCallback(() => client.tokens(product), [client, product]);
  const { value: tokens, error, reload } = useData<Token[]>(read, still);
  const action = useAction();
  const [name, setName] = useState("CI");
  const [made, setMade] = useState("");

  return (
    <section>
      <h2>{t.ciTitle}</h2>
      <p>{t.ciText}</p>
      <ErrorNote code={error || action.error} />
      {made && (
        <div className="note note-key" role="status">
          <p>{t.tokenOnce}</p>
          <Copyable label={t.tokenLabel} text={made} />
        </div>
      )}
      {tokens?.length ? (
        <ul className="tokens">
          {tokens.map((token) => (
            <li key={token.id}>
              <strong>{token.name}</strong>
              <span className="muted">
                {token.used_at ? t.tokenUsed(day(token.used_at)) : t.tokenNever}
              </span>
              <button
                type="button"
                className="danger"
                aria-label={t.tokenDeleteLabel(token.name)}
                disabled={action.busy}
                onClick={() =>
                  action.run(async () => {
                    await client.deleteToken(product, token.id);
                    reload();
                  })
                }
              >
                {t.tokenDelete}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        tokens && <p className="muted">{t.tokenNone}</p>
      )}
      <form
        className="inline"
        onSubmit={(event) => {
          event.preventDefault();
          action.run(async () => {
            setMade((await client.createToken(product, name)).token);
            reload();
          });
        }}
      >
        <Field label={t.tokenName}>
          {(attributes) => (
            <input
              {...attributes}
              required
              maxLength={80}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <button type="submit" disabled={action.busy}>
          {t.tokenCreate}
        </button>
      </form>
      <h3>{t.ciExample}</h3>
      <p>{t.ciExampleText}</p>
      <Copyable block label={t.ciExample} text={workflow(apiUrl || window.location.origin)} />
    </section>
  );
}

function Settings({
  client,
  product,
  reload,
}: {
  client: Client;
  product: Space["products"][number];
  reload: () => void;
}) {
  const { busy, error, run } = useAction();
  const [name, setName] = useState(product.name);
  const [prefixes, setPrefixes] = useState(product.private_prefixes.join(", "));
  const [saved, setSaved] = useState(false);
  return (
    <>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setSaved(false);
          run(async () => {
            await client.changeProduct(product.id, name, prefixesOf(prefixes));
            setSaved(true);
            reload();
          });
        }}
      >
        <Field label={t.sendProductName}>
          {(attributes) => (
            <input
              {...attributes}
              required
              maxLength={80}
              value={name}
              onChange={(event) => setName(event.target.value)}
            />
          )}
        </Field>
        <Field label={t.sendPrivate} hint={`${t.sendPrivateHint} ${t.prefixNote}`}>
          {(attributes) => (
            <input
              {...attributes}
              spellCheck={false}
              value={prefixes}
              onChange={(event) => setPrefixes(event.target.value)}
            />
          )}
        </Field>
        <ErrorNote code={error} />
        <div className="actions">
          <button type="submit" className="primary" disabled={busy}>
            {t.save}
          </button>
          <span role="status">{saved && t.saved}</span>
        </div>
      </form>
      <section className="settings">
        <h2>{t.dangerTitle}</h2>
        <Danger
          label={t.deleteProduct}
          question={t.deleteProductSure(product.name)}
          busy={busy}
          action={() =>
            run(async () => {
              await client.deleteProduct(product.id);
              window.location.hash = link(client.key);
            })
          }
        />
      </section>
    </>
  );
}

export function ProductPage({
  client,
  id,
  apiUrl,
}: {
  client: Client;
  id: string;
  apiUrl: string;
}) {
  const read = useCallback(() => client.space(), [client]);
  const { value: space, error, reload } = useData<Space>(read, still);
  if (!space) {
    return <Pending code={error} retry={reload} />;
  }
  const product = space.products.find((one) => one.id === id);
  if (!product) {
    return <Pending code="not_found" retry={reload} />;
  }
  return (
    <>
      <p className="where">
        <a href={link(client.key)}>{space.name}</a>
      </p>
      <h1>{t.productTitle(product.name)}</h1>
      <div className="two">
        <div>
          <Settings client={client} product={product} reload={reload} />
        </div>
        <Tokens client={client} product={id} apiUrl={apiUrl} />
      </div>
    </>
  );
}
