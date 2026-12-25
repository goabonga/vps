{{/*
The settings of the inference, and its secrets by reference.
*/}}
{{- define "vps-api.inferenceEnv" -}}
{{- $it := .Values.inference -}}
{{- if or $it.mail.enabled $it.stripe.enabled }}
{{- if not (has $it.pageUrl .Values.corsOrigins) }}
{{- fail "inference.pageUrl must be one of the corsOrigins" }}
{{- end }}
{{- end }}
{{- with $it.pageUrl }}
- name: PAGE_URL
  value: {{ . | quote }}
{{- end }}
{{- with $it.plans }}
- name: PLANS
  value: {{ toJson . | quote }}
{{- end }}
- name: PRICE_CURRENCY
  value: {{ $it.currency | quote }}
- name: PRICE_NOTE
  value: {{ $it.priceNote | quote }}
- name: TERMS_VERSION
  value: {{ $it.termsVersion | quote }}
- name: PAYMENT_GRACE_DAYS
  value: {{ int $it.paymentGraceDays | quote }}
{{- with $it.mail }}
{{- if .enabled }}
- name: SMTP_HOST
  value: {{ required "inference.mail.host must name the SMTP server" .host | quote }}
- name: SMTP_PORT
  value: {{ int .port | quote }}
- name: SMTP_SECURITY
  value: {{ .security | quote }}
- name: MAIL_FROM
  value: {{ required "inference.mail.from must be the sender of the emails" .from | quote }}
- name: MAIL_OWNER
  value: {{ required "inference.mail.owner must be told about the refunds" .owner | quote }}
- name: SMTP_USER
  valueFrom:
    secretKeyRef:
      name: {{ required "inference.mail.existingSecret must name a secret" .existingSecret }}
      key: username
- name: SMTP_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ .existingSecret }}
      key: password
{{- end }}
{{- end }}
{{- with $it.stripe }}
{{- if .enabled }}
{{- if not $it.mail.enabled }}
{{- fail "inference.stripe needs inference.mail: a customer must receive the contract" }}
{{- end }}
{{- if not $it.plans }}
{{- fail "inference.stripe needs inference.plans" }}
{{- end }}
- name: STRIPE_SECRET_KEY
  valueFrom:
    secretKeyRef:
      name: {{ required "inference.stripe.existingSecret must name a secret" .existingSecret }}
      key: secret-key
- name: STRIPE_WEBHOOK_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ .existingSecret }}
      key: webhook-secret
- name: STRIPE_TAX
  value: {{ .tax | quote }}
- name: STRIPE_LIVE
  value: {{ .live | quote }}
{{- end }}
{{- end }}
{{- with $it.compute }}
{{- if .enabled }}
- name: INFERENCE_SPACES
  value: {{ required "inference.compute.spaces lists the machines" .spaces | toJson | quote }}
- name: INFERENCE_BUDGET_DAY
  value: {{ int .budget.day | quote }}
- name: INFERENCE_BUDGET_MONTH
  value: {{ int .budget.month | quote }}
- name: INFERENCE_BUDGET_CUSTOMER_DAY
  value: {{ int .budget.customerDay | quote }}
- name: INFERENCE_BUDGET_CUSTOMER_MONTH
  value: {{ int .budget.customerMonth | quote }}
- name: INFERENCE_OWNERS
  value: {{ join "," .owners | quote }}
- name: INFERENCE_HF_AGREEMENT
  value: {{ .agreement | quote }}
- name: INFERENCE_ACCEPTED_RISKS
  value: {{ join "," .acceptedRisks | quote }}
- name: INFERENCE_ACCEPTED_LICENSES
  value: {{ join "," .acceptedLicenses | quote }}
{{- if .models }}
- name: INFERENCE_CATALOGUE
  value: /models
{{- end }}
- name: HF_ADMIN_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ required "inference.compute.existingSecret must name a secret" .existingSecret }}
      key: admin-token
- name: HF_CALL_TOKEN
  valueFrom:
    secretKeyRef:
      name: {{ .existingSecret }}
      key: call-token
{{- end }}
{{- end }}
{{- end }}
