#!/bin/sh
# Runs before the database: saves the secrets that .env does not set. A value in .env always wins.
set -eu

save() {  # name, value from .env, command that generates one
  file="/secrets/$1"
  value="$2"
  if [ -z "$value" ] && [ ! -s "$file" ]; then
    value=$($3)
    echo "$1: generated"
  fi
  if [ -n "$value" ]; then
    printf %s "$value" > "$file.tmp"
    chown 1000:1000 "$file.tmp"  # the user of the server; Postgres reads it as root
    chmod 400 "$file.tmp"
    mv "$file.tmp" "$file"
  fi
}

random_key() { head -c 32 /dev/urandom | base64 | tr '+/' '-_'; }  # also a valid Fernet key

save postgres_password "${POSTGRES_PASSWORD:-}" random_key
save secret_key "${SECRET_KEY:-}" random_key
