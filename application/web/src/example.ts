// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** An installation that nobody runs. Its passwords show that they stay in the page. */
export const EXAMPLE = `services:
  cloud:
    image: nextcloud:31.0.2-apache
    environment:
      POSTGRES_HOST: cloud-db
      POSTGRES_PASSWORD: not-a-real-password
    volumes:
      - ./nextcloud:/var/www/html

  cloud-db:
    image: postgres:13-alpine
    environment:
      POSTGRES_PASSWORD: not-a-real-password

  photos:
    image: ghcr.io/immich-app/immich-server:\${IMMICH_VERSION:-v2.7.5}
    environment:
      DB_PASSWORD: another-fake-password

  photos-db:
    image: ghcr.io/immich-app/postgres:14-vectorchord0.4.3-pgvectors0.2.0

  films:
    image: jellyfin/jellyfin:10.10.3
`;
