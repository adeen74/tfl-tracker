terraform {
  required_version = ">= 1.5"

  required_providers {
    docker = {
      source  = "kreuzwerker/docker"
      version = "~> 3.0"
    }
  }
}

provider "docker" {
  host = var.docker_host
}

# The image is built by the Dockerfile / CI; Terraform just looks it up and runs it
data "docker_image" "app" {
  name = var.image
}

resource "docker_container" "app" {
  name    = "tfl-tracker"
  image   = data.docker_image.app.id
  restart = "unless-stopped"

  env = [
    "PORT=5000",
    "TFL_APP_KEY=${var.tfl_app_key}",
  ]

  ports {
    internal = 5000
    external = var.host_port
  }
}
