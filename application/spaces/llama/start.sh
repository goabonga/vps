#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Serves the model of the Space. SLOTS requests share the machine; each has its own context.
# Hugging Face gives the number of processors in CPU_CORES.
set -eu

SERVER=${SERVER:-/app/llama-server}
MODELS=${MODELS:-/models}
SLOTS=${SLOTS:-2}

case "$TASK" in
chat)
    # A model may think aloud before it answers. Here it does not, unless it cannot do without.
    set -- --jinja --reasoning-budget 0
    if [ -f "$MODELS/projector.gguf" ]; then
        set -- "$@" --mmproj "$MODELS/projector.gguf"
    fi
    ;;
embeddings)
    set -- --ubatch-size "$CONTEXT" --batch-size "$CONTEXT" --embeddings
    ;;
rerank)
    set -- --ubatch-size "$CONTEXT" --batch-size "$CONTEXT" --reranking
    ;;
*)
    echo "TASK is chat, embeddings or rerank" >&2
    exit 1
    ;;
esac

# Only errors in the logs, and no cache: the requests hold what the customers wrote.
exec "$SERVER" --model "$MODELS/model.gguf" --alias model --parallel "$SLOTS" \
    --ctx-size $((SLOTS * CONTEXT)) --threads "${CPU_CORES:-2}" --host "${HOST:-0.0.0.0}" \
    --port "${PORT:-7860}" --log-verbosity 1 --no-slots --no-ui --no-cache-prompt --cache-ram 0 "$@"
