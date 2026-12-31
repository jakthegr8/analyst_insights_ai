# The Azure services of version C (docs/azure-stack.md, section 8) and the web application.
# Rules: docs/specs/16-azure-deployment.md. Guide: docs/deployment.md.
# Run these files through infra/azure/deploy.sh. No file here holds a secret.

terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
  }
  # deploy.sh gives the path. The state holds keys of the storage account, and a checkout can
  # be removed: the state stays outside the checkout.
  backend "local" {}
}

# The subscription is ARM_SUBSCRIPTION_ID, which deploy.sh sets from the Azure sign-in.
provider "azurerm" {
  storage_use_azuread = true # the storage account takes no key
  # By default the provider registers about 50 resource providers on the subscription at its
  # first run. This stack needs four: only these are registered, and only when they are not.
  resource_provider_registrations = "none"
  resource_providers_to_register = [
    "Microsoft.CognitiveServices",
    "Microsoft.Search",
    "Microsoft.Storage",
    "Microsoft.Web",
  ]
  features {
    storage {
      data_plane_available = false # no queue and no website: nothing to read with a key
    }
  }
}

data "azurerm_client_config" "current" {}

locals {
  # The names of the storage account, the search service, the Foundry resource and the web
  # application are unique in all of Azure: a suffix from the subscription.
  suffix = substr(sha1(data.azurerm_client_config.current.subscription_id), 0, 8)
  group  = azurerm_resource_group.main.name
  place  = azurerm_resource_group.main.location

  # The data roles that the adapters need (docs/specs/15-azure-adapters.md): role and scope.
  data_roles = merge({
    files        = ["Storage Blob Data Contributor", azurerm_storage_account.main.id]
    search       = ["Search Service Contributor", azurerm_search_service.main.id]
    search_index = ["Search Index Data Contributor", azurerm_search_service.main.id]
    ai           = ["Cognitive Services User", azurerm_cognitive_account.ai.id]
    models       = ["Cognitive Services OpenAI User", azurerm_cognitive_account.ai.id]
    }, {
    for account in azurerm_cognitive_account.parser : "parser" => ["Cognitive Services User", account.id]
    }, {
    for account in azurerm_storage_account.notes : "notes" => ["Storage Blob Data Contributor", account.id]
  })

  # The settings of the application. No secret: every sign-in is Microsoft Entra ID.
  settings = merge({
    AIA_ADAPTERS         = jsonencode({ for port in ["files", "parser", "search", "models", "speech"] : port => "azure" })
    AIA_AZURE_BLOB_URL   = trimsuffix(azurerm_storage_account.main.primary_blob_endpoint, "/")
    AIA_AZURE_SEARCH_URL = "https://${azurerm_search_service.main.name}.search.windows.net"
    AIA_AZURE_AI_URL     = "https://${azurerm_cognitive_account.ai.custom_subdomain_name}.cognitiveservices.azure.com"
    # The voices and the transcription are in Canada Central and not in Canada East.
    AIA_AZURE_SPEECH_URL           = "https://${try(azurerm_cognitive_account.parser[0], azurerm_cognitive_account.ai).custom_subdomain_name}.cognitiveservices.azure.com"
    AIA_AZURE_DEPLOYMENTS          = jsonencode(var.deployment_of_role)
    AIA_MODEL_PRICES_USD_PER_TOKEN = jsonencode(local.prices)
    }, {
    for account in azurerm_cognitive_account.parser :
    "AIA_AZURE_PARSER_URL" => "https://${account.custom_subdomain_name}.cognitiveservices.azure.com"
    }, {
    for account in azurerm_storage_account.notes :
    "AIA_AZURE_NOTES_BLOB_URL" => trimsuffix(account.primary_blob_endpoint, "/")
    }, {
    for account in azurerm_storage_account.notes : "AIA_AZURE_NOTES_INDEX" => "internal"
  })

  # A price value that is left out is null here, and the application refuses a null.
  prices = {
    for name, price in var.model_prices_usd_per_token :
    name => { for kind, value in price : kind => value if value != null }
  }
}

resource "azurerm_resource_group" "main" {
  name     = "rg-${var.name}"
  location = var.location
}

# --- Files, lists and records ---------------------------------------------------------------

resource "azurerm_storage_account" "main" {
  name                            = "${replace(var.name, "-", "")}${local.suffix}"
  resource_group_name             = local.group
  location                        = local.place
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false # sign-in with Microsoft Entra ID only

  blob_properties {
    versioning_enabled = true # an earlier version of a list or of a record stays
    # A deleted blob, version or container can be restored for a week.
    delete_retention_policy {
      days = 7
    }
    container_delete_retention_policy {
      days = 7
    }
  }

  lifecycle {
    prevent_destroy = true # the reports, the passages, the lists and the records
  }
}

resource "azurerm_storage_container" "area" {
  for_each           = toset(["raw", "passages", "facts", "records"])
  name               = each.key
  storage_account_id = azurerm_storage_account.main.id
}

# The private notes (docs/specs/19-notes-and-drafts.md). An erased note must be gone, so this
# account keeps no earlier version and no deleted file, which is what the account above is for.
# The application makes the index `internal` on the search service itself.
resource "azurerm_storage_account" "notes" {
  count                           = var.private_notes ? 1 : 0
  name                            = "${replace(var.name, "-", "")}n${local.suffix}"
  resource_group_name             = local.group
  location                        = local.place
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false

  blob_properties {
    versioning_enabled = false
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_storage_container" "notes" {
  count              = var.private_notes ? 1 : 0
  name               = "notes"
  storage_account_id = azurerm_storage_account.notes[0].id
}

# A live test writes under `test/` and cannot remove an earlier version of a blob: a rule does.
resource "azurerm_storage_management_policy" "test_files" {
  storage_account_id = azurerm_storage_account.main.id

  rule {
    name    = "remove-test-files"
    enabled = true
    filters {
      blob_types   = ["blockBlob"]
      prefix_match = [for area in sort(keys(azurerm_storage_container.area)) : "${area}/test/"]
    }
    actions {
      base_blob {
        delete_after_days_since_modification_greater_than = 1
      }
      version {
        delete_after_days_since_creation = 1
      }
    }
  }
}

# --- Models, parser, Prompt Shields and the personal-data check ------------------------------

resource "azurerm_cognitive_account" "ai" {
  name                  = "${var.name}-ai-${local.suffix}"
  resource_group_name   = local.group
  location              = coalesce(var.models_location, local.place)
  kind                  = "AIServices"
  sku_name              = "S0"
  custom_subdomain_name = "${var.name}-ai-${local.suffix}"
  local_auth_enabled    = false # sign-in with Microsoft Entra ID only

  # A Foundry resource, as `az cognitiveservices account create --kind AIServices` makes it.
  project_management_enabled = true
  identity {
    type = "SystemAssigned"
  }
}

# The parser alone, when the models are in another region: it holds no model deployment.
resource "azurerm_cognitive_account" "parser" {
  count                 = var.models_location == null ? 0 : 1
  name                  = "${var.name}-parser-${local.suffix}"
  resource_group_name   = local.group
  location              = local.place
  kind                  = "AIServices"
  sku_name              = "S0"
  custom_subdomain_name = "${var.name}-parser-${local.suffix}"
  local_auth_enabled    = false # sign-in with Microsoft Entra ID only

  project_management_enabled = true
  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_cognitive_deployment" "model" {
  for_each             = var.model_deployments
  name                 = each.key
  cognitive_account_id = azurerm_cognitive_account.ai.id

  model {
    format  = "OpenAI"
    name    = each.value.model
    version = each.value.version
  }
  sku {
    name     = each.value.kind
    capacity = each.value.capacity
  }
}

# --- Search -----------------------------------------------------------------------------------

resource "azurerm_search_service" "main" {
  name                         = "${var.name}-search-${local.suffix}"
  resource_group_name          = local.group
  location                     = local.place
  sku                          = "basic" # 1 replica and 1 partition
  semantic_search_sku          = "standard"
  local_authentication_enabled = false # sign-in with Microsoft Entra ID only

  lifecycle {
    prevent_destroy = true # the index: a new one needs a whole load
  }
}

# --- The web application ----------------------------------------------------------------------

resource "azurerm_service_plan" "app" {
  name                = "${var.name}-plan"
  resource_group_name = local.group
  location            = local.place
  os_type             = "Linux"
  sku_name            = var.app_size
}

resource "azurerm_linux_web_app" "app" {
  name                = "${var.name}-app-${local.suffix}"
  resource_group_name = local.group
  location            = local.place
  service_plan_id     = azurerm_service_plan.app.id
  https_only          = true

  # No publishing password: `az webapp deploy` sends the package with the Azure sign-in.
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false

  identity {
    type = "SystemAssigned" # the adapters sign in with it
  }

  site_config {
    always_on  = true
    ftps_state = "Disabled"
    # One process: the sessions, the limits and the lists are in the memory of the process.
    app_command_line = "python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log"
    # The front end of the platform speaks HTTP/2 to the browser, and HTTP/1.1 to the one process.
    http2_enabled = true
    # The platform asks every minute. It replaces the one instance only after an hour of failures.
    health_check_path                 = "/healthz"
    health_check_eviction_time_in_min = 10 # the provider asks for it: one instance is never evicted

    application_stack {
      python_version = "3.12"
    }

    # Closed to every address that `allowed_ips` does not name. The same for the deployment site.
    ip_restriction_default_action = "Deny"
    scm_use_main_ip_restriction   = true
    dynamic "ip_restriction" {
      for_each = var.allowed_ips
      content {
        name       = "allowed-${ip_restriction.key}"
        ip_address = ip_restriction.value
        action     = "Allow"
        priority   = 100 + ip_restriction.key
      }
    }
  }

  app_settings = merge(local.settings, {
    SCM_DO_BUILD_DURING_DEPLOYMENT      = "true" # the platform installs requirements.txt
    WEBSITES_CONTAINER_START_TIME_LIMIT = "1800" # seconds. A start reads every record of a turn
  }, var.app_settings)

  # The lines that the application prints: `az webapp log tail`.
  logs {
    http_logs {
      file_system {
        retention_in_days = 7
        retention_in_mb   = 35
      }
    }
  }
}

# --- Data roles: no key, so each identity needs a role on each service ------------------------

resource "azurerm_role_assignment" "app" {
  for_each             = local.data_roles
  role_definition_name = each.value[0]
  scope                = each.value[1]
  principal_id         = azurerm_linux_web_app.app.identity[0].principal_id
  principal_type       = "ServicePrincipal" # a new identity: Azure must not look it up first
}

# The engineer who runs this: a load, the account tool and the live tests run on a laptop.
resource "azurerm_role_assignment" "engineer" {
  for_each             = local.data_roles
  role_definition_name = each.value[0]
  scope                = each.value[1]
  principal_id         = data.azurerm_client_config.current.object_id
}
