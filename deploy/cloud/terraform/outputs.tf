output "cluster_name" { value = module.eks.cluster_name }
output "secret_name" { value = aws_secretsmanager_secret.app.name }

output "helm_values" {
  description = "Save as values-<environment>.yaml and add publicUrl, images.tag and the certificate (../README.md)."
  value = yamlencode({
    environment = var.environment
    secretName  = "ardva"
    images      = { for k, r in aws_ecr_repository.image : k => { repository = r.repository_url } }
    database    = { host = aws_db_instance.main.address, adminUser = aws_db_instance.main.username, caConfigMap = "ardva-db-ca" }
    storage     = { bucket = aws_s3_bucket.files.id, prefix = "files", region = var.region, kmsKeyId = aws_kms_key.data.arn }
    web         = { trustedProxies = [var.vpc_cidr] }
  })
}
