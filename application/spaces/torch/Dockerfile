# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of the Spaces that run a model of Transformers, Diffusers or Pocket TTS, on a processor.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    HOME=/tmp \
    HF_HOME=/tmp/hub \
    HF_HUB_DISABLE_TELEMETRY=1 \
    MODELS=/models

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.txt

COPY src/ src/
RUN mkdir /models && chown 1000 /models

# The user that Hugging Face asks for.
USER 1000

# In the image, so that a start downloads nothing.
ARG TASK REPOSITORY REVISION OPTIONS="{}"
RUN python -m inference_torch.fetch

EXPOSE 7860

CMD ["sh", "-c", "python -m inference_torch.fetch && exec uvicorn inference_torch.app:app --host 0.0.0.0 --port 7860 --no-access-log"]
