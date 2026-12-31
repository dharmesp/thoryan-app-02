#!/bin/sh
# Runs as root only long enough to give the app user the settings volume (Fly volumes are
# created root-owned), then drops privileges and starts the app as "app" (uid 10001).
set -e
if [ -n "$DATA_DIR" ]; then
  mkdir -p "$DATA_DIR"
  chown -R app:app "$DATA_DIR"
fi
exec setpriv --reuid=app --regid=app --init-groups "$@"
