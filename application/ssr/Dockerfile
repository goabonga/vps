# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of the ssr, with the build of the web app that it serves. Build it from application/:
#   docker build --file ssr/Dockerfile .

# The web app, built by Vite. .npmrc keeps the packages from running scripts.
FROM docker.io/library/node:24-trixie-slim@sha256:fc3d17e5f2086c620cceb5410af6a7b1e44e6e3079865fbd991101784c896fe6 AS web

WORKDIR /web

COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --no-audit --no-fund

COPY web/ ./
RUN npm run build


# Debian 13 and Python 3.13 in the two next stages: what the first one installs runs in the
# second.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9 /uv /usr/local/bin/uv

WORKDIR /app

# The locked dependencies first: this layer is reused until uv.lock or a pyproject.toml of
# the workspace changes.
COPY pyproject.toml uv.lock ./
COPY ssr/pyproject.toml ssr/
RUN uv sync --frozen --no-dev --no-install-workspace --package vps-ssr

COPY ssr/src/ ssr/src/
RUN uv sync --frozen --no-dev --no-editable --package vps-ssr


# No shell, no package manager and no node. Only the installed packages and the build of the
# web app are copied: the interpreter is the one of this image.
FROM gcr.io/distroless/python3-debian13:nonroot@sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0

ENV PYTHONPATH=/app/site-packages \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    WEB_DIST=/app/web

COPY --from=build /app/.venv/lib/python3.13/site-packages /app/site-packages
COPY --from=web /web/dist /app/web

WORKDIR /app

# The user "nonroot" of the image, by its number: Kubernetes checks that it is not root.
USER 65532

EXPOSE 8000

ENTRYPOINT ["/usr/bin/python3", "-m", "uvicorn"]
CMD ["vps_ssr.main:app", "--host", "0.0.0.0", "--port", "8000"]
