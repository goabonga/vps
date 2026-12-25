// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useState } from "react";

import { ApiError, type Client, type Space } from "./client";
import { prefixesOf } from "./prefixes";
import { link } from "./route";
import { t } from "./texts";
import { Copyable, ErrorNote, Field, Pending } from "./ui";
import { useAction, useData } from "./useData";

const MAX_BYTES = 5 * 1024 * 1024;
const still = () => false;

function Form({ client, space, product }: { client: Client; space: Space; product: string }) {
  const { busy, error, run } = useAction();
  const products = space.products.filter((one) => !one.demo || one.id === product);
  const [target, setTarget] = useState(product || (products[0]?.id ?? ""));
  const [name, setName] = useState("");
  const [prefixes, setPrefixes] = useState("");
  const [version, setVersion] = useState("");
  const [shipped, setShipped] = useState(new Date().toISOString().slice(0, 10));
  const [supported, setSupported] = useState("");
  const [customers, setCustomers] = useState("");
  const [file, setFile] = useState<File>();

  const send = () =>
    run(async () => {
      if (!file) {
        return;
      }
      if (file.size > MAX_BYTES) {
        throw new ApiError("too_large", 413);
      }
      let id = target;
      if (!id) {
        id = (await client.createProduct(name, prefixesOf(prefixes))).id;
        // If the file is refused, the next try finds the product.
        space.products.push({
          id,
          name,
          demo: false,
          private_prefixes: prefixesOf(prefixes),
          versions: [],
        });
        setTarget(id);
      }
      const shipment = { shipped_on: shipped, supported_until: supported, customers };
      const sent = await client.upload(id, version, file, shipment);
      window.location.hash = link(client.key, "version", sent.id);
    });

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      {products.length > 0 && (
        <Field label={t.sendProduct}>
          {(attributes) => (
            <select
              {...attributes}
              value={target}
              onChange={(event) => setTarget(event.target.value)}
            >
              {space.products
                .filter((one) => !one.demo || one.id === product)
                .map((one) => (
                  <option key={one.id} value={one.id}>
                    {one.name}
                  </option>
                ))}
              <option value="">{t.sendNew}</option>
            </select>
          )}
        </Field>
      )}
      {!target && (
        <>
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
          <Field label={t.sendPrivate} hint={t.sendPrivateHint}>
            {(attributes) => (
              <input
                {...attributes}
                spellCheck={false}
                value={prefixes}
                onChange={(event) => setPrefixes(event.target.value)}
              />
            )}
          </Field>
        </>
      )}
      <Field label={t.sendVersion} hint={t.sendVersionHint}>
        {(attributes) => (
          <input
            {...attributes}
            required
            maxLength={64}
            pattern="[A-Za-z0-9][A-Za-z0-9._+\-]*"
            className="mono short"
            value={version}
            onChange={(event) => setVersion(event.target.value)}
          />
        )}
      </Field>
      <div className="inline">
        <Field label={t.sendShipped}>
          {(attributes) => (
            <input
              {...attributes}
              type="date"
              required
              min="1990-01-01"
              max="2100-01-01"
              value={shipped}
              onChange={(event) => setShipped(event.target.value)}
            />
          )}
        </Field>
        <Field label={t.sendSupported}>
          {(attributes) => (
            <input
              {...attributes}
              type="date"
              min={shipped}
              max="2100-01-01"
              value={supported}
              onChange={(event) => setSupported(event.target.value)}
            />
          )}
        </Field>
        <Field label={t.sendCustomers}>
          {(attributes) => (
            <input
              {...attributes}
              type="number"
              min={0}
              max={1_000_000}
              className="short"
              value={customers}
              onChange={(event) => setCustomers(event.target.value)}
            />
          )}
        </Field>
      </div>
      <Field label={t.sendFile} hint={t.sendFileHint}>
        {(attributes) => (
          <input
            {...attributes}
            type="file"
            required
            accept=".json,application/json"
            onChange={(event) => setFile(event.target.files?.[0])}
          />
        )}
      </Field>
      <p className="note">{t.sendLeaves}</p>
      <ErrorNote code={error} />
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>
          {busy ? t.sending : t.sendButton}
        </button>
        <a className="button" href={link(client.key)}>
          {t.cancel}
        </a>
      </div>
    </form>
  );
}

export function SendPage({ client, product }: { client: Client; product: string }) {
  const read = useCallback(() => client.space(), [client]);
  const { value: space, error, reload } = useData<Space>(read, still);
  if (!space) {
    return <Pending code={error} retry={reload} />;
  }
  return (
    <>
      <p className="where">
        <a href={link(client.key)}>{space.name}</a>
      </p>
      <h1>{t.sendTitle}</h1>
      <div className="two">
        <Form client={client} space={space} product={product} />
        <section>
          <h2>{t.howTitle}</h2>
          <p>{t.howText}</p>
          {t.how.map(([label, command]) => (
            <div key={label}>
              <p className="hint">{label}</p>
              <Copyable block label={label} text={command} />
            </div>
          ))}
        </section>
      </div>
    </>
  );
}
