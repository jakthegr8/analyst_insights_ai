#!/usr/bin/env bash
# Creates the Azure services of version C and the web application, then deploys the code of
# this checkout. The services are the Terraform files of infra/azure/terraform.
#
#   infra/azure/deploy.sh --plan     shows what would change, and changes nothing
#   infra/azure/deploy.sh            shows the changes, asks, makes them, then deploys the code
#
# Guide, costs and the first run: docs/deployment.md. Rules: docs/specs/16-azure-deployment.md.
# The search service and the App Service plan cost money from the minute they exist.
set -euo pipefail

PLAN=0
case "${1:-}" in
  "") ;;
  --plan) PLAN=1 ;;
  *) # A mistyped option must not start a run that costs money.
    echo "Unknown option: $1. Give --plan, or no option." >&2
    exit 2 ;;
esac

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
# One private folder for each environment, outside the checkout: its settings and its state.
# The state holds keys of the storage account, and a checkout can be removed.
ENV_DIR="${AIA_ENV_DIR:-$HOME/.aia/azure}"
SETTINGS="$ENV_DIR/terraform.tfvars"
if [ ! -f "$SETTINGS" ]; then
  echo "No settings file. Copy infra/azure/terraform/terraform.tfvars.example to $SETTINGS and fill it in." >&2
  exit 1
fi

export ARM_SUBSCRIPTION_ID="${ARM_SUBSCRIPTION_ID:-$(az account show --query id --output tsv)}"
tf() { terraform -chdir="$ROOT/infra/azure/terraform" "$@"; }
# -reconfigure: the checkout may hold the state path of another environment. Nothing is moved.
(umask 077 && tf init -input=false -reconfigure -backend-config="path=$ENV_DIR/terraform.tfstate" >/dev/null)

if [ "$PLAN" = 1 ]; then
  tf plan -var-file="$SETTINGS"
  exit
fi

# First: a build that fails then changes nothing in Azure.
echo "Package: the application, the list of its libraries and the built front end"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
(cd "$ROOT/web" && npm ci --no-audit --no-fund --loglevel=error && npm run --silent build)
(cd "$ROOT" && uv export --quiet --locked --no-dev --output-file "$WORK/requirements.txt" &&
  zip -qr "$WORK/app.zip" app contracts web/dist/web/browser -x '*/__pycache__/*')
# The mark of this package: a file of the front end that no other package holds. The check at
# the end asks for it.
MARK="$RANDOM-$RANDOM-$RANDOM"
mkdir -p "$WORK/web/dist/web/browser"
echo "$MARK" >"$WORK/web/dist/web/browser/package-mark.txt"
(cd "$WORK" && zip -q app.zip requirements.txt web/dist/web/browser/package-mark.txt)

(umask 077 && tf apply -var-file="$SETTINGS") # shows the plan and asks before it changes anything

echo "Deploy: the platform installs the libraries, then starts the application (some minutes)"
GROUP="$(tf output -raw resource_group)"
APP="$(tf output -raw app_name)"
az webapp deploy --resource-group "$GROUP" --name "$APP" \
  --src-path "$WORK/app.zip" --type zip --track-status false --only-show-errors --output none
# The process of an earlier package can answer while the platform starts the new one. Stop it.
# The earlier package can come up once more all the same, when the platform still installs the
# libraries of this one (seen on 2026-12-25, for 2 minutes): the check below asks for the mark.
az webapp stop --resource-group "$GROUP" --name "$APP" --only-show-errors --output none
az webapp start --resource-group "$GROUP" --name "$APP" --only-show-errors --output none

# A start reads every list and every record of a turn from the storage: it grows with use.
URL="$(tf output -raw app_url)"
for _ in $(seq 120); do
  if [ "$(curl --fail --silent --max-time 10 "$URL/package-mark.txt")" = "$MARK" ] &&
    curl --fail --silent --max-time 10 --output /dev/null "$URL/healthz"; then
    echo "The application answers: $URL"
    exit
  fi
  sleep 10
done
echo "$URL does not serve this package after 20 minutes. Read the log: docs/deployment.md, section 6." >&2
exit 1
