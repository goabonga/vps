#!/bin/bash
# Makes a copy of the database, checks it, and encrypts it for the key of the owner. Nothing is
# printed about what the database holds.
set -euo pipefail

plain=/work/plain

query() {
  psql --no-psqlrc --quiet --tuples-only --no-align --set=ON_ERROR_STOP=1 --command="$1"
}

# pg_dump keeps the tables from being altered until it ends, and a migration gives up after 5
# seconds: the copy gives way to who waits for it, then starts again.
give_way="select pg_terminate_backend(mine.pid) from pg_stat_activity mine
  where mine.usename = current_user and mine.application_name = 'pg_dump' and exists (
    select from pg_locks other where not other.granted and mine.pid = any (pg_blocking_pids(other.pid)))"

tables="select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
  where c.relkind = 'r' and n.nspname <> 'information_schema' and n.nspname !~ '^pg_' and not exists (
    select from pg_depend d where d.classid = 'pg_class'::regclass and d.objid = c.oid and d.deptype = 'e')"

copy() {
  local wanted found
  wanted=$(query "$tables") || return 1
  pg_dump --format=custom --compress=zstd:3 --lock-wait-timeout=5s --file="$plain" &
  while kill -0 $! 2> /dev/null; do
    query "$give_way" > /dev/null || true
    sleep 1
  done
  wait $! || return 1
  # Everything is read again, up to the last byte: a copy that is cut or empty is no copy.
  pg_restore --file=/dev/null "$plain" || return 1
  found=$(pg_restore --list "$plain" | grep -c ' TABLE DATA ' || true)
  if [ "$found" -lt "$wanted" ]; then
    echo "the copy has $found tables of $wanted" >&2
    return 1
  fi
}

for attempt in 1 2 3 4; do
  if copy; then break; fi
  if [ "$attempt" = 4 ]; then exit 1; fi
  echo "attempt $attempt failed, the next one starts in 10 seconds" >&2
  sleep 10
done

name=$(date -u +%Y-%m-%dT%H%M%SZ).dump.cms
recent=/work/copy/$BUCKET-recent/postgresql
mkdir -p "$recent"
openssl cms -encrypt -binary -stream -aes-256-gcm -outform DER -in "$plain" -out "$recent/$name" \
  -recip /certificate/tls.crt -keyopt rsa_padding_mode:oaep -keyopt rsa_oaep_md:sha256
rm "$plain"

# The first ones after 03:00 are kept for longer: three, in case one fails. So are the ones that
# scripts/copy-database.py asks for, and reads the name of.
if [ "${KEEP:-}" ] || [[ "$(date -u +%H%M)" =~ ^030|^031[0-4] ]]; then
  mkdir -p "/work/copy/$BUCKET-daily/postgresql"
  ln "$recent/$name" "/work/copy/$BUCKET-daily/postgresql/$name"
  echo "kept ${name%%.*}"
fi
# Alloy reads the size in this line.
echo "copied bytes=$(stat --format=%s "$recent/$name")"
