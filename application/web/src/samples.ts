// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Model } from "./api";

export interface Sample {
  label: string;
  text: string;
}

/** What to copy to call a model. The library is the one of OpenAI, where it has the route. */
export function samples({ id, inference: it }: Model, base: string): Sample[] {
  const start = (more: string) =>
    `${more}import os\nfrom openai import OpenAI\n\nclient = OpenAI(base_url="${base}", api_key=os.environ["API_KEY"])\n`;
  const key = '--header "Authorization: Bearer $API_KEY"';
  const json = (body: object) =>
    `curl ${key} \\\n  --json '${JSON.stringify(body)}' \\\n  "${base}${it.route.replace("/v1", "")}"`;
  const python = (text: string, more = "") => ({ label: "Python", text: start(more) + text });
  const shell = (text: string) => ({ label: "Shell", text });
  switch (it.task) {
    case "chat": {
      const content = it.abilities.includes("vision")
        ? `[\n        {"type": "text", "text": "What is in this picture?"},\n        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{picture}"}},\n    ]`
        : '"Explain a mutex in two sentences."';
      const read = it.abilities.includes("vision")
        ? 'picture = base64.b64encode(open("a.jpg", "rb").read()).decode()\n'
        : "";
      return [
        python(
          `${read}answer = client.chat.completions.create(\n    model="${id}",\n    messages=[{"role": "user", "content": ${content}}],\n    stream=True,\n)\nfor piece in answer:\n    print(piece.choices[0].delta.content or "", end="")`,
          read && "import base64\n",
        ),
        shell(json({ model: id, messages: [{ role: "user", content: "Explain a mutex." }] })),
      ];
    }
    case "embeddings":
      return [
        python(
          `answer = client.embeddings.create(model="${id}", input=["a cat", "a train"])\nprint(len(answer.data[0].embedding))`,
        ),
        shell(json({ model: id, input: ["a cat", "a train"] })),
      ];
    case "rerank":
      return [
        shell(json({ model: id, query: "Who wakes up?", documents: ["The train", "The cat"] })),
      ];
    case "transcription":
      return [
        python(
          `with open("talk.mp3", "rb") as sound:\n    print(client.audio.transcriptions.create(model="${id}", file=sound).text)`,
        ),
        shell(
          `curl ${key} \\\n  --form model=${id} --form file=@talk.mp3 \\\n  "${base}/audio/transcriptions"`,
        ),
      ];
    case "speech":
      return [
        python(
          `client.audio.speech.create(\n    model="${id}",\n    voice="${it.voices?.[0] ?? ""}",\n    input="The train leaves at nine.",\n    response_format="wav",\n).write_to_file("said.wav")`,
        ),
      ];
    case "generation":
      return [
        python(
          `answer = client.images.generate(model="${id}", prompt="A lighthouse at dawn")\nopen("made.png", "wb").write(base64.b64decode(answer.data[0].b64_json))`,
          "import base64\n",
        ),
      ];
    case "edit":
      return [
        python(
          `with open("street.jpg", "rb") as picture:\n    answer = client.images.edit(model="${id}", image=picture, prompt="Make it snow")\nopen("changed.png", "wb").write(base64.b64decode(answer.data[0].b64_json))`,
          "import base64\n",
        ),
      ];
    case "pipeline":
      if (it.pipeline === "image-classification" || it.pipeline === "object-detection") {
        return [
          shell(
            `curl ${key} \\\n  --json "{\\"model\\": \\"${id}\\", \\"image\\": \\"data:image/jpeg;base64,$(base64 -w0 a.jpg)\\"}" \\\n  "${base}/pipelines"`,
          ),
        ];
      }
      return [
        shell(
          json({
            model: id,
            input: "The train is late.",
            ...(it.pipeline === "zero-shot-classification"
              ? { parameters: { candidate_labels: ["travel", "food"] } }
              : {}),
          }),
        ),
      ];
    case "images":
      return [
        shell(
          `curl --fail ${key} \\\n  --data-binary @before.jpg --output after.jpg \\\n  "${base}/images/${id}"`,
        ),
      ];
  }
}
