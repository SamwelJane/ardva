variable "region" {
  description = "Where company records are kept. No default: it is the client's data protection decision (docs/pilot/runbook.md)."
  type        = string
}

variable "environment" {
  description = "validation or production; each has its own state, network, database and bucket."
  type        = string
  validation {
    condition     = contains(["validation", "production"], var.environment)
    error_message = "Use validation or production."
  }
}

variable "bucket_name" {
  description = "Name of the bucket for files (unique across AWS)."
  type        = string
}

variable "kubernetes_version" {
  type    = string
  default = "1.36"
}

variable "admin_cidrs" {
  description = "Addresses the cluster is administered from (the office or VPN), e.g. [\"203.0.113.10/32\"]."
  type        = list(string)
  validation {
    condition     = length(var.admin_cidrs) > 0 && !contains(var.admin_cidrs, "0.0.0.0/0")
    error_message = "Name the addresses; the cluster is not administered from everywhere."
  }
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "db_instance_class" {
  type    = string
  default = "db.m7g.large"
}

variable "db_storage_gb" {
  type    = number
  default = 100
}
