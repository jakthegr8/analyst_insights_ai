variable "allowed_ips" {
  description = "The addresses that may open the web application and deploy to it, in CIDR form. Every other address is refused."
  type        = list(string)

  validation {
    condition     = length(var.allowed_ips) > 0 && alltrue([for ip in var.allowed_ips : can(cidrhost(ip, 0))])
    error_message = "Give at least one address in CIDR form, for example 203.0.113.7/32. With none, a deployment cannot reach the application."
  }
}

variable "model_prices_usd_per_token" {
  description = "US dollars for one token, for each deployment name. The application does not start without them: the daily cost limit counts with them."
  type        = map(object({ input = number, output = number }))
}

variable "name" {
  description = "The start of every resource name. Another name makes a second environment in the same subscription."
  type        = string
  default     = "aia-poc"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,13}[a-z0-9]$", var.name))
    error_message = "3 to 15 characters: lower-case letters, digits and hyphens. The storage account name is built from it."
  }
}

variable "location" {
  description = "The Azure region of every resource."
  type        = string
  default     = "swedencentral"
}

variable "app_size" {
  description = "The size of the App Service plan. Basic B1 or larger: Always On needs it."
  type        = string
  default     = "B1"
}

# The defaults are models that a new subscription has quota for and that still take a new
# deployment. Change them when the subscription has quota for the models of docs/azure-stack.md.
# A deployment of the kind GlobalStandard may process a request in any Azure region.
# `chat-load` is the small model again, on the regional quota: the calls of a load (table and
# chart descriptions, summaries) use it, so a load of several reports at once does not take the
# tokens a minute of the questions.
variable "model_deployments" {
  description = "Deployment name to its model, model version, deployment kind and capacity in thousands of tokens a minute."
  type = map(object({
    model    = string
    version  = string
    kind     = string
    capacity = number
  }))
  default = {
    chat-small  = { model = "gpt-4.1-mini", version = "2025-04-14", kind = "GlobalStandard", capacity = 200 }
    chat-load   = { model = "gpt-4.1-mini", version = "2025-04-14", kind = "Standard", capacity = 200 }
    chat-writer = { model = "gpt-4o", version = "2024-11-20", kind = "Standard", capacity = 50 }
    embedding   = { model = "text-embedding-3-large", version = "1", kind = "Standard", capacity = 350 }
  }
}

variable "deployment_of_role" {
  description = "A role of contracts/ports.py, `support` or `embedding`, to the name of its deployment."
  type        = map(string)
  default = {
    router     = "chat-small"
    planner    = "chat-small"
    suggester  = "chat-small"
    support    = "chat-small"
    describer  = "chat-load"
    summariser = "chat-load"
    writer     = "chat-writer"
    embedding  = "embedding"
  }
}

variable "app_settings" {
  description = "More settings of the web application: a value of app/settings.py as AIA_<NAME>. Never a secret."
  type        = map(string)
  default     = {}
}
