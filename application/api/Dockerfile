# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of the api. Build it from application/:
#   docker build --file api/Dockerfile .

# Debian 13 and Python 3.13 in both stages: what the first one installs runs in the second.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d /uv /usr/local/bin/uv

WORKDIR /app

# The locked dependencies first: this layer is reused until uv.lock or a pyproject.toml of
# the workspace changes.
COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY bdd/pyproject.toml bdd/
RUN uv sync --frozen --no-dev --no-install-workspace --package vps-api

COPY bdd/src/ bdd/src/
COPY api/src/ api/src/
RUN uv sync --frozen --no-dev --no-editable --package vps-api


# No shell and no package manager. Only the installed packages are copied: the interpreter
# is the one of this image.
FROM gcr.io/distroless/python3-debian13:nonroot@sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0

ENV PYTHONPATH=/app/site-packages \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# The descriptions of accroc take tens of megabytes for a moment, and the container has little
# memory: one pool for all the threads, and the large blocks are given back at once.
ENV MALLOC_ARENA_MAX=1 \
    MALLOC_MMAP_THRESHOLD_=1000000

COPY --from=build /app/.venv/lib/python3.13/site-packages /app/site-packages

WORKDIR /app

# The user "nonroot" of the image, by its number: Kubernetes checks that it is not root.
USER 65532

EXPOSE 8000

ENTRYPOINT ["/usr/bin/python3", "-m", "uvicorn"]
CMD ["vps_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
