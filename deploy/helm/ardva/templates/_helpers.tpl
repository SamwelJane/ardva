{{- define "ardva.labels" -}}
app.kubernetes.io/name: ardva
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Values.images.tag | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "ardva.selector" -}}
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .part }}
{{- end }}

{{- define "ardva.image" -}}
{{- $r := index .root.Values.images .part -}}
{{ required (printf "images.%s.repository is required" .part) $r.repository }}:{{ required "images.tag is required" .root.Values.images.tag }}
{{- end }}

{{- define "ardva.podSecurity" -}}
runAsNonRoot: true
seccompProfile: { type: RuntimeDefault }
{{- end }}

{{- define "ardva.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end }}

{{- define "ardva.dsn" -}}
{{- $db := .root.Values.database -}}
postgresql+psycopg://{{ .user }}:$({{ .password }})@{{ .host | default (required "database.host is required" $db.host) }}:{{ $db.port }}/{{ $db.name }}?sslmode={{ if $db.caConfigMap }}verify-full&sslrootcert=/etc/ardva/db-ca/ca.pem{{ else }}require{{ end }}
{{- end }}

{{- define "ardva.secretEnv" -}}
- name: {{ .key }}
  valueFrom: { secretKeyRef: { name: {{ required "secretName is required" .root.Values.secretName }}, key: {{ .key }}{{ if .optional }}, optional: true{{ end }} } }
{{- end }}

{{/* What the API and the worker share. */}}
{{- define "ardva.appEnv" -}}
- { name: ARDVA_ENVIRONMENT, value: {{ .Values.environment | quote }} }
- { name: ARDVA_PUBLIC_URL, value: {{ required "publicUrl is required" .Values.publicUrl | quote }} }
- { name: ARDVA_COOKIE_SECURE, value: "true" }
- { name: ARDVA_FILE_STORAGE, value: s3 }
- { name: ARDVA_S3_BUCKET, value: {{ required "storage.bucket is required" .Values.storage.bucket | quote }} }
- { name: ARDVA_S3_PREFIX, value: {{ .Values.storage.prefix | quote }} }
- { name: ARDVA_S3_REGION, value: {{ .Values.storage.region | quote }} }
- { name: ARDVA_S3_ENDPOINT_URL, value: {{ .Values.storage.endpointUrl | quote }} }
- { name: ARDVA_S3_KMS_KEY_ID, value: {{ .Values.storage.kmsKeyId | quote }} }
- { name: ARDVA_SMTP_HOST, value: {{ .Values.mail.smtpHost | quote }} }
- { name: ARDVA_SMTP_PORT, value: {{ .Values.mail.smtpPort | quote }} }
- { name: ARDVA_SMTP_USER, value: {{ .Values.mail.smtpUser | quote }} }
- { name: ARDVA_MAIL_FROM, value: {{ .Values.mail.from | quote }} }
- { name: ARDVA_SMS_URL, value: {{ .Values.sms.url | quote }} }
{{ include "ardva.secretEnv" (dict "root" . "key" "ARDVA_SECRET_BOX_KEY") }}
{{ include "ardva.secretEnv" (dict "root" . "key" "ARDVA_BADGE_PEPPER") }}
{{ include "ardva.secretEnv" (dict "root" . "key" "ARDVA_APP_PASSWORD") }}
{{- range list "ARDVA_SMTP_PASSWORD" "ARDVA_SMS_TOKEN" "AWS_ACCESS_KEY_ID" "AWS_SECRET_ACCESS_KEY" }}
{{ include "ardva.secretEnv" (dict "root" $ "key" . "optional" true) }}
{{- end }}
{{- end }}

{{- define "ardva.mounts" -}}
- { name: tmp, mountPath: /tmp }
{{- if .Values.database.caConfigMap }}
- { name: db-ca, mountPath: /etc/ardva/db-ca, readOnly: true }
{{- end }}
{{- end }}

{{- define "ardva.volumes" -}}
- { name: tmp, emptyDir: {} }
{{- if .Values.database.caConfigMap }}
- { name: db-ca, configMap: { name: {{ .Values.database.caConfigMap }} } }
{{- end }}
{{- end }}
