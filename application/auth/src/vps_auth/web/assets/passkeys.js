// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>
// The passkeys: the browser signs the challenge of the server, and a form brings it back.
// Without them, or without scripts, the other ways to sign in are there.

async function ask(form) {
  const purpose = form.dataset.passkey;
  const answer = await fetch("/passkey/options", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF": form.elements.csrf.value,
    },
    body: JSON.stringify({ purpose }),
  });
  if (answer.redirected) {
    location.assign(answer.url);
    return null;
  }
  const options = await answer.json();
  if (!answer.ok) throw new Error(options.error_description);
  return purpose === "add-passkey"
    ? navigator.credentials.create({
        publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
      })
    : navigator.credentials.get({
        publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options),
      });
}

if (window.PublicKeyCredential?.parseRequestOptionsFromJSON) {
  for (const form of document.querySelectorAll("form[data-passkey]")) {
    form.hidden = false;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = form.querySelector("button");
      const error = form.querySelector(".error");
      button.disabled = true;
      error.hidden = true;
      try {
        const credential = await ask(form);
        if (!credential) return;
        form.elements.credential.value = JSON.stringify(credential.toJSON());
        form.submit();
      } catch (reason) {
        error.textContent =
          reason.name === "NotAllowedError"
            ? "Nothing was done: the passkey was not used."
            : reason.message || "The passkey cannot be used here.";
        error.hidden = false;
        button.disabled = false;
      }
    });
  }
}
