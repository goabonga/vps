# Public certificate

**First, from your computer: until when is it valid, and do the names lead to the server?**

```sh
echo | openssl s_client -connect goabonga.com:443 -servername goabonga.com 2>/dev/null | openssl x509 -noout -enddate -ext subjectAltName
for name in goabonga.com www.goabonga.com api.goabonga.com; do echo "$name: $(dig +short "$name" A "$name" AAAA | tr '\n' ' ')"; done
```

| | |
| --- | --- |
| Identifier | `RB-public-certificate` |
| Use it when | a browser refuses the site, or `CertificateNotRenewed` names `public` |
| Who, access | the owner, with SSH on the server, and the DNS provider when a record is wrong |
| Pipeline | by hand: the DNS is not in the repository |
| Impact | none before its end. Then every browser refuses the site and the api |
| Duration | 5 to 10 minutes once the cause is repaired, estimated |
| Last verified | that a certificate is asked for and served: `tests/gateway`, with a test server of Let's Encrypt |

cert-manager asks for a new one when a third of its life is left (its default). Let's Encrypt warns nobody: the
accounts have no address.

## Check first

[Connect](index.md#connect), then:

```sh
kubectl -n gateway get certificate public
kubectl -n gateway get certificaterequests,orders,challenges
kubectl -n gateway describe challenges | tail -20
```

## Steps

1. Repair what the challenge says:

    | It says | Repair |
    | --- | --- |
    | a wrong address, or no such host | one of the three names does not lead to the server, over IPv4 or IPv6. **One wrong name blocks all three.** Correct it at the DNS provider |
    | a timeout, or another code than 200 | the port 80 must answer: `curl -sSI http://goabonga.com` must print 301 |
    | nothing, and there is no challenge | the reason is in `kubectl -n gateway describe certificaterequests` |
    | `rateLimited` | wait until the date that the message gives. Asking again makes it longer |

2. After a failure cert-manager waits longer and longer, from an hour. Once the cause is repaired, ask at once:

    ```sh
    kubectl -n gateway patch certificate public --subresource=status --type=merge \
      -p '{"status":{"conditions":[{"type":"Issuing","status":"True","reason":"Manual","message":"asked by hand"}]}}'
    ```

    Do not repeat it: [Let's Encrypt limits](https://letsencrypt.org/docs/rate-limits/) the failures of each hour
    and the same certificates of each week.

## It worked when

The first command of this page shows a new end.

## Go back

Nothing to undo: the previous certificate is served until the new one is there. Do not delete the Secret
`public-tls`: the site would have no certificate at all meanwhile.

## If it fails

`kubectl -n cert-manager logs deployment/cert-manager --tail=50`. If the change of a file is the cause,
[go back](go-back.md).
