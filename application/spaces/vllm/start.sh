#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Serves the model of the Space, from its safetensors and at its revision. The code of its
# repository is never run: --trust-remote-code is not given.
set -eu

case "$TASK" in
chat) set -- ;;
embeddings | rerank) set -- --runner pooling ;;
*)
    echo "TASK is chat, embeddings or rerank" >&2
    exit 1
    ;;
esac

# What the customers write is not logged.
exec vllm serve "$REPOSITORY" --revision "$REVISION" --tokenizer-revision "$REVISION" \
    --load-format safetensors --served-model-name model --max-model-len "$CONTEXT" \
    --max-num-seqs "${SLOTS:-4}" --host 0.0.0.0 --port 7860 --disable-access-log-for-endpoints /health \
    --no-enable-log-requests "$@"
