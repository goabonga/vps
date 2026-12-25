{{/*
The settings of the shop, and its secrets by reference.
*/}}
{{- define "vps-api.chevetreEnv" -}}
{{- $chevetre := .Values.chevetre -}}
{{- if or $chevetre.mail.enabled $chevetre.stripe.enabled }}
{{- if not (has $chevetre.pageUrl .Values.corsOrigins) }}
{{- fail "chevetre.pageUrl must be one of the corsOrigins" }}
{{- end }}
{{- end }}
{{- with $chevetre.pageUrl }}
- name: PAGE_URL
  value: {{ . | quote }}
{{- end }}
- name: CATALOGUE_DIRECTORY
  value: {{ ternary "/catalogue" "/tmp/catalogue" (ne $chevetre.catalogue.existingClaim "") }}
{{- if $chevetre.catalogue.signers }}
{{- if not $chevetre.catalogue.existingClaim }}
{{- fail "chevetre.catalogue.signers needs existingClaim: the packages must outlive the pod" }}
{{- end }}
- name: CATALOGUE_SIGNERS
  value: {{ join "\n" $chevetre.catalogue.signers | quote }}
{{- end }}
- name: PRICE_MONTH
  value: {{ int $chevetre.prices.month | quote }}
- name: PRICE_YEAR
  value: {{ int $chevetre.prices.year | quote }}
- name: PRICE_CURRENCY
  value: {{ $chevetre.prices.currency | quote }}
- name: PRICE_NOTE
  value: {{ $chevetre.prices.note | quote }}
- name: TERMS_VERSION
  value: {{ $chevetre.termsVersion | quote }}
- name: PAYMENT_GRACE_DAYS
  value: {{ int $chevetre.paymentGraceDays | quote }}
{{- with $chevetre.mail }}
{{- if .enabled }}
- name: SMTP_HOST
  value: {{ required "chevetre.mail.host must name the SMTP server" .host | quote }}
- name: SMTP_PORT
  value: {{ int .port | quote }}
- name: SMTP_SECURITY
  value: {{ .security | quote }}
- name: MAIL_FROM
  value: {{ required "chevetre.mail.from must be the sender of the emails" .from | quote }}
- name: MAIL_PRODUCT
  value: {{ .product | quote }}
- name: MAIL_OWNER
  value: {{ required "chevetre.mail.owner must be told about the refunds" .owner | quote }}
- name: SMTP_USER
  valueFrom:
    secretKeyRef:
      name: {{ required "chevetre.mail.existingSecret must name a secret" .existingSecret }}
      key: username
- name: SMTP_PASSWORD
  valueFrom:
    secretKeyRef:
      name: {{ .existingSecret }}
      key: password
{{- end }}
{{- end }}
{{- with $chevetre.stripe }}
{{- if .enabled }}
{{- if not $chevetre.mail.enabled }}
{{- fail "chevetre.stripe needs chevetre.mail: a customer must receive the contract" }}
{{- end }}
- name: STRIPE_SECRET_KEY
  valueFrom:
    secretKeyRef:
      name: {{ required "chevetre.stripe.existingSecret must name a secret" .existingSecret }}
      key: secret-key
- name: STRIPE_WEBHOOK_SECRET
  valueFrom:
    secretKeyRef:
      name: {{ .existingSecret }}
      key: webhook-secret
- name: STRIPE_PRICE_MONTH
  value: {{ required "chevetre.stripe.priceMonth is the id of a price" .priceMonth | quote }}
- name: STRIPE_PRICE_YEAR
  value: {{ required "chevetre.stripe.priceYear is the id of a price" .priceYear | quote }}
- name: STRIPE_TAX
  value: {{ .tax | quote }}
- name: STRIPE_LIVE
  value: {{ .live | quote }}
{{- end }}
{{- end }}
{{- end }}
