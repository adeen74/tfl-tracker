output "app_url" {
  value = "http://localhost:${var.host_port}"
}

output "health_url" {
  value = "http://localhost:${var.host_port}/health"
}
