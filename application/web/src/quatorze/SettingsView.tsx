// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import { forget, setCurrentSecret } from "./memory";
import { absolute, kitchenPath } from "./route";
import { useKitchen } from "./state";
import { formatDate, t } from "./texts";
import { CopyButton, DangerButton, Field, Problem, QrCode, Title } from "./ui";

/** Shown once, when a kitchen was just created. */
export function StartView() {
  const { whole, secret } = useKitchen();
  return (
    <>
      <Title>{t.secretFirst}</Title>
      <SecretLink />
      <p className="buttons">
        <a
          className="button strong"
          href={kitchenPath(secret, "recipe", `new-${whole.menus[0]?.id}`)}
        >
          {t.addDish}
        </a>
      </p>
    </>
  );
}

function SecretLink() {
  const { secret } = useKitchen();
  const [shown, setShown] = useState(false);
  const link = absolute(kitchenPath(secret));
  return (
    <section className="card">
      <h2>{t.secretTitle}</h2>
      <p>{t.secretHelp}</p>
      <p className="link">{link}</p>
      <p className="buttons">
        <CopyButton text={link}>{t.copyLink}</CopyButton>
        <button type="button" aria-expanded={shown} onClick={() => setShown(!shown)}>
          {shown ? t.hideQr : t.showQr}
        </button>
      </p>
      {shown && <QrCode text={link} label={t.secretQrLabel} />}
    </section>
  );
}

export function SettingsView() {
  const { whole, secret, act, api, busy } = useKitchen();
  const [name, setName] = useState(whole.kitchen.name);
  const [failed, setFailed] = useState(false);

  const rename = (event: FormEvent) => {
    event.preventDefault();
    void act((api) => api.rename(name));
  };
  const leave = () => {
    forget(secret);
    setCurrentSecret("");
    window.location.hash = "#/";
  };
  const changeSecret = async () => {
    setFailed(false);
    try {
      const changed = await api.changeSecret();
      forget(secret);
      window.location.hash = kitchenPath(changed.secret, "start");
    } catch {
      setFailed(true);
    }
  };
  const remove = async () => {
    setFailed(false);
    try {
      await api.remove();
      leave();
    } catch {
      setFailed(true);
    }
  };

  return (
    <>
      <Title>{t.tabs.settings}</Title>
      {failed && <Problem>{t.failed}</Problem>}
      <SecretLink />
      <section>
        <form onSubmit={rename}>
          <Field label={t.renameKitchen} value={name} onChange={setName} required />
          <button type="submit" disabled={busy}>
            {t.save}
          </button>
        </form>
      </section>
      <section>
        <DangerButton
          label={t.newSecret}
          warning={t.newSecretHelp}
          onConfirm={() => void changeSecret()}
        />
      </section>
      <section>
        <button type="button" onClick={leave}>
          {t.forgetDevice}
        </button>
        <p className="soft">{t.forgetHelp}</p>
      </section>
      <section>
        <p>{t.retention(formatDate(whole.kitchen.expires_on))}</p>
        <DangerButton
          label={t.deleteAll}
          warning={t.deleteAllHelp}
          confirm={t.deleteAllConfirm}
          onConfirm={() => void remove()}
        />
      </section>
    </>
  );
}
