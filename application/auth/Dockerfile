# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

# Image of auth: the service, its migrations and its commands. Build it from application/:
#   docker build --file auth/Dockerfile .

# Debian 13 and Python 3.13 in both stages: what the first one installs runs in the second.
FROM docker.io/library/python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS build

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY --from=ghcr.io/astral-sh/uv:0.13.17@sha256:8378047194bd6f361220fb1a9af9cebb3f348ae967f2c7d5997d47fc3dd64fe9 /uv /usr/local/bin/uv

WORKDIR /app

# The locked dependencies first: this layer is reused until uv.lock or a pyproject.toml of
# the workspace changes.
COPY pyproject.toml uv.lock ./
COPY auth/pyproject.toml auth/
COPY bdd/pyproject.toml bdd/
RUN uv sync --frozen --no-dev --no-install-workspace --package vps-auth

COPY bdd/src/ bdd/src/
COPY auth/src/ auth/src/
RUN uv sync --frozen --no-dev --no-editable --package vps-auth


# No shell and no package manager. Only the installed packages are copied: the interpreter
# is the one of this image.
FROM gcr.io/distroless/python3-debian13:nonroot@sha256:ea9e345788506e3b546f48ac256f461ab4c98bd08360878ae27fb1ec500304f0

ENV PYTHONPATH=/app/site-packages \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=build /app/.venv/lib/python3.13/site-packages /app/site-packages

WORKDIR /app
COPY auth/alembic.ini ./

# The user "nonroot" of the image, by its number: Kubernetes checks that it is not root.
USER 65532

# No EXPOSE: it does not start without its key and its database, which the tests give it.
# Another module runs something else: "alembic upgrade head", "vps_auth.admin invite ...".
ENTRYPOINT ["/usr/bin/python3", "-m"]
CMD ["vps_auth.main"]
