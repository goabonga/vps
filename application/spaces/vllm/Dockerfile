# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of the Spaces that serve a large model with vLLM, on a graphics card. One Space for each
# model. The weights are too large for an image: they are downloaded at each start.
FROM docker.io/vllm/vllm-openai:v0.35.0@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56

COPY start.sh /start.sh

ENV HOME=/tmp HF_HOME=/tmp/hub VLLM_NO_USAGE_STATS=1

# The user that Hugging Face asks for.
USER 1000

EXPOSE 7860

ENTRYPOINT ["/bin/sh", "/start.sh"]
