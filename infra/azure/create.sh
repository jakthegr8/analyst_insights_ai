#!/usr/bin/env bash
# Creates the Azure services of version C in the subscription of the Azure sign-in:
# one resource group, one storage account, one Foundry resource with its model deployments,
# and one search service. It prints the AIA_ settings and no secret.
#
#   infra/azure/create.sh            creates what is missing
#   infra/azure/create.sh --plan     prints what it would create, and changes nothing
#
# Running it again creates only what is missing, and sets the sign-in rules again: no key
# sign-in on any of the three services. Rules: docs/specs/15-azure-adapters.md.
# The search service costs money from the minute it exists: see docs/azure-stack.md.
set -euo pipefail

LOCATION="${AIA_AZURE_LOCATION:-swedencentral}"
GROUP="${AIA_AZURE_GROUP:-rg-aia-poc}"
# Model deployments: name, model, version, deployment type, thousands of tokens a minute.
# The defaults are models that a new subscription has quota for and that still take a new
# deployment. Change them when the subscription has quota for the models of docs/azure-stack.md.
# A GlobalStandard deployment may process a request in any Azure region.
# `chat-load` is the small model again, on the regional quota: the calls of a load (table and
# chart descriptions, summaries) use it, so a load of several reports at once does not take the
# tokens a minute of the questions.
DEPLOYMENTS="${AIA_AZURE_MODEL_DEPLOYMENTS:-chat-small:gpt-4.1-mini:2025-04-14:GlobalStandard:200
chat-load:gpt-4.1-mini:2025-04-14:Standard:200
chat-writer:gpt-4o:2024-11-20:Standard:50
embedding:text-embedding-3-large:1:Standard:350}"

PLAN=0
case "${1:-}" in
  "") ;;
  --plan) PLAN=1 ;;
  *) # A mistyped option must not start a run that costs money.
    echo "Unknown option: $1. Give --plan, or no option." >&2
    exit 2 ;;
esac

run() { # prints the step; runs it unless --plan was given
  echo "  + $*"
  [ "$PLAN" = 1 ] || "$@" --only-show-errors --output none
}
missing() { ! "$@" --only-show-errors --output none 2>/dev/null; }

SUBSCRIPTION="$(az account show --query id --output tsv)"
ME="$(az ad signed-in-user show --query id --output tsv)"
# Storage, search and Foundry names are unique in all of Azure: a suffix from the subscription.
SUFFIX="$(printf '%s' "$SUBSCRIPTION" | shasum | cut -c1-8)"
STORAGE="aiapoc${SUFFIX}"
SEARCH="aia-poc-search-${SUFFIX}"
AI="aia-poc-ai-${SUFFIX}"

echo "Subscription: $(az account show --query name --output tsv). Region: ${LOCATION}. Group: ${GROUP}."

echo "Resource group"
missing az group show --name "$GROUP" && run az group create --name "$GROUP" --location "$LOCATION"

echo "Storage account: files, lists and records"
missing az storage account show --name "$STORAGE" --resource-group "$GROUP" &&
  run az storage account create --name "$STORAGE" --resource-group "$GROUP" --location "$LOCATION" \
    --sku Standard_LRS --kind StorageV2 --access-tier Hot --https-only true --min-tls-version TLS1_2 \
    --allow-blob-public-access false --allow-shared-key-access false
# Also for an account that existed before: no key sign-in, no public blob.
run az storage account update --name "$STORAGE" --resource-group "$GROUP" \
  --allow-blob-public-access false --allow-shared-key-access false
run az storage account blob-service-properties update --account-name "$STORAGE" \
  --resource-group "$GROUP" --enable-versioning true
for container in raw passages facts records; do
  missing az storage container-rm show --storage-account "$STORAGE" --resource-group "$GROUP" \
    --name "$container" &&
    run az storage container-rm create --storage-account "$STORAGE" --resource-group "$GROUP" \
      --name "$container"
done

# A live test writes under `test/` and cannot remove an earlier version of a blob: a rule does.
TEST_FILES='{"rules": [{"enabled": true, "name": "remove-test-files", "type": "Lifecycle",
  "definition": {"filters": {"blobTypes": ["blockBlob"],
      "prefixMatch": ["raw/test/", "passages/test/", "facts/test/", "records/test/"]},
    "actions": {"baseBlob": {"delete": {"daysAfterModificationGreaterThan": 1}},
      "version": {"delete": {"daysAfterCreationGreaterThan": 1}}}}}]}'
# Only when the account has no rules: `create` would replace the rules of an engineer.
missing az storage account management-policy show --account-name "$STORAGE" \
  --resource-group "$GROUP" &&
  run az storage account management-policy create --account-name "$STORAGE" \
    --resource-group "$GROUP" --policy "$TEST_FILES"

echo "Foundry resource: models, parser, Prompt Shields, personal-data check"
missing az cognitiveservices account show --name "$AI" --resource-group "$GROUP" &&
  run az cognitiveservices account create --name "$AI" --resource-group "$GROUP" \
    --location "$LOCATION" --kind AIServices --sku S0 --custom-domain "$AI" --yes
AI_ID="/subscriptions/${SUBSCRIPTION}/resourceGroups/${GROUP}/providers/Microsoft.CognitiveServices/accounts/${AI}"
# No key sign-in: the adapters use Microsoft Entra ID only.
run az resource update --ids "$AI_ID" --set properties.disableLocalAuth=true
while IFS=: read -r name model version kind capacity; do
  [ -n "$name" ] || continue
  missing az cognitiveservices account deployment show --name "$AI" --resource-group "$GROUP" \
    --deployment-name "$name" &&
    run az cognitiveservices account deployment create --name "$AI" --resource-group "$GROUP" \
      --deployment-name "$name" --model-format OpenAI --model-name "$model" \
      --model-version "$version" --sku-name "$kind" --sku-capacity "$capacity"
done <<<"$DEPLOYMENTS"

echo "Search service: Basic, one replica, one partition, semantic ranker on"
missing az search service show --name "$SEARCH" --resource-group "$GROUP" &&
  run az search service create --name "$SEARCH" --resource-group "$GROUP" --location "$LOCATION" \
    --sku basic --replica-count 1 --partition-count 1 --semantic-search standard \
    --disable-local-auth true
run az search service update --name "$SEARCH" --resource-group "$GROUP" --disable-local-auth true

echo "Data roles of the signed-in engineer"
grant() { # role, scope
  run az role assignment create --assignee-object-id "$ME" --assignee-principal-type User \
    --role "$1" --scope "$2"
}
BASE="/subscriptions/${SUBSCRIPTION}/resourceGroups/${GROUP}/providers"
grant "Storage Blob Data Contributor" "${BASE}/Microsoft.Storage/storageAccounts/${STORAGE}"
grant "Search Service Contributor" "${BASE}/Microsoft.Search/searchServices/${SEARCH}"
grant "Search Index Data Contributor" "${BASE}/Microsoft.Search/searchServices/${SEARCH}"
grant "Cognitive Services User" "$AI_ID"
grant "Cognitive Services OpenAI User" "$AI_ID"

cat <<EOF

Settings of the application (no secret):
  export AIA_ADAPTERS='{"files": "azure", "parser": "azure", "search": "azure", "models": "azure"}'
  export AIA_AZURE_BLOB_URL=https://${STORAGE}.blob.core.windows.net
  export AIA_AZURE_SEARCH_URL=https://${SEARCH}.search.windows.net
  export AIA_AZURE_AI_URL=https://${AI}.cognitiveservices.azure.com
For the default deployments of this script:
  export AIA_AZURE_DEPLOYMENTS='{"router": "chat-small", "planner": "chat-small", "suggester": "chat-small", "support": "chat-small", "describer": "chat-load", "summariser": "chat-load", "writer": "chat-writer", "embedding": "embedding"}'
Also set AIA_MODEL_PRICES_USD_PER_TOKEN, with an "input" and an "output" price in US dollars a
token for each deployment name: the application does not start without them. The prices are in
the Azure price list of the region.
A role can take some minutes to work after it is given.
EOF
