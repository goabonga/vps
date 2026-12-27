# A certificate is not renewed

**First: the name in the alert decides. `public` is the certificate of the site, `vpn-public` the one of the accounts, and there
should be weeks left. Any other one has less than 6 hours left.**

| | |
| --- | --- |
| Identifier | `RB-alert-certificate-not-renewed` |
| Use it when | the alert `CertificateNotRenewed` is on, or a `Certificate` is not ready |
| Who, access | the owner, with SSH on the server. The computer that keeps the root, if the authority is the cause |
| Pipeline | by hand: the cause decides which certificate to ask for, and one too many can reach the limits of Let's Encrypt |
| Impact | none before the end of the certificate. Then the service refuses, or is refused |
| Duration | 10 minutes for one service, estimated |
| Last verified | deduced from the code. The command of step 3 is the one of `tests/loki` |

An internal certificate lasts 24 hours and is renewed 8 hours before its end. The alert comes 2 hours and
10 minutes later, so **about 5 hours and 50 minutes are left**.

## Check first

[Connect](index.md#connect), then:

```sh
kubectl get certificates --all-namespaces
```

- Only `gateway/public` or `gateway/vpn-public` is not `True`: go to [Public certificate](public-certificate.md). For
  the second one, write `vpn-public` instead of `public` in its commands, and look at the name of the accounts.
- Several internal ones are not: the authority is the cause, go to [Internal certificates](internal-authority.md).
- Only one is not: stay here.

## Steps

1. Read why. The end of the output says it:

    ```sh
    kubectl -n <namespace> describe certificate <name>
    kubectl -n <namespace> get certificaterequests
    kubectl -n <namespace> describe certificaterequest <the last one>
    ```

2. `Denied`: no `CertificateRequestPolicy` allows this name. It comes from a change of the files: correct it in
   `kubernetes/components/`, or [go back](go-back.md).
3. Another reason, such as a call that failed: ask for the renewal again.

    ```sh
    kubectl -n <namespace> patch certificate <name> --subresource=status --type=merge \
      -p '{"status":{"conditions":[{"type":"Issuing","status":"True","reason":"Manual","message":"asked by hand"}]}}'
    ```

## It worked when

The column `READY` is `True`, and the new end is about 24 hours away:

```sh
kubectl -n <namespace> get certificate <name> -o jsonpath='{.status.notAfter}{"\n"}'
```

## Go back

Nothing to undo: the previous certificate stays in place until a new one is signed.

## If it fails

Read `kubectl -n cert-manager logs deployment/cert-manager --tail=50`, then follow
[Internal certificates](internal-authority.md).
