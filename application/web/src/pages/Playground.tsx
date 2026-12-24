// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { type Api, ApiError, explain, type Model } from "../api";
import { Compare } from "../Compare";
import { Notice } from "../ui";

const TRIES = 8;
const PICTURES = "image/jpeg,image/png,image/webp";
const SOUNDS = "audio/wav,audio/flac,audio/ogg,audio/mpeg";

function pause(seconds: number): Promise<void> {
  return new Promise((done) => window.setTimeout(done, seconds * 1000));
}

/** The picture as a chat wants it: in the text of the request. */
function address(file: Blob): Promise<string> {
  return new Promise((done, failed) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result));
    reader.onerror = () => failed(new ApiError("invalid"));
    reader.readAsDataURL(file);
  });
}

/** The pieces of an answer, as the model writes them. */
async function* pieces(response: Response): AsyncGenerator<string> {
  const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  while (reader) {
    const { done, value } = await reader.read();
    if (done) {
      return;
    }
    const lines = (rest + value).split("\n");
    rest = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.startsWith("data: ") || line === "data: [DONE]") {
        continue;
      }
      const said = JSON.parse(line.slice(6)) as {
        error?: { code: string; message: string };
        choices?: { delta: { content?: string } }[];
      };
      if (said.error) {
        throw new ApiError(said.error.code, said.error.message);
      }
      yield said.choices?.[0]?.delta.content ?? "";
    }
  }
}

interface Asked {
  text: string;
  more: string;
  voice: string;
  file?: File;
}

/** What to send, for each task. */
async function request(model: Model, asked: Asked): Promise<object | FormData | Blob> {
  const { inference: it, id } = model;
  const lines = asked.more.split("\n").filter((line) => line.trim());
  switch (it.task) {
    case "chat": {
      const text = { type: "text", text: asked.text };
      const content = asked.file
        ? [text, { type: "image_url", image_url: { url: await address(asked.file) } }]
        : asked.text;
      return { model: id, messages: [{ role: "user", content }], stream: true };
    }
    case "embeddings":
      return { model: id, input: asked.text };
    case "rerank":
      return { model: id, query: asked.text, documents: lines };
    case "speech":
      return { model: id, input: asked.text, voice: asked.voice };
    case "generation":
      return { model: id, prompt: asked.text };
    case "pipeline":
      if (asked.file) {
        return { model: id, image: await address(asked.file) };
      }
      return {
        model: id,
        input: asked.text,
        ...(lines.length ? { parameters: { candidate_labels: lines } } : {}),
      };
    case "images":
      return asked.file ?? new Blob();
    case "transcription":
    case "edit": {
      const form = new FormData();
      form.set("model", id);
      if (it.task === "edit") {
        form.set("prompt", asked.text);
      }
      form.set(it.task === "edit" ? "image" : "file", asked.file ?? new Blob());
      return form;
    }
  }
}

/** What the browser shows. `after` is an address that only lives in this page. */
interface Result {
  text?: string;
  before?: string;
  after?: string;
  sound?: string;
  data?: unknown;
}

async function read(
  model: Model,
  asked: Asked,
  response: Response,
  show: (result: Result) => void,
): Promise<void> {
  switch (model.inference.task) {
    case "chat": {
      let text = "";
      for await (const piece of pieces(response)) {
        text += piece;
        show({ text });
      }
      return;
    }
    case "speech":
      return show({ sound: URL.createObjectURL(await response.blob()) });
    case "images":
      return show({
        before: URL.createObjectURL(asked.file ?? new Blob()),
        after: URL.createObjectURL(await response.blob()),
      });
    case "generation":
    case "edit": {
      const { data } = (await response.json()) as { data: { b64_json: string }[] };
      return show({
        before: asked.file && URL.createObjectURL(asked.file),
        after: `data:image/png;base64,${data[0].b64_json}`,
      });
    }
    case "transcription":
      return show({ text: ((await response.json()) as { text: string }).text });
    case "embeddings": {
      const { data } = (await response.json()) as { data: { embedding: number[] }[] };
      const vector = data[0].embedding;
      const first = vector.slice(0, 5).map((one) => one.toFixed(4));
      return show({ text: `${vector.length} numbers: ${first.join(", ")}…` });
    }
    case "rerank":
      return show({ data: ((await response.json()) as { results: unknown }).results });
    case "pipeline":
      return show({ data: ((await response.json()) as { outputs: unknown }).outputs });
  }
}

const TEXTS: Record<string, string> = {
  chat: "Your message",
  embeddings: "A text",
  rerank: "A question",
  speech: "What to say",
  generation: "What to draw. Never a person",
  edit: "What to change",
  pipeline: "A text",
};

function Shown({ result, title }: { result: Result; title: string }): ReactNode {
  if (result.sound) {
    return (
      <>
        <audio controls src={result.sound} aria-label="What the model said" />
        <p className="note">A machine speaks: the file says so. Say it too when you publish it.</p>
      </>
    );
  }
  if (result.after) {
    return (
      <>
        {result.before ? (
          <Compare before={result.before} after={result.after} alt="Your picture, changed" />
        ) : (
          <img className="made" src={result.after} alt="What the model drew" />
        )}
        <p>
          <a className="button" href={result.after} download={title}>
            Save the picture
          </a>
        </p>
      </>
    );
  }
  if (result.data !== undefined) {
    return (
      <pre tabIndex={0} aria-label="The answer">
        {JSON.stringify(result.data, null, 2)}
      </pre>
    );
  }
  return <p className="said">{result.text}</p>;
}

/** Calls one model from the page, with the session of the customer in place of a key. */
export function Playground({
  api,
  model,
  onAnswer,
  wait = pause,
}: {
  api: Api;
  model: Model;
  onAnswer?: () => void;
  wait?: (seconds: number) => Promise<void>;
}) {
  const { inference: it } = model;
  const [asked, setAsked] = useState<Asked>({ text: "", more: "", voice: it.voices?.[0] ?? "" });
  const [state, setState] = useState("");
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result>();

  // The pictures and the sounds only live in the browser, and only while they are shown.
  const { before, after, sound } = result ?? {};
  useEffect(
    () => () =>
      [before, after, sound].forEach((one) => one?.startsWith("blob:") && URL.revokeObjectURL(one)),
    [before, after, sound],
  );

  const sees = it.pipeline === "image-classification" || it.pipeline === "object-detection";
  const needsFile = sees || ["images", "edit", "transcription"].includes(it.task);
  const takesFile = needsFile || it.abilities.includes("vision");
  const takesText = !sees && !["images", "transcription"].includes(it.task);
  const labels = it.pipeline === "zero-shot-classification";
  const change = (values: Partial<Asked>) => setAsked({ ...asked, ...values });

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setResult(undefined);
    setState("Sending…");
    try {
      const body = await request(model, asked);
      const response = await call(body);
      setState("The model works…");
      await read(model, asked, response, setResult);
      onAnswer?.();
    } catch (failure) {
      setError(explain(failure));
    } finally {
      setState("");
    }
  }

  /** Sends it again while the machine starts: a refused request costs nothing. */
  async function call(body: object | FormData | Blob): Promise<Response> {
    const path = it.task === "images" ? `${it.route}${model.id}` : it.route;
    for (let turn = 1; ; turn += 1) {
      try {
        return await api.tryModel(path, body);
      } catch (failure) {
        const starts = failure instanceof ApiError && failure.code === "model_starting";
        if (!starts || turn === TRIES) {
          throw failure;
        }
        setState(`The machine is starting. Next try in ${failure.after} seconds…`);
        await wait(failure.after);
      }
    }
  }

  return (
    <>
      <form onSubmit={submit} className="playground">
        {takesText && (
          <label>
            {TEXTS[it.task]}
            <textarea
              required
              rows={it.task === "generation" || it.task === "edit" ? 2 : 4}
              maxLength={4000}
              value={asked.text}
              onChange={(event) => change({ text: event.target.value })}
            />
          </label>
        )}
        {(it.task === "rerank" || labels) && (
          <label>
            {labels ? "The labels, one on each line" : "The documents, one on each line"}
            <textarea
              required
              rows={4}
              value={asked.more}
              onChange={(event) => change({ more: event.target.value })}
            />
          </label>
        )}
        {it.voices && (
          <label>
            Voice
            <select value={asked.voice} onChange={(event) => change({ voice: event.target.value })}>
              {it.voices.map((voice) => (
                <option key={voice}>{voice}</option>
              ))}
            </select>
          </label>
        )}
        {takesFile && (
          <label>
            {it.task === "transcription"
              ? "A sound: WAV, FLAC, OGG or MP3, 10 minutes at most"
              : `A picture: JPEG${needsFile ? ", PNG or WebP" : " or PNG, if you want"}`}
            <input
              type="file"
              accept={it.task === "transcription" ? SOUNDS : PICTURES}
              required={needsFile}
              onChange={(event) => change({ file: event.target.files?.[0] })}
            />
          </label>
        )}
        <button disabled={Boolean(state)}>Send</button>
      </form>
      <div role="status">{state && <p className="busy">{state}</p>}</div>
      {error && <Notice kind="error">{error}</Notice>}
      {result && (
        <div className="result" aria-live="polite">
          <Shown result={result} title={`${model.id}.png`} />
        </div>
      )}
    </>
  );
}
