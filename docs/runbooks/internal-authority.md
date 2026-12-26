# Internal certificates

**First: is step-ca running, and until when is its intermediate valid?** [Connect](index.md#connect), then:

```sh
kubectl -n step-ca get pods
kubectl -n step-ca get secret step-ca-intermediate -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -enddate
```

| | |
| --- | --- |
| Identifier | `RB-internal-authority` |
| Use it when | several internal certificates are not renewed, services refuse each other with `x509`, or the two years of the intermediate end |
| Who, access | the owner, with SSH on the server. To sign an intermediate: the computer that keeps the root, and the password of the root |
| Pipeline | by hand: the root never leaves the computer of the owner |
| Impact | none while the certificates last: 8 to 24 hours after step-ca stops. Then the services stop talking to each other |
| Duration | 10 minutes, estimated, when the root and its password are at hand |
| Last verified | a new intermediate, without a restart of the services: `tests/step-ca`. Never done in production |

Nothing warns before the end of the intermediate: the date is in the [regular checks](regular-checks.md).

## Check first

```sh
kubectl get certificates --all-namespaces
kubectl get stepclusterissuer internal -o yaml | tail -15
kubectl -n cert-manager get pods
kubectl -n step-ca logs step-ca-0 --tail=30
```

## Steps

1. **step-ca does not start.** `kubectl -n step-ca describe pod step-ca-0` names a missing Secret: make it again
   from your computer. The script needs [step](../start/tools.md) and changes nothing that exists.

    ```sh
    export KUBECTL="ssh -i ~/.ssh/ovh_vps ubuntu@<server> sudo k3s kubectl"
    scripts/step-ca.py init production
    ```

    It prints `step_ca_key_id`. When it is not the one of `kubernetes/environments/production/step-issuer.yaml`,
    put it there and [deploy](../operations/deploy.md): the issuer does not work before.

2. **The intermediate has ended, or ends within a month.** Sign another one with the same root:

    ```sh
    scripts/step-ca.py renew production
    ```

3. **step-ca runs, but nothing is signed.** Restart what asks it, then look at the issuer again:

    ```sh
    kubectl -n cert-manager get deployments
    kubectl -n cert-manager rollout restart deployment/step-issuer deployment/cert-manager
    ```

4. **The certificates have already ended**, for instance after the server was off for a day. cert-manager asks for
   them again by itself once step-ca and step-issuer run. Look at `kubectl get certificates --all-namespaces`
   for some minutes before you touch anything. For one that stays behind:
   [ask for it](alert-certificate-not-renewed.md#steps).

## It worked when

Every line of `kubectl get certificates --all-namespaces` is `True`, and the first commands of this page show a new
date, two years away after a `renew`.

## Go back

`renew` keeps no copy of the previous intermediate. There is no need for one: what it signed stays valid, since the
root is the same.

## If it fails

- `does not hold the root of this authority`: this computer has another root, or none. Bring the copy back.
- **The root, or its password, is lost.** The services work until the intermediate ends. Plan a new authority
  before: move the directory `~/.local/share/goabonga-vps/step-ca/production` away, delete the Secrets
  `step-ca-intermediate` and `step-ca-provisioner` of `step-ca`, run `init`, put both printed values in
  `kubernetes/environments/production/`, and deploy. Between the deletion and the end of the deployment nothing
  is signed, and the services trust the new root only once it is deployed: expect an interruption. Never tried.
