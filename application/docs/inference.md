# Inference by subscription

One key and one API, in the format of OpenAI, for many open models: texts, code, vision,
embeddings, reranking, speech, pictures and small classifiers. Each model runs in a private Space
of Hugging Face, which starts when somebody calls it and is paused when nobody does.

**A proposal. Nothing is sold, and no Space of it exists yet.** Everything was tried against a
double of Hugging Face, with small models run for real on one computer. No graphics card was used.

The page and the emails call it Aiguillage: the constant `WORDING` of
`vps_api/inference/settings.py`, and nowhere else in the code.

## May it be sold? The question to settle first

Read on 24 December 2026. This is a reading, not legal advice.

| What | May it serve paying customers? | Where it is said |
| --- | --- | --- |
| Inference Providers and Endpoints, from a personal account, PRO included | **No** | [Supplemental terms, Inference Services](https://cdn-media.huggingface.co/landing/assets/Supplemental+Terms+-+Inference+Services.pdf): "for personal use and to Organization accounts" |
| Inference Endpoints, from an organisation | Not with texts, voices or pictures of people, without a written agreement | the same terms: no personal data "except as expressly agreed otherwise in writing" |
| Paid hardware of a Space, from an organisation | **Nothing forbids it, nothing allows it by name** | [Terms of service](https://huggingface.co/terms-of-service), and the supplemental terms of the Hub |
| CPU Basic and ZeroGPU | **Not clear.** They are made for demonstrations, and the quota of ZeroGPU belongs to the account that calls | the same, and [ZeroGPU](https://huggingface.co/docs/hub/spaces-zerogpu) |

**A wider catalogue does not change this answer.** It adds two things: each model has its own licence,
which some authors want passed on to the customers, and the content policy of Hugging Face applies to
what the Spaces make, hence the rules of use below.

So this is what the application does by default:

- customers are only served by **paid hardware**, or by a machine of one's own;
- free hardware only answers the addresses of `INFERENCE_OWNERS`, until `INFERENCE_HF_AGREEMENT`
  names a written agreement;
- ZeroGPU is not written: it only runs Gradio, and its quota would be the one of the owner for
  everybody.

Inference Endpoints are the alternative: they sleep and wake by themselves, from $0.033 an hour.
They are not used, for the clause on personal data: a customer of an API writes what they want in it.

**To send to Hugging Face before any sale** (legal@huggingface.co):

> We want to sell a subscription to an API that serves open models: texts, speech, pictures. Each
> model runs in a private Docker Space of our organisation (Team plan), on paid hardware, with or
> without a graphics card, started and paused by the API of the Hub. Our customers have no account at
> Hugging Face and never reach the Spaces themselves. We only offer models whose licence allows a
> commercial use, and we refuse sexual content and pictures of people.
> 1. Do your terms allow it, whatever the kind of model? 2. Is it allowed on CPU Basic or ZeroGPU?
> 3. In which region do these Spaces run, and does your data processing agreement cover the requests
> of our customers? 4. For the same use, would you rather have us use Inference Endpoints, and under
> which agreement on personal data?

## The problem, and for whom

A small team wants one model that the large sellers do not have: a translator, a classifier of its
own sector, a small model for its language. It must rent a machine that sleeps most of the day, and
learn to run it.

Here, a model is a file of twenty lines. The machine sleeps, wakes for a request, and everything
answers with the same key and the library that the program already has.

### Evidence, and its limits

- The well-known models already have many sellers, far cheaper than this one: see below.
- The Hub holds far more models than any seller serves. How many of them somebody would pay for is
  not known.
- **Nobody was asked.** No customer said that they would pay.

### Competitors

Prices read on 24 December 2026.

| Who | Price | Against this one |
| --- | --- | --- |
| [OpenRouter](https://openrouter.ai/docs/faq) | about $0.05 to $0.45 for a million tokens | **far cheaper**, always awake |
| [fal.ai](https://fal.ai/learn/tools/best-background-remover-apis-2026) | $0.0006 a second, or $0.01 to $0.02 a picture | cheaper, always awake |
| Hugging Face, Inference Endpoints | from $0.033 an hour | the same machines without a middleman, for who can run them |
| [Photoroom API](https://www.photoroom.com/api/pricing) | $0.02 a picture | cheaper and better, for photographs only |

A million tokens of Qwen3 1.7B costs 50 credits here: €2.90 on the plan Pro. With Qwen3 32B it is
about €63. **Nobody should buy a well-known model of texts here.** What remains is narrow: the models
that nobody else serves, one key for all of them, a price that cannot grow, and code that one can
read.

### The cheapest test of the demand

Publish the page alone, with its catalogue and its form "Ask for a model", and no payment. Show it
where people ask how to run a model. **Ten different people who ask for a model that no seller has,
and three who agree to pay €9 before it exists: go on. Fewer: stop.** It needs no Stripe and no
Hugging Face.

## What it costs, and what it brings

`uv run --all-packages python spaces/costs.py` computes these numbers again, for each model. The
prices of Hugging Face are real. **The times on a graphics card and the starts are computed from the
size of the model: nobody measured them.** The plans, €9 for 100 credits and €29 for 500, are
examples.

| One start for one request | Costs | Is asked |
| --- | --- | --- |
| a small model, on CPU Upgrade | $0.003 to $0.004 | about as much |
| up to 9 GB, on a T4 | $0.047 to $0.053 | $0.13 to $0.14 |
| up to 16 GB, on an L4 | $0.12 | $0.22 to $0.29 |
| up to 34 GB, on an L40S | $0.27 to $0.36 | $0.51 to $0.57 |
| 58 GB, on an A100 | $0.67 | $0.70 |

Whoever wakes a machine with a graphics card pays for its start, once. This is why the plans are not
cut by class of model: the same credit buys a small request or a part of a large one.

### What loses money

- **The size that loses money is the one that needs a graphics card**: most texts above 4 GB of
  weights, and every model that makes pictures. Not at each request, but as soon as the machine
  stays awake without work.
- A machine always on costs, each month: €20 on CPU Upgrade, €273 on a T4, €546 on an L4, €1,228 on
  an L40S and €1,706 on an A100.
- A request every five minutes keeps a machine awake and pays little. It eats the €29 of a Pro in 75
  hours on a T4, 38 on an L4, 17 on an L40S and 12 on an A100. `INFERENCE_BUDGET_CUSTOMER_DAY` stops
  it: nothing else does.
- A machine with a graphics card pays for itself when it works a third of the time that it is awake.
- The A100 leaves 3 cents for each start. If a start takes longer than its 11 computed minutes, it
  loses money.

| 20 customers, half on each plan: €367 a month | Costs | Left | Paid by |
| --- | --- | --- | --- |
| 4 small machines that never sleep | €101 | €266 | 12 Starter or 4 Pro |
| the same, and an L4 two hours a day | €145 | €221 | 18 Starter or 6 Pro |
| the same, and an L4 that never sleeps | €646 | **-€280** | 76 Starter or 23 Pro |

Before taxes, and without the time of the owner. The organisation, $20 a month, is counted.

**So: open small models first, and open a large one on request, with a short `idle` and a limit for
each customer.**

## The catalogue

A model is data: `api/src/vps_api/inference/models/<name>.toml` holds its repository, its pinned
revision, its task, its engine, its hardware, its context, its licence and its price. An engine that
supports its architecture serves it without a new line of code. Four engines exist, each in a
directory of `spaces/`:

| Engine | Serves |
| --- | --- |
| `llama` (llama.cpp) | GGUF: chat, code, vision, embeddings, reranking, on a processor or a small card |
| `vllm` | safetensors: larger models of texts and of vision, on a graphics card |
| `torch` (Transformers, Diffusers) | speech in both directions, translation, classifiers, detection, pictures |
| `photo` | the retouching of photographs, one family among the others |

### What was really run

On 24 December 2026, with two threads of one busy computer to approach CPU Basic, through the whole
service. **Not at Hugging Face.** The time is the one of a machine that is awake.

| Model | What it did | Time | Memory |
| --- | --- | --- | --- |
| `qwen3-1.7b` | 30 tokens; a function; an answer in JSON, once with a wrong year | 1.4 s; 6 s; 3 s | 3.7 GB |
| `granite-4.0-h-1b` | a short answer; a function | 6 to 10 s; 8 s | 2.1 GB |
| `qwen2.5-coder-0.5b` | 100 tokens | 1.8 s | 0.9 GB |
| `smolvlm-256m` | a photograph described in one short sentence | 16 s | 0.8 GB |
| `qwen3-embedding-0.6b` | 2 texts; 16 texts, 1952 tokens | 0.2 s; 25 s | 2.5 GB |
| `qwen3-reranker-0.6b` | 2 short texts; 9 texts, 786 tokens | 3 s; 11 s | 2.5 GB |
| `whisper-base` | 6 s of English, without a mistake. In French, 2 mistakes in a sentence | 7 s | 1.2 GB |
| `pocket-tts-english` | 5 s of voice, which `whisper-base` wrote down without a mistake | 1.6 s | 1.1 GB |
| `opus-fr-en` | a sentence, with a wrong word: "pier" for "platform" | 0.4 s | 0.8 GB |
| `vit-base` | a villa, taken for a monastery | 0.5 s | 0.8 GB |
| `distilbert-sentiment`, `bert-names`, `deberta-zero-shot` | a sentence or two each, right | 0.1 to 0.6 s | 0.6 to 0.8 GB |
| `rtdetr-v2` | a photograph of a building: nothing found | 0.9 s | 0.7 GB |
| `straighten`, `balance`, `upscale` | a photograph of 1920 px, no model | 0.03 to 3.4 s | 0.2 GB |
| `sky` | 4 good skies out of 11, with traces around cables | 5 to 18 s | 1.3 GB |

Run without the service, straight on their engine: `pocket-tts-french` (4 s of voice in 1.9 s),
`bk-sdm-tiny` (a picture in 224 s) and `background` (18 to 27 s, 6.8 GB). The api itself used up to
126 MB.

### What is only supported

**Nobody ran these. The page says so on each one.** Their engine lists their architecture, their
revision is pinned, and their hardware is computed from their size.

| Kind | Models |
| --- | --- |
| Chat | `qwen3-4b`, `qwen3-8b`, `qwen3-14b`, `qwen3-32b`, `gpt-oss-20b`, `ministral-3-3b`, `phi-4-mini` |
| Code | `qwen2.5-coder-7b`, `qwen3-coder-30b` |
| Vision | `qwen3-vl-4b`, `qwen3-vl-8b` |
| Embeddings, reranking | `bge-m3`, `qwen3-embedding-8b`, `bge-reranker-v2-m3` |
| Speech to text | `whisper-large-v3-turbo`, `parakeet-0.6b` |
| Pictures | `z-image-turbo`, `qwen-image`, `qwen-image-edit`, `flux.2-klein` |

### What waits for the owner

- **Terms to accept at Hugging Face, with the account of the owner**: `llama-3.1-8b`, `gemma-3-4b`
  and `flux.1-schnell`. Then name them in `INFERENCE_ACCEPTED_RISKS`, as `gate-gemma-3-4b`.
- **A licence that forbids some uses, to pass on to the customers**: Llama, Gemma,
  CreativeML-OpenRAIL-M and OpenRAIL++-M (`stable-diffusion-1.5`, `sdxl`, `bk-sdm-tiny`,
  `instruct-pix2pix`). Write these uses in the terms of sale, then name the licence in
  `INFERENCE_ACCEPTED_LICENSES`.
- `background`: its licence is MIT, but it was taught with DIS5K, which is for research. The risk is
  for the owner to take.

### What is refused

- A licence that forbids a commercial use, or that is not known: NLLB, MMS, Moirai, RMBG, SDXL
  Turbo, Harmonizer, SkyAR, SUPIR, SegFormer of NVIDIA, Kimi K2.
- A model labelled more freely than the one it comes from: SSD-1B and LCM Dreamshaper.
- Real-ESRGAN, Swin2SR, SwinIR and HAT: taught with pictures for research, and they invent detail.
- A model that needs its own code (`trust_remote_code`), and weights that are neither safetensors
  nor GGUF: a pickle can run code.
- What fits in no machine: the largest has 80 GB.
- **Video**: Wan 2.2 exists in Diffusers. It would need an engine that works for minutes on an L40S
  or an A100, jobs in place of answers, larger files to keep, and a check of the pictures. Not
  written: a minute of an A100 costs 4 cents, and a video takes many.
- A voice copied from a recording, and any picture of a person: they cannot be protected well.

### Adding a model

```sh
uv run --all-packages python spaces/check.py Qwen/Qwen3-4B-GGUF                   # may it be offered
uv run --all-packages python spaces/check.py Qwen/Qwen3-4B-GGUF --write qwen3-4b  # its entry
```

It reads the public page of the model without an account, and says the engine, the size, the memory,
the hardware, the licence, and what a start and a request would cost. A test then checks the entry.
In the cluster, `inference.compute.models` of the chart adds an entry without a new image.

## How it works

```text
browser or program -> api (VPS) -> private Space of the model at Hugging Face
                        |  keeper: starts, counts, pauses
                     PostgreSQL <- watchdog (VPS, another process)
```

- **The gateway computes nothing.** It checks the key and the rules of use, sets the credits aside,
  waits for the Space, sends the request, then charges what was done.
- **One start for many requests.** A row of the database is locked: several processes agree on it.
- **A Space is never paused under a request.** Each request holds a lease, and is given up before
  the lease ends.
- **Money first.** Before a start, and again for each period, the price of the next period is
  reserved against four limits: a day and a month, for everybody and for one customer. They are zero
  by default: nothing that is paid can start. The owner gets an email when one is reached.
- **A crash leaves nothing on.** A keeper that dies loses its place after 30 seconds and another
  process pauses the Space. If the whole api is dead, the watchdog does it. If the database is dead
  too, it pauses everything after ten minutes. As a last resort, the Space has a sleep time at
  Hugging Face.
- **What this does not cover**: the watchdog needs the VPS. If it is down, only the sleep time
  remains. If Hugging Face offers a limit of spending for Spaces, set it too: this was not checked.

### The API

| Route, under `/api` | For |
| --- | --- |
| `GET /v1/models` | the catalogue: abilities, price, licence, state of the machine. Public |
| `POST /v1/chat/completions` | chat, code and vision; a stream, tools and a JSON schema where the model has them |
| `POST /v1/embeddings`, `/v1/rerank` | vectors, and the order of documents |
| `POST /v1/audio/transcriptions`, `/v1/audio/speech` | speech in both directions |
| `POST /v1/images/generations`, `/v1/images/edits` | pictures, in base64 |
| `POST /v1/pipelines` | translation, classifiers, names, detection. Not a route of OpenAI |
| `POST /v1/images/{name}`, `/v1/jobs` | retouching, at once or for many pictures |

The tests call it with the library `openai`. A model that lacks what is asked answers
`model_lacks_ability`. A picture comes inside the request: no address of a customer is ever fetched.

### What a request costs its customer

Its price is on the page of the model, in credits. A failure, a refusal, a picture given back
unchanged and a machine that does not start cost nothing. A chat that the customer stops costs what
was written until then. At the end of the credits, the requests are refused: **never a bill**.

## The rules of use

They are in `vps_api/inference/policy.py`, and no setting turns them off.

| Rule | How it is enforced |
| --- | --- |
| nothing sexual with a minor, no sexual content | words in the requests, and in the answers of the chats; a model looks at each picture made |
| no picture of a person, real or not | words in the request; a model looks for people in the pictures sent and made |
| no copied voice | only the voices that come with the model: no route takes a recording to copy |
| say that a machine made it | a mark in the metadata of each picture and each sound; a voice also has the header `X-AI-Generated` |
| a way to report | the page "Report an abuse", open to everybody. The owner gets an email |
| a suspension | five refusals for sexual content in a day close the account, until the owner opens it again with `python -m vps_api.inference.moderation lift` |

**Their limits.** The words are in English and in French: what is said another way or in another
language passes. The model that looks at pictures makes mistakes on both sides. A mark in metadata is
easily removed. Nobody reads the chats.

**To confirm with a lawyer**:
[article 50](https://artificialintelligenceact.eu/transparency-rules-article-50/) of the European AI
Act asks whoever provides a system to mark what it generates in a format that machines read, and
whoever publishes a deepfake to say so. Is metadata enough? Who is the provider here, the author of
the model or the seller of the API? What must the seller do as a host under the Digital Services Act,
and how fast must a report be answered?

### Personal data

- Texts, sounds and pictures are not kept and never logged. Those of a job stay 60 minutes after its
  end.
- The position and the other metadata of a picture are removed on the VPS, before it leaves.
- Hugging Face computes: its machine sees the request. The region is not known, see the question
  above.
- The date, the model, the credits and the times of a request are kept for 400 days, without its
  content. A refusal is kept for a year, with its reason only.
- No health data: a private Space is not a certified host of health data.

## The emails

Each one leaves in plain text and in HTML, made from MJML: sign-in, order, delivery, missing payment,
renewal, cancellation, withdrawal, suspension, and three kinds for the owner. The sources are in
`api/src/vps_api/chevetre/emails/`, and `make emails` compiles them. They were looked at in Chromium,
not in a mail program.

## Try it

It needs Docker. In `application`:

```sh
make install images stack    # then http://127.0.0.1:8001
make demo-emails             # the last email, with the link to sign in
```

The payment page is a double of Stripe. The double of Hugging Face computes nothing: a chat counts,
a picture is grey.

## Settings

| Variable of the api | What it does |
| --- | --- |
| `INFERENCE_SPACES` | a list in JSON, one for each model: `name` (the one of the catalogue, or `photo`), `repository`, `hardware`; if needed `slots`, `queue`, `idle`, `start`, `lease`. For a machine of one's own: `name` and `url` |
| `INFERENCE_CATALOGUE` | a directory of more entries |
| `HF_ADMIN_TOKEN`, `HF_CALL_TOKEN` | the two tokens. They must differ |
| `INFERENCE_BUDGET_DAY`, `_MONTH`, `_CUSTOMER_DAY`, `_CUSTOMER_MONTH` | in cents of a dollar. Zero by default; for one customer, the limit of everybody |
| `INFERENCE_OWNERS` | the addresses that use everything without a subscription |
| `INFERENCE_HF_AGREEMENT`, `INFERENCE_ACCEPTED_RISKS`, `INFERENCE_ACCEPTED_LICENSES` | see above |
| `INFERENCE_WAIT_SECONDS`, `INFERENCE_KEEP_MINUTES` | 60 and 60 |
| `PLANS` | a list in JSON: `name`, `title`, `price_month`, `price_year`, `credits`, `per_minute`, `stripe_month`, `stripe_year` |

The charts have them under `inference` (vps-api) and `watchdog` (vps-run).

## Going live, small

1. **Do the cheapest test above.** Then send the question to Hugging Face and wait for its answer.
2. Create an organisation with the Team plan. Look in its billing settings for a limit of spending on
   Spaces.
3. Create two fine-grained tokens: one that writes the Spaces of the organisation, one that only
   reads them. Check that the second one can call a private Space: it was not tried.
4. Publish one small model. The command says what it would do, until `--yes`:

   ```sh
   HF_TOKEN=... uv run --all-packages --with huggingface_hub==2.8.0 python spaces/publish.py \
       qwen3-1.7b <organisation>/qwen3-1-7b --yes
   ```

   When it answers, pause it on its page. The gateway will start it.
5. Put the tokens in a secret of the cluster, with the keys `admin-token` and `call-token`.
6. Enable `inference.compute` with this Space, one's own address in `owners`, and a budget of 50 cents
   a day and 500 a month. Set the four limits: one that stays at zero closes everything. Enable
   `watchdog` of vps-run with the same list.
7. **Before any customer**, write down the time of a cold start. Kill the api during a request, then
   check on the page of the Space that it is paused.
8. Only then one model with a graphics card, for the owner alone: compare its start, its speed and
   its bill with `spaces/costs.py`, and write `tried` in its entry.
9. Stripe, in test mode: two prices for each plan, the portal, the webhook on
   `/api/chevetre/stripe`. The steps are those of #124.
10. Have a lawyer write what the page marks "TO COMPLETE", then set `termsVersion`. Only then, the
    live key.

## What is missing

- **The real Hugging Face was never called**: neither a start, nor a pause, nor a refusal, nor a bill.
- **No graphics card was used.** The images of the Spaces were not built either, and every number
  about a graphics card is computed.
- **The real Stripe was never called** either.
- **Pillow is not the published one.** 13.0.0 has CVE-2026-137940 (in ImageMath, which nothing here
  uses) and no release corrects it yet. `spaces/pillow` takes the published wheel, checks its hash,
  and compiles again the one library that has the fault, with the correction of Pillow. The
  workspace and the images of the Spaces install that version. `pip-audit` does not know it and
  skips it: `make scan-images` looks for the other faults of 13.0.0. A test fails once 13.1.0 is
  locked with the patch still there; `spaces/pillow/pyproject.toml` tells how to end it.
- The right of withdrawal: asking for the service to start ends it, as for a digital content in #124.
  For a service, a lawyer must say whether the days that were used must be paid instead.
- No region, no promise of availability, no invoice of its own: those of Stripe.

## The name

"Aiguillage" is what sends a train to its track. On 24 December 2026, the name was free on PyPI and
npm, and a public search found no close service. aiguillage.com belongs to somebody, and what it holds
could not be read. No search of registered trademarks was done.

## With #124

The accounts, the sign-in, the subscription and the webhooks are the commits of #124, so both can live
in one code. The routes, the cookie and the tables still say `chevetre`. Both sell subscriptions, and
only one can hold the page `/` today: keeping both needs two sites.
