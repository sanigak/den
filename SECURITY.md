# Security

Den is a private, single-household application. It has no built-in login.
People admitted through its network boundary can read, edit, export and
delete shared household lists. Fitness and Home Control require verified
Tailscale identity. [Den Admin](docs/home_control.md#access) also checks
a protected administrator device list. Keep pairing files and credentials
outside the repository. Only connect lighting scenes that you trust every
verified household member to operate.

Use the documented loopback/Tailscale setup for a household deployment. Do not
publish the origin port, enable Funnel for household data, or use the development
server as a public production service. Public demonstrations need their own
disposable data and a separately reviewed access and abuse-control design.
The optional LAN listener is a deliberate HTTP exception for a trusted home
subnet, with its own scoped firewall and peer/host checks. It grants editing
access to admitted LAN devices and never supplies a named comment identity.

## Report a vulnerability

Use GitHub's private vulnerability reporting feature when enabled for this
repository. If it is unavailable, open an issue asking for a private reporting
channel without posting exploit details, credentials, or household information.
There is no guaranteed response time or commercial support commitment.

## Credentials and updates

Keep keys in private files outside Git. `.gitignore` and the repository checker
help prevent accidents, but cannot revoke an exposed credential. Rotate or revoke
any exposed key at its provider and review affected repository history.

Install dependencies using the hash-locked requirements. Test updates before
deploying and follow Django's supported-release policy. The security model,
limits, and deployment assumptions are documented in [docs/security.md](docs/security.md).
