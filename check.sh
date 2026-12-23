#!/usr/bin/env bash
# The one command that runs every check of docs/contracts.md, section 11, item 1:
#
#   ./check.sh
#
# Python lint and type check, all Python tests, then for the Angular workspace: lint, unit
# tests, production build, and the end-to-end tests in Google Chrome on the fakes (they
# fail on a violation of the content security policy in the console).
# It stops at the first step that fails.
set -euo pipefail
cd "$(dirname "$0")"

step() { printf '\n== %s\n' "$1"; }

# Angular 19.2 runs on Node 18, 20 or 22. Take one from nvm when the shell has another.
node_ok() { node -e 'process.exit([18, 20, 22].includes(+process.versions.node.split(".")[0]) ? 0 : 1)' 2>/dev/null; }
if ! node_ok; then
  for bin in "${NVM_DIR:-$HOME/.nvm}"/versions/node/v2[02].*/bin; do
    if [ -x "$bin/node" ]; then PATH="$bin:$PATH"; fi
  done
  node_ok || { echo "Node 18, 20 or 22 is needed (see web/.nvmrc). Found: $(node -v 2>/dev/null || echo none)" >&2; exit 1; }
fi

step "Python: install"
uv sync --locked --quiet

step "Python: lint (ruff)"
uv run ruff check .

step "Python: type check (mypy)"
uv run mypy

step "Python: tests (pytest)"
uv run pytest

step "Web: install (node $(node -v))"
(cd web && npm ci --no-audit --no-fund --loglevel=error)

step "Web: API types match the contract"
(cd web && npm run --silent api:check)

step "Web: lint"
(cd web && npm run --silent lint)

step "Web: unit tests"
(cd web && npm test --silent)

step "Web: production build"
(cd web && npm run --silent build)

step "Web: end-to-end tests on the fakes"
(cd web && npm run --silent e2e)

printf '\nAll checks passed.\n'
