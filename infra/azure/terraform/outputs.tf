output "app_url" {
  description = "The address of the web application."
  value       = "https://${azurerm_linux_web_app.app.default_hostname}"
}

output "app_name" {
  value = azurerm_linux_web_app.app.name
}

output "resource_group" {
  value = local.group
}

output "settings" {
  description = "The settings for a run of the application on this machine, with the Azure sign-in of the engineer. No secret."
  value       = join("\n", [for name, value in local.settings : "export ${name}='${value}'"])
}
