# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Pillow with a correction that no release holds yet: pillow/pyproject.toml tells until when.
FROM docker.io/library/python:3.13-trixie@sha256:c755b9da2bbf247d2ee0b9ea65436657f28b6e16fe086a8f5a3db99eea1d46de AS pillow
COPY pillow/ /pillow/
RUN pip wheel --no-deps --no-index --wheel-dir /wheels /pillow

# Image of the Space that retouches photographs. Hugging Face builds it from this directory.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS packages

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    MODELS=/app/models

WORKDIR /app

# First: what is installed satisfies the others, so that no other Pillow comes.
COPY --from=pillow /wheels/ /wheels/
RUN pip install --no-cache-dir --no-deps --no-index /wheels/*.whl
COPY requirements.txt ./
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.txt

FROM packages

# In the image, so that a start downloads nothing.
COPY fetch.py models.txt ./
RUN python fetch.py /app/models

COPY src/ src/

# The user that Hugging Face asks for.
USER 1000

EXPOSE 7860

CMD ["uvicorn", "inference_photo.app:app", "--host", "0.0.0.0", "--port", "7860", "--no-access-log"]
