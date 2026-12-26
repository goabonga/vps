# flux

Installs [Flux](https://fluxcd.io) in the cluster, then tells it which directory of which Git
repository to apply.

- **Flux is installed when one of its three controllers is missing**: source, kustomize, helm.
  Afterwards it upgrades itself, and the role leaves its version alone.
- **It needs no credentials.** It only reads the repository, which is public.
- **It only accepts signed commits.** Flux refuses a commit that no given PGP key signed, and the
  cluster keeps what it has. The key is `inventories/signing-key.asc`.

| Environment | What Flux follows |
| --- | --- |
| development | the branch `main`, directory `kubernetes/environments/development` |
| production | the branch `kubernetes/production`, directory `kubernetes/environments/production` |

As with the [cilium](cilium.md) role, the inventories read the version to install in the files of
`kubernetes/`.

`flux_repair` installs Flux again over one that does not work anymore. It is for one run, on the
command line.

## Variables

<!-- BEGIN role flux -->

### `flux_enabled`

bool, `false` by default.

- Whether the role runs Flux.
- Setting it back to false leaves Flux in place.

### `flux_url`

str, `""` by default.

- The address of the files of Flux, such as `oci://ghcr.io/fluxcd/flux-manifests`. The registry must give a token to anybody, as `ghcr.io` does. Required.

### `flux_digest`

str, `""` by default.

- The files to install, as their digest, such as `sha256:...`. Required.

### `flux_patches`

list of dict, `[]` by default.

- The Kustomize patches to apply to these files.

### `flux_repair`

bool, `false` by default.

- Installs these files again, over a Flux that does not work anymore. Meant for one run, on the command line.

### `flux_repository`

str, `""` by default.

- The HTTP address of the repository.
- Empty, Flux applies nothing. Emptying it leaves the repository of a previous run in place.

### `flux_branch`

str, `"main"` by default.

- The branch that Flux follows.

### `flux_tag`

str, `""` by default.

- The tag that Flux follows instead of the branch, to apply one version only.

### `flux_path`

str, `""` by default.

- The directory to apply, from the root of the repository. Required with a repository.

### `flux_public_keys`

list of str, `[]` by default.

- The public PGP keys that sign the commits, each as an ASCII-armored block. Required with a repository.

<!-- END -->
