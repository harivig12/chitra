#!/usr/bin/env bash
# Build and (re)start Chitra on this host, then wait until it is healthy.
#
#   ./deploy.sh          build the image, recreate the container, wait for /health
#   ./deploy.sh logs     follow the container log
#
# Uses `docker compose` when it exists; otherwise runs compose from the official docker:cli image
# against the host's Docker socket (paths are mounted at the same place, so ./data etc. match).
# .env holds the Immich API key: it is chmod 600 and kept out of Git.
set -euo pipefail
cd "$(dirname "$0")"
DIR=$PWD
say() { printf '[deploy] %s\n' "$*"; }
compose() {
  if docker compose version >/dev/null 2>&1; then
    docker compose --env-file .env "$@"
  else
    docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$DIR:$DIR" -w "$DIR" \
      docker:cli docker compose --env-file .env "$@"
  fi
}
[ "${1:-}" = logs ] && exec docker logs -f chitra
[ -f .env ] || { say ".env missing (cp example.env .env and fill it in)"; exit 1; }
chmod 600 .env
mkdir -p data
env_val() { grep -E "^$1=" .env | tail -n1 | cut -d= -f2- || true; }
PORT=$(env_val FRAME_PORT); PORT=${PORT:-8780}
ADMIN=$(env_val FRAME_ADMIN); ADMIN=$(printf '%s' "${ADMIN:-true}" | tr 'A-Z' 'a-z')
ADMIN_PORT=$(env_val FRAME_ADMIN_PORT); ADMIN_PORT=${ADMIN_PORT:-8781}
case "$ADMIN" in false|0|no|off) ADMIN=false ;; *) ADMIN=true ;; esac
say 'build and up -d'
compose up -d --build --remove-orphans
# Wait for the frame port and, when the admin page is on, the admin port too.
for _ in $(seq 1 45); do
  if curl -fsS "http://127.0.0.1:${PORT}/health" >/dev/null 2>&1 &&
     { [ "$ADMIN" = false ] || curl -fsS "http://127.0.0.1:${ADMIN_PORT}/health" >/dev/null 2>&1; }; then
    say "healthy: $(curl -fsS "http://127.0.0.1:${PORT}/health")"
    say "frame: http://<this-server>:${PORT}/"
    if [ "$ADMIN" = false ]; then say 'admin page: switched off (FRAME_ADMIN=false)'
    else say "admin: http://<this-server>:${ADMIN_PORT}/ (user admin; the first password is in: docker logs chitra)"; fi
    exit 0
  fi
  sleep 2
done
say 'not healthy after 90 s; last log lines:'
docker logs --tail 30 chitra || true
exit 1
