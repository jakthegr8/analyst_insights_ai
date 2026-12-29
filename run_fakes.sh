#!/usr/bin/env bash
# Runs the application on the fakes, on a copy of the fixture store.
#
#   ./run_fakes.sh                 http://127.0.0.1:8000, store in data/store (kept between runs)
#   PORT=9000 ./run_fakes.sh       another port
#   FRESH=1 ./run_fakes.sh         starts from a new copy of fixtures/store
#   MCP=1 ./run_fakes.sh           also serves the tools for AI agents: /mcp?as=p01
#
# The front end is served from web/dist when it is built: (cd web && npm run build).
set -euo pipefail
cd "$(dirname "$0")"

export AIA_STORE_ROOT="${AIA_STORE_ROOT:-data/store}"
if [ -n "${FRESH:-}" ]; then
  case "$AIA_STORE_ROOT" in
    data/*) rm -rf "$AIA_STORE_ROOT" ;;
    *) echo "FRESH=1 only clears a store under data/. Not cleared: $AIA_STORE_ROOT" >&2; exit 1 ;;
  esac
fi
if [ ! -d "$AIA_STORE_ROOT" ]; then
  mkdir -p "$(dirname "$AIA_STORE_ROOT")"
  cp -R fixtures/store "$AIA_STORE_ROOT"
  # Load the sample reports once. The application fills its index from the passage files.
  uv run python -m app.cli.load
fi

module=app.main
if [ -n "${MCP:-}" ]; then module=app.mcp_server; fi

# No access log: it would print the query strings, and the application logs each request itself.
exec uv run uvicorn "$module:app" --host 127.0.0.1 --port "${PORT:-8000}" --no-access-log
