{{- define "vps-bdd.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "vps-bdd.fullname" -}}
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

{{- define "vps-bdd.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "vps-bdd.selectorLabels" . }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "vps-bdd.selectorLabels" -}}
app.kubernetes.io/name: {{ include "vps-bdd.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- /* A container of the image: its name, and its arguments when they are not the ones of the image. */}}
{{- define "vps-bdd.alembic" -}}
{{- with .root -}}
- name: {{ $.name }}
  image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"
  imagePullPolicy: {{ .Values.image.pullPolicy }}
  {{- with $.args }}
  args: {{ toJson . }}
  {{- end }}
  securityContext:
    {{- toYaml .Values.securityContext | nindent 4 }}
  env:
    - name: DATABASE_URL
      value: {{ printf "postgresql://%s@%s:%v/%s" .Values.database.user .Values.database.host .Values.database.port .Values.database.name | quote }}
    {{- if .Values.mtls.enabled }}
    - name: DATABASE_TLS_CA_FILE
      value: /tls/ca.crt
    - name: DATABASE_TLS_CERT_FILE
      value: /tls/tls.crt
    - name: DATABASE_TLS_KEY_FILE
      value: /tls/tls.key
    {{- end }}
  resources:
    {{- toYaml .Values.resources | nindent 4 }}
  {{- if .Values.mtls.enabled }}
  volumeMounts:
    - name: tls
      mountPath: /tls
      readOnly: true
  {{- end }}
{{- end }}
{{- end -}}
