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
{{- dict "product_name" .Values.productName "sign_up" .Values.signUp "second_factor" .Values.secondFactor "personal_token_days" .Values.personalTokenDays "limits" .Values.limits "clients" .Values.clients "own_domains" .Values.ownDomains | toPrettyJson -}}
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

{{- /* Refuses what is open, unless it is wanted. */}}
{{- define "vps-auth.closed" -}}
{{- if not .Values.allowInsecure -}}
{{- $wanted := "set allowInsecure for a test on a cluster of your own" -}}
{{- if not .Values.mtls.enabled -}}
{{- fail (printf "mtls.enabled is false: the service would answer in clear; %s" $wanted) -}}
{{- end -}}
{{- if not .Values.ciliumNetworkPolicy.enabled -}}
{{- fail (printf "ciliumNetworkPolicy.enabled is false: every pod could call it; %s" $wanted) -}}
{{- end -}}
{{- if not .Values.database.mtls.enabled -}}
{{- fail (printf "database.mtls.enabled is false: PostgreSQL would be called in clear; %s" $wanted) -}}
{{- end -}}
{{- if ne .Values.service.type "ClusterIP" -}}
{{- fail (printf "service.type opens a port of the nodes; %s" $wanted) -}}
{{- end -}}
{{- $lists := dict "ciliumNetworkPolicy.ingress" .Values.ciliumNetworkPolicy.ingress "internal.ingress" .Values.internal.ingress "console.ingress" .Values.console.ingress -}}
{{- range $name, $rules := $lists -}}
{{- range $rule := $rules -}}
{{- $named := 0 -}}
{{- range $key, $callers := $rule -}}
{{- if not (has $key (list "fromEndpoints" "fromEntities")) -}}
{{- fail (printf "%s: %s is not accepted, only fromEndpoints and fromEntities; %s" $name $key $wanted) -}}
{{- end -}}
{{- range $caller := $callers -}}
{{- $named = add1 $named -}}
{{- if or (eq $key "fromEntities") (kindIs "string" $caller) -}}
{{- if ne (toString $caller) "ingress" -}}
{{- fail (printf "%s: the entity %v is not somebody; %s" $name $caller $wanted) -}}
{{- end -}}
{{- else if not $caller.matchLabels -}}
{{- fail (printf "%s: a selector without matchLabels is every pod; %s" $name $wanted) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- if not $named -}}
{{- fail (printf "%s: a rule names nobody, which is everybody; %s" $name $wanted) -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
{{- end -}}
