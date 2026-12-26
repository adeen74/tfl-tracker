variable "docker_host" {
  description = "Docker daemon socket (Docker Desktop on macOS)"
  type        = string
  default     = "unix:///Users/adeenchaudhary/.docker/run/docker.sock"
}

variable "host_port" {
  description = "Port on your machine"
  type        = number
  default     = 8080
}

variable "tfl_app_key" {
  description = "TfL API key (set with TF_VAR_tfl_app_key, never commit it)"
  type        = string
  sensitive   = true
  default     = "PASTE_YOUR_API_KEY_HERE"
}

variable "image" {
  description = "Image to run (a local build now, ghcr.io/adeen74/tfl-tracker later)"
  type        = string
  default     = "tfl-tracker:local"
}
