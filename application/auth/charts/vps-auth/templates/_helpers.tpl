{{- define "vps-auth.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "vps-auth.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "vps-auth.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "vps-auth.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "vps-auth.selectorLabels" -}}
app.kubernetes.io/name: {{ include "vps-auth.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- /* The settings of the service, without the secrets. */}}
{{- define "vps-auth.settings" -}}
{{- dict "product_name" .Values.productName "sign_up" .Values.signUp "second_factor" .Values.secondFactor "personal_token_days" .Values.personalTokenDays "clients" .Values.clients | toPrettyJson -}}
{{- end -}}

{{- define "vps-auth.databaseEnv" -}}
{{- with .Values.database -}}
- name: DATABASE_URL
  value: {{ printf "postgresql://%s@%s:%v/%s" .user .host .port .name | quote }}
{{- if .mtls.enabled }}
- name: DATABASE_TLS_CA_FILE
  value: /database-tls/ca.crt
- name: DATABASE_TLS_CERT_FILE
  value: /database-tls/tls.crt
- name: DATABASE_TLS_KEY_FILE
  value: /database-tls/tls.key
{{- end }}
{{- end -}}
{{- end -}}
