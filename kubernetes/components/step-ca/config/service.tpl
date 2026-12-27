{{- /*
The certificate of a service: it answers with it, and calls the others with it. Some of them
know their callers by the common name: it must be one of the DNS names.

The exact names of step_ca_pages are for a browser: they are signed to serve only, since no service
may know a caller by them. A certificate has one kind of names or the other.
*/ -}}
{{- $pages := fromJson `[${step_ca_pages}]` }}
{{- $names := list }}
{{- $served := 0 }}
{{- range .SANs }}
  {{- if and (eq .Type "dns") (has .Value $pages) }}
    {{- $served = add1 $served }}
  {{- else if not (and (eq .Type "dns") (or (hasSuffix ".svc" .Value) (hasSuffix ".svc.cluster.local" .Value))) }}
    {{- fail "only the name of a service of the cluster is allowed" }}
  {{- end }}
  {{- $names = append $names .Value }}
{{- end }}
{{- if not (has .Subject.CommonName $names) }}
  {{- fail "the common name must be one of the DNS names" }}
{{- end }}
{{- if and $served (ne (int $served) (len $names)) }}
  {{- fail "only the name of a service of the cluster is allowed beside another one" }}
{{- end -}}
{
  "subject": {"commonName": {{ toJson .Subject.CommonName }}},
  "sans": {{ toJson .SANs }},
  "keyUsage": ["digitalSignature"],
  "extKeyUsage": {{ if $served }}["serverAuth"]{{ else }}["serverAuth", "clientAuth"]{{ end }}
}
