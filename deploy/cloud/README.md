# Cloud installation (AWS)

One environment (validation or production) for Ardva's cloud companies. Terraform makes the platform, the Helm chart
installs the application from the same images as on-premise.

| Part | What it is |
| --- | --- |
| `terraform/` | network across three zones, Kubernetes (EKS Auto Mode), PostgreSQL 16 (RDS, encrypted, two zones in production, point-in-time recovery for 35 days), the file bucket (versioned, encrypted, private; the application cannot delete), secrets, image registries |
| `../helm/ardva/` | migrations, API, worker, web, monthly partitions; no root, read-only file systems, the API reachable only through the web tier |

**State of this package:** the chart and the Terraform are checked for validity in CI. They have **not** been applied to
an AWS account yet. The first installation is therefore a rehearsal in the validation environment; correct this page
from it, and restore the database once (step 7) before any company is provisioned.

## Decide first

- **Region**: where companies' records are kept. It is part of the client's data protection agreement
  (`docs/pilot/runbook.md`), so Terraform has no default.
- The address (e.g. `https://ardva.example`) with an ACM certificate in that region.
- Who may read the Terraform state and the secret: they hold the database passwords and the key that opens stored
  authenticator secrets.

## Install

Tools: Terraform 1.10 or later, the AWS CLI, kubectl, Helm, Docker. `ENV` is `validation` or `production`.

1. **State bucket**, once per account: private, versioned, encrypted. Then `terraform/backend-$ENV.hcl`:

   ```hcl
   bucket = "<state bucket>"
   key    = "ardva/<validation or production>.tfstate"
   region = "<region>"
   ```

2. **Platform.** Put `region`, `environment`, `bucket_name` and `admin_cidrs` in `terraform/$ENV.tfvars`; read the plan
   before agreeing to it.

   ```sh
   cd deploy/cloud/terraform
   terraform init -reconfigure -backend-config=backend-$ENV.hcl
   terraform plan -var-file=$ENV.tfvars -out=$ENV.plan
   terraform apply $ENV.plan
   terraform output -raw helm_values > ../values-$ENV.yaml
   aws eks update-kubeconfig --region $REGION --name "$(terraform output -raw cluster_name)"
   ```

3. **Images.** Push the release's two images, already tested and scanned, to the registries in `values-$ENV.yaml`. A tag
   cannot be overwritten.

4. **Cluster objects.** Set the certificate in `cluster.yaml`, then:

   ```sh
   kubectl apply -f deploy/cloud/cluster.yaml
   curl -fsSo /tmp/rds-ca.pem "https://truststore.pki.rds.amazonaws.com/$REGION/$REGION-bundle.pem"
   kubectl -n ardva create configmap ardva-db-ca --from-file=ca.pem=/tmp/rds-ca.pem
   aws secretsmanager get-secret-value --region $REGION --secret-id "ardva-$ENV/app" --query SecretString --output text \
     | jq '{apiVersion:"v1",kind:"Secret",metadata:{name:"ardva",namespace:"ardva"},stringData:.}' | kubectl apply -f -
   ```

   SMTP and SMS passwords (`ARDVA_SMTP_PASSWORD`, `ARDVA_SMS_TOKEN`) go in the same secret when they are used.

5. **Application.** Add to `values-$ENV.yaml`: `publicUrl`, `images.tag`, `ingress.className: alb`, and `mail`/`sms` if used.
   Large migration loads answer after minutes, so the load balancer must wait as long as the web tier:
   `ingress.annotations: { alb.ingress.kubernetes.io/load-balancer-attributes: "idle_timeout.timeout_seconds=600" }`.

   ```sh
   helm upgrade --install ardva deploy/helm/ardva -n ardva -f deploy/cloud/values-$ENV.yaml --atomic --timeout 40m
   ```

   The migrations run first; if they fail the new version does not start.

6. **Address.** Point the DNS name at the load balancer (`kubectl -n ardva get ingress`). The API must answer only
   through it, over HTTPS.

7. **Check, and keep the evidence** (this is the cloud's IQ):
   - the installed migration and images match `deploy/onprem/iq/approved-configuration.json` and the release record;
   - another pod cannot reach the API directly (`kubectl run` a shell and try `ardva-api:8000`): network policy works;
   - upload and open a file; it is in the bucket, encrypted with the environment's key;
   - restore the database to a point in time as a new instance and run `deploy/dr/verify_restore.sql` on it. Record how
     long it took against the 4-hour target.

8. **First staff member:** `kubectl -n ardva exec -it deploy/ardva-api -- python -m app.cli create-staff --help`.

## Upgrades

Change control first. Validation environment, then production: push the images, set `images.tag`, run step 5. Migrations
only go forward, so note the time before starting: going back means restoring the database to that time.
Terraform changes: read the plan. It must never replace the database, the bucket or the key; deletion protection stops
the first two.

## Files from an earlier installation

`python -m app.cli copy-files --from-dir <folder>`, with the settings of the new store, copies every file and reads each one back.
