// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Api, Offer, Task } from "../api";
import { isOpen, TASKS } from "../models";
import { samples } from "../samples";
import { Command } from "../ui";

const ERRORS: [string, string][] = [
  ["400 model_lacks_ability", "This model does not do this. The message says what to call."],
  ["400 content_policy_violation", "The rules of use refuse the request, or what was made."],
  ["401 invalid_api_key", "The key is wrong, or was revoked."],
  ["402 payment_missing", "The last payment failed: pay it from your account."],
  ["403 not_begun", "Start the service from your account first."],
  ["403 account_suspended", "Too many requests were against the rules: write to the seller."],
  ["404 model_not_open", "The model is in the catalogue, and no machine runs it yet."],
  ["429 insufficient_quota", "The credits of the month, or of this key, are used up."],
  ["429 rate_limit_exceeded", "Too many requests in this minute. Wait for Retry-After."],
  ["503 model_starting", "The machine is waking up. Send the request again after Retry-After."],
  ["503 busy", "Too many requests wait for this model. Send it again a little later."],
  ["503 budget_reached", "The seller closed this model until its budget is renewed."],
  ["502 model_failed", "The model failed. Send the request again."],
];

const NOTES: Partial<Record<Task, string>> = {
  chat: "Messages, tools, a JSON schema and pictures, when the model has the ability. A picture is sent in the request: no address is ever fetched.",
  transcription: "Ten minutes and 20 MB at most, in WAV, FLAC, OGG or MP3.",
  speech: "WAV only. The voices are the ones of the model: none can be copied nor sent.",
  generation:
    "PNG, in base64. The file says that a machine made it. A picture with a person is refused.",
  edit: "One picture and an instruction. A picture with a person is refused.",
  pipeline: "Not a route of OpenAI: one request, and the answer of the model in JSON.",
  images: "Not a route of OpenAI: the body is the file, and so is the answer.",
};

export function Docs({ api, offer }: { api: Api; offer: Offer }) {
  const base = `${api.url || window.location.origin}/api/v1`;
  const start = `import os\nfrom openai import OpenAI\n\nclient = OpenAI(base_url="${base}", api_key=os.environ["API_KEY"])`;
  return (
    <article className="docs">
      <h1>The API</h1>
      <p>
        Make a key in <a href="#/account">your account</a>, and keep it on your server. The
        libraries of OpenAI work: only the address and the name of the model change.
      </p>
      <Command label="Use the library of OpenAI in Python" text={start} />
      <Command
        label="List the models"
        text={`curl --header "Authorization: Bearer $API_KEY" "${base}/models"`}
      />

      {Object.entries(TASKS).map(([task, title]) => {
        const model = offer.models.find((one) => one.inference.task === task && isOpen(one));
        const [sample] = model ? samples(model, base) : [];
        return (
          sample && (
            <section key={task}>
              <h2>{title}</h2>
              <p>
                <code>POST {model?.inference.route}</code>
              </p>
              {NOTES[task as Task] && <p>{NOTES[task as Task]}</p>}
              <Command label={`${title}, an example`} text={sample.text} />
            </section>
          )
        );
      })}
      <p>
        Only what is open now is shown. The page of <a href="#/">each model</a> has its own
        examples.
      </p>

      <section>
        <h2>When it does not work</h2>
        <p>
          The errors have the format of OpenAI: <code>error.code</code> and{" "}
          <code>error.message</code>. None of them is charged. When you close a chat in the middle,
          what was written until then is charged.
        </p>
        <dl className="recap errors">
          {ERRORS.map(([code, text]) => (
            <div key={code}>
              <dt>
                <code>{code}</code>
              </dt>
              <dd>{text}</dd>
            </div>
          ))}
        </dl>
      </section>
    </article>
  );
}
