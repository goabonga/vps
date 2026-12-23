{{- /*
The certificate of a server on a device of the VPN: it cannot call a service with it. A
client of ACME may leave the common name empty.
*/ -}}
{{- $names := list "" }}
{{- range .SANs }}
  {{- if not (and (eq .Type "dns") (hasSuffix ".${step_ca_devices}" .Value)) }}
    {{- fail "only the name of a device is allowed" }}
  {{- end }}
  {{- $names = append $names .Value }}
{{- end }}
{{- if not (has .Subject.CommonName $names) }}
  {{- fail "the common name must be one of the DNS names" }}
{{- end -}}
{
  "subject": {"commonName": {{ toJson .Subject.CommonName }}},
  "sans": {{ toJson .SANs }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": ["serverAuth"]
}
