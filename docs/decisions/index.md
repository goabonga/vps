# Decisions

Why the project is made like this. Each page gives the situation, the choice and what it costs, as the
commits and the pull requests tell it. When they give no reason, the page says so.

| Decision | In short |
| --- | --- |
| [Version what is deployed apart from the libraries](deployed-state.md) | the version of production only changes after an apply |
| [Plan, pull request, approval, apply](reviewed-plans.md) | what is applied is what was read |
| [Only signed commits, signed again on main](signed-commits.md) | a change is traceable to a key, up to the cluster |
| [Pin what runs next to the secrets](pinned-supply-chain.md) | no program updates by itself |
| [One credential per pipeline](scoped-credentials.md) | a plan can only read, an apply only writes its own |
| [A change that can lock out undoes itself](careful-changes.md) | SSH and the firewall put themselves back |
| [OpenVPN, with devices outside of the inventory](openvpn.md) | the devices are managed on the server |
| [k3s, one node, without its network parts](k3s.md) | the smallest Kubernetes, with Cilium for the rest |
| [Cilium for the network and the entrance](cilium.md) | one program for the network, the policies and the gateway |
| [Flux, signed, without credentials](flux.md) | the cluster applies Git, and cannot write to it |
| [Production follows a branch that a pipeline moves](production-branch.md) | a merge into `main` does not deploy |
| [step-ca for the services, beside OpenBao](internal-authority.md) | certificates of a day instead of passwords |
| [ghostunnel in front of what cannot check a certificate](sidecars.md) | TLS for programs that cannot check a name |
| [One collector, which pushes](one-collector.md) | Alloy pushes, nobody scrapes |
| [Test on real machines, and only what changed](tests-on-real-hosts.md) | a real kernel for each role, a real cluster for each component |
| [Let's Encrypt through the port 80](public-certificates.md) | no access to the DNS provider |
| [An OpenID provider of our own](own-openid-provider.md) | code small enough to be read whole, with the cryptography of others |
| [The password in the console, for our own page only](password-on-our-page.md) | a draft of OAuth, off by default, beside the redirection |
