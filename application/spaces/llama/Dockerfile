# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of the Spaces that serve a model with llama.cpp, on a processor. One Space for each model: Hugging
# Face gives the variables of the Space to this build.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS fetch

ARG REPOSITORY REVISION FILE SHA256 PROJECTOR="" PROJECTOR_SHA256=""

COPY fetch.py ./
RUN python fetch.py /models


FROM ghcr.io/ggml-org/llama.cpp:server@sha256:51eedc876589a6ac3f0d99b62aa37a538250801c3045e9fdf344cd3c3bdd63fe

ARG TASK CONTEXT
ENV TASK=$TASK CONTEXT=$CONTEXT

# In the image, so that a start downloads nothing.
COPY --from=fetch /models /models
COPY start.sh /start.sh

# The user that Hugging Face asks for.
USER 1000

EXPOSE 7860

ENTRYPOINT ["/bin/sh", "/start.sh"]
