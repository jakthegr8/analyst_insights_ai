#!/usr/bin/env bash
# Runs the application on the fakes, on a copy of the fixture store.
#
#   ./run_fakes.sh                 http://127.0.0.1:8000, store in data/store (kept between runs)
#   PORT=9000 ./run_fakes.sh       another port
#   FRESH=1 ./run_fakes.sh         starts from a new copy of fixtures/store
#
# The sign-in p01 keeps private notes, and the others read the sample notes. A recording as a note
# needs the fake voice, which writes down the same invented meeting each time:
#   AIA_NOTES_RECORDING=true AIA_ADAPTERS='{"files":"local","parser":"fake","search":"fake","models":"fake","speech":"fake"}' ./run_fakes.sh
#
# The tools for AI agents are at http://127.0.0.1:8000/mcp?as=p01 (docs/mcp.md).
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

# No access log: it would print the query strings, and the application logs each request itself.
exec uv run uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}" --no-access-log
