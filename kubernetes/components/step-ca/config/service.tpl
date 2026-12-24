{{- /*
The certificate of a service: it answers with it, and calls the others with it. Some of them
know their callers by the common name: it must be one of the DNS names.
*/ -}}
{{- $names := list }}
{{- range .SANs }}
  {{- if not (and (eq .Type "dns") (or (hasSuffix ".svc" .Value) (hasSuffix ".svc.cluster.local" .Value))) }}
    {{- fail "only the name of a service of the cluster is allowed" }}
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
  "extKeyUsage": ["serverAuth", "clientAuth"]
}
