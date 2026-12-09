# Security model and review — 0.31.0

Passwords use Django's salted PBKDF2 hash, not plaintext or reversible encryption.
New passwords require at least 12 characters, reject common/numeric passwords and
account-name similarity, and have a 1000-character processing limit. Existing hashes
remain usable. Account password changes keep the initiating session valid, invalidate
other sessions through Django's authentication hash, and revoke owned agent tokens.
Operator root recovery also revokes those tokens. Agent bearer credentials are
random, stored by hash and bounded by their existing scope, grants and expiry.

Login responses do not reveal whether an account exists. Database-backed limits
allow at most eight failed attempts for an address/account pair and 100 total
attempts from one address in a 15-minute window. Successful logins do not reset the
address-wide limit. Throttled responses include `Retry-After`. Proxy-derived client
addresses are accepted only through the explicitly trusted local proxy.

Production configuration accepts explicit `1/0` or `true/false` flags and rejects
unknown values. It rejects weak/default application secrets, wildcard/invalid hosts,
relative/default runtime paths, demo runtimes, local Git remotes and SQLite.
The private installation JSON file overrides ambient configuration, so an unrelated
shell variable cannot select another database or disable production mode.

HTTPS uses modern Transport Layer Security (TLS), the replacement for the old SSL
protocols. Caddy terminates HTTPS and manages certificates. Django redirects HTTP,
uses secure session/CSRF cookies, sends a one-hour HTTP Strict Transport Security
(HSTS) policy, and blocks framing. HSTS is not extended to unrelated subdomains and
does not request permanent browser preload. Session cookies are inaccessible to
JavaScript; unsafe human requests require cross-site request forgery (CSRF) protection.
Only Django's two warnings for the intentionally disabled subdomain/preload policies
are silenced; other deployment warnings prevent managed startup.
Remote PostgreSQL configurations require certificate-verified TLS; the supplied
legacy single-host installer uses local Unix-socket peer authentication. New private
installations use a dedicated PostgreSQL cluster with SCRAM password authentication
over a private Unix socket and no TCP listener. The application role cannot create
databases/roles or bypass row security; the separate administrator credential stays
in the operator-only control directory, hidden from the application service.

The Model Context Protocol (MCP) endpoint additionally checks host, exact origin when
supplied, HTTPS in production and bearer authentication for every request. Its tool
calls use the same application permission checks as the website. It never forwards
browser cookies into internal tool calls. Its HTTPS responses also carry HSTS.

The LaTeX compiler runs offline in bubblewrap, with isolated filesystem/network,
resource limits, untrusted mode and no shell escape. Only controlled setup examples
download packages. No fallback runs user LaTeX outside the sandbox. The website
does not execute uploaded experiment scripts; terminal agents run their work where
the operator authorizes it. Legacy production services use separate unprivileged
accounts. New private installations use the installing OS account with separate
systemd mount namespaces: code/tools are read-only, only the component's data,
temporary files and logs are writable, and administrative control/backups are hidden.
The OS installation owner is trusted and can change code/config deliberately;
the namespace restrictions apply to service processes, not that human account.
These mount restrictions are defense in depth, not a strong isolation boundary
between mutually hostile processes sharing one UID. Use a dedicated OS installation
account for a public server and do not run unrelated untrusted programs as that user.
Sudo only registers static units and controls services, never runs package scripts
or migrations from the user-writable installation as root. HTTPS setup grants only
traverse-only0711 on the selected root/tools/config/logs/tmp/compiler directories;
private files remain0600 and data/control/database/backup directories remain0700.
No recursive permission changes or changes outside the installation root occur.
Systemd initially executes the OS `/usr/bin/env`, which opens private Python/code
after switching to the service account, supporting root-squashed NFS paths.

Private runtime archives and Linux/CPython3.13 wheels require pinned SHA-256 hashes.
The installer records mount identity, host and owner and refuses missing/changed
mounts. Recovery cleanup is limited to exact incomplete artifacts recorded by the
installer; existing database and completed releases are never cleared automatically.
Full stopped backups are checksummed before restore. Existing system packages from
an earlier installation are not uninstalled automatically.

Git host identity checking remains mandatory. Private repository keys are stored
under the service's private runtime with restrictive permissions. Release/backup
checksums provide integrity detection, not publisher authentication or encryption.
Use trusted packages and protect backups, including their account and SSH-key data.

Reviewed fixes: production flag parsing previously allowed `true` to fall back to
debug mode; weak application secrets and wildcard hosts were accepted. Those cases
now fail safely. Password length/type handling, address-wide login limits, explicit
proxy trust, production root bootstrap and release compatibility checks were added.

This is a targeted security review and tested deployment workflow, not a claim of
an independent penetration test. The operator remains responsible for supported OS
packages, DNS/firewall, secret storage, off-host backups, trusted agents and recovery
drills. Multi-host active/active deployments, automatic PostgreSQL major upgrades,
unattended destructive restores, multi-factor authentication and public password
recovery email flows are not provided by this release.

References: [Django passwords](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/),
[Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/),
[Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https),
[Uvicorn proxy settings](https://uvicorn.dev/settings/),
[PostgreSQL backups](https://www.postgresql.org/docs/current/backup-dump.html),
[bubblewrap](https://github.com/containers/bubblewrap).
