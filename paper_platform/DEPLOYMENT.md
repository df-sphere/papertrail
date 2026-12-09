# Install and update Papertrail

## Two-command installation from a clone (0.30.0)

Run as your regular operating-system user:

```bash
./install.sh
./run.sh
```

The installer offers local/SSH (loopback HTTP, SQLite, tmux) or managed public
HTTPS (PostgreSQL, systemd, managed Caddy or an existing proxy). It asks for a
local application port, installs locked dependencies, builds the
frontend, configures the compiler/cache, migrates the database and privately asks
for a website `root` password. It does not run the developer demo-seeding commands.
Use `--mode local` or `--mode https --domain papers.example.org` to choose explicitly.
Public HTTPS prerequisites are the same as those below: supported Linux, administrator
access, a working public DNS name, available ports and permitted user namespaces.
System prerequisites are installed via apt on Ubuntu/Debian and dnf on RHEL 9;
other Linux systems must provide the listed prerequisites. A compatible private Node is downloaded if
needed. Existing websites, DNS and firewall rules are not changed.

`./run.sh` starts the saved installation. It also accepts `--start`, `--stop`,
`--restart`, `--status`, `--set-port PORT` and the older single-dash action aliases. Both scripts
work from another current directory when invoked by their path. `--help` needs
no Python/Node dependencies and documents every flag, default and storage path.

An interactive start offers optional email setup when unconfigured. Enter skips;
`--configure-email` configures explicitly and `--skip-email` suppresses the dialog.
The sender and website URL can be supplied with `--email-from` and `--email-url`.
API keys are hidden prompts or private pipes (`--email-key-stdin`); never arguments.
Successful changes restart this installation to activate its private sender file.
No test message is sent. Receiving-address verification and per-user notification
preferences remain in Account & agents. Noninteractive starts do not prompt.

Local installation data remains under `paper_platform/.runtime/preview`. A private
`launcher/local.json` contains a random application secret and disables demo login;
`launcher/installation.json` records version, source identity, migrations and port.
Before replacing local source, stop it. After obtaining a compatible release, rerun
the two commands. Installation refuses active runtimes, downgrades, incompatible
jumps, changed existing migrations and changed source at the same version.
Full local runtime/config backups are retained under `.runtime/backups`; managed
local upgrades include the previous application release package and source archive. The first adoption
of an older development preview has only a data/config backup. A failed install
retains `launcher/installing.json`; resume the exact source instead of deleting it.

Local recovery is an operator procedure while stopped: preserve the failed state,
restore the matching trusted runtime/config and previous checkout/release plus
dependencies (./install.sh --repair), and verify migrations before starting. Do not restore data alone
under newer code. Managed HTTPS uses the tested package backup/restore commands
below. Switching modes does not convert or transfer a database. Use a separate
clone for a separate installation and plan any SQLite-to-PostgreSQL transfer.

The package-based instructions below remain available for build machines and
administrators who want separate release building and server provisioning.

## Ports and existing web servers

The DNS A record points a hostname at an IPv4 address; it does not select a port.
Normal `https://papertrail.stochastic-rnd.com` uses public port 443. The HTTPS
server forwards that hostname to Papertrail's separate loopback HTTP listener.
`--port` sets that **application listener**, not the public HTTPS port:

```bash
./install.sh --mode https --domain papertrail.stochastic-rnd.com --port 8770
./run.sh
```

Interactive first installation asks for this port; defaults are 8765 for HTTPS,
8766 for local/SSH. Ports 1024–65535 are accepted, provided the listener is free.
If 8080 is occupied, choosing 8770 avoids that conflict. Reinstallation/upgrades
keep the selected port and proxy mode. Older installation records default to
managed Caddy on application port 8765.

If public port 443 already serves another website, choose **existing web proxy**
at setup or pass `--proxy external`. Papertrail installs only its application
service and leaves that proxy untouched. It generates two alternatives:

- `/etc/papertrail/proxy-snippet.caddy`: a site block to add/import in the existing
  Caddy configuration. Retain the existing global configuration and other sites.
- `/etc/papertrail/proxy-snippet.nginx`: a location block to add to an existing
  TLS server block with `server_name papertrail.stochastic-rnd.com`, `listen 443 ssl`
  and a valid certificate for that hostname. It does not provision certificates.

Use the snippet matching your server; validate its complete configuration and
reload that server. No Papertrail files should be served directly from disk:
authenticated requests, PDFs, attachments and `/mcp` all go to the application.
The snippets replace forwarded identity/scheme headers and allow streaming.
This external-proxy mode expects the proxy on the same machine; remote load
balancers need a separately configured trusted-proxy network.

With `--proxy managed`, Caddy owns free ports 80/443 and obtains/renews the TLS
certificate. The installer refuses occupied public ports instead of stopping
their owner. See [Caddy HTTPS requirements](https://caddyserver.com/docs/automatic-https).
Changing managed/external ownership after install requires a separately planned
proxy migration; upgrades do not silently switch it.

Change the application port at any time after installation:

```bash
./run.sh --set-port 8771
# Equivalent for a native HTTPS installation without its source checkout:
sudo papertrail set-port --port 8771
```

A running application restarts; a stopped one stays stopped. Data, accounts,
passwords, repository state and public hostname remain unchanged. The managed
Caddy configuration follows the new port automatically. For an external proxy,
apply the regenerated snippet and reload it; until then its route points at the
old port. Local/SSH users update their tunnel/direct URL; manually configured
local email URLs are retained and can be changed with `--configure-email`.

Occupied targets are rejected before stopping the site. Failed activation tries
to restore the original listener and running state. Interrupted changes retain a
private journal; retry the **same target port** to recover. Start/upgrade cannot
bypass an unfinished change. Use `--status` and service logs if recovery fails.

Public ports other than 443 are not configured by this installer. Using, for
example, HTTPS 8443 requires configuring that listener, certificate and public
URL separately, and users must include `:8443`. An HTTP redirect still needs a
reachable web server on the original port. Routing the hostname through the
existing 443 listener is the supported shared-server setup here.

## RHEL 9 preparation

RHEL 9.6 is supported by the source installer. Run as a regular OS user with sudo
and access to enabled RHEL BaseOS/AppStream repositories. It installs Python 3.11
and uses a compatible interpreter under `/usr/bin`, rather than the default
Python 3.9 or an operator's writable Conda environment for privileged management.
Very early/pinned RHEL 9 repositories must supply Python 3.11 and PostgreSQL 16;
missing repository packages are reported rather than bypassed.

A fresh database uses `dnf module install postgresql:16/server`, followed by
`postgresql-setup --initdb` and the `postgresql` systemd service. Existing supported
PostgreSQL 15–19 packages/data are retained. Unsupported streams, mismatched major
versions or nonempty uninitialized data directories require separate administrator
recovery; the installer never switches an existing stream or initializes over data.
See [Red Hat's PostgreSQL instructions](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/9/html/configuring_and_using_database_servers/using-postgresql_configuring-and-using-database-servers).

Managed Caddy uses its [official COPR package instructions](https://caddyserver.com/docs/install#fedora-redhat-centos);
external-proxy mode does not install or manage Caddy. SELinux mode/policy and
firewalld rules are preserved. Allow incoming 80/443 in the appropriate firewall
zone for public HTTPS; never expose the loopback application port or PostgreSQL.
The official Caddy package supplies executable labels; see [Caddy SELinux guidance](https://caddyserver.com/docs/running#selinux-considerations).
For a confined existing Nginx/Apache proxy, ask its administrator to permit its
connection to the chosen loopback port under the site's SELinux policy. Inspect
`journalctl -u papertrail -u papertrail-proxy` and SELinux audit denials for failures;
do not disable SELinux or the LaTeX sandbox to bypass them.

Installer tests mock privileged provisioning. Real systemd startup, enforcing
SELinux, repository access and public certificate issuance still need validation
on the destination; isolated launcher tests do not establish those results.

## Package-based deployment

This package installs one website on **Ubuntu 24.04, Debian 12/13 or RHEL 9,
Linux x86_64**, with administrator (`sudo`) access. It uses PostgreSQL, Caddy for
HTTPS, and systemd to restart the application after reboot. The existing
`./run.sh` SSH preview is separate; these commands never adopt its database.

The web server runs as the unprivileged `papertrail` operating-system account.
The website's `root` account is a separate identity whose password you choose.
Training datasets and terminal agents stay on their existing machines; agents
connect to the new website's HTTPS `/mcp` endpoint.

## Build a release

On a build machine with Python 3.11–3.13 and Node 22.12+:

```bash
./deploy.sh package
```

This installs the locked frontend dependencies, builds the website and produces
`paper_platform/.runtime/releases/papertrail-0.30.0.tar.gz`. It includes the
application, compiled frontend, installer, dependency lock, release manifest and
checksums. It excludes runtime data, local credentials, `.git`, and Node modules.
The output file is never silently overwritten. The destination needs no Node.

Copy this package to the destination with `scp`. Extract it as your normal user
into a new empty directory; use only a package built from source you trust:

```bash
mkdir papertrail-release
tar -xzf papertrail-0.30.0.tar.gz -C papertrail-release
```

Checksums detect corruption and conflicting releases; they are not publisher
signatures. Keep distribution private or verify the source/release through a
trusted channel before running its installer with sudo.

## Prepare a new server

Point a DNS name, for example `papers.example.org`, at the server. Permit inbound
TCP ports 80 and 443, and your administrator SSH port. Do not expose port 8765 or
PostgreSQL. The installer does not change firewall rules or DNS.

For a package-only installation, install prerequisites on Ubuntu/Debian:

```bash
sudo apt-get update
sudo apt-get install python3-venv python3-pip postgresql postgresql-client \
  git openssh-client bubblewrap util-linux curl ca-certificates
```

Install Caddy using its [official package instructions](https://caddyserver.com/docs/install#debian-ubuntu-raspbian).
On a **new server only**, stop its unused default service before installing
Papertrail's dedicated proxy:

```bash
sudo systemctl disable --now caddy
sudo systemctl enable --now postgresql
```

Do not stop an existing website's proxy. Use `--proxy external` and integrate the
generated route with its operator as described above. For package-only RHEL setup,
first install system Python with `sudo dnf install python3.11 python3.11-pip`, then
run `sudo /usr/bin/python3.11 papertrail-release/deploy/platforms.py https`
(add `--proxy external` for an existing proxy). The source `./install.sh` does this
automatically. Use `/usr/bin/python3.11` in place of `python3` below on RHEL.

Required versions are declared in `release.json`: Python 3.11–3.13 and PostgreSQL
15–19 for 0.30.0. PostgreSQL major upgrades and OS upgrades are separate operations;
the application updater never upgrades the database server itself. Local PostgreSQL
uses its Unix socket and peer authentication: only the matching service account
can authenticate as the application's non-superuser database role.
The managed installer fixes this connection to `/var/run/postgresql`, port 5432,
database/user `papertrail`; ambient PostgreSQL shell settings cannot redirect
installation or backups. An external database needs a separately managed setup.

## First installation

```bash
sudo python3 papertrail-release/deploy/manage.py plan \
  --bundle papertrail-0.30.0.tar.gz
sudo python3 papertrail-release/deploy/manage.py install \
  --bundle papertrail-0.30.0.tar.gz --domain papers.example.org --port 8770
sudo papertrail check --public
```

Setup prompts privately for the website root password. There is no default password
and no sample paper or shared demo login. It creates a private random application
secret, database, service users and persistent storage. It downloads the pinned
LaTeX compiler and caches the repository-owned article/REVTeX examples. Actual
manuscripts compile offline inside the Linux sandbox.

Sign in as `root` at `https://papers.example.org/`. Add collaborators and Git-backed
papers through Account & agents. For private Git hosting, add **verified host keys**
to `/etc/papertrail/known_hosts`; validate fingerprints with your Git provider or
administrator. Do not blindly trust `ssh-keyscan` output or disable host checking.
Per-paper repository keys are generated through the existing website workflow.

Caddy obtains and renews public certificates when DNS and external connectivity
are correct. `check --public` validates the actual HTTPS certificate and readiness;
it never bypasses certificate validation. See [Caddy's HTTPS requirements](https://caddyserver.com/docs/automatic-https).
The installer reports backend readiness separately from public certificate issuance.

Re-running the same install command preserves root's password, secrets, papers,
and other accounts. An interrupted installation resumes the same package. It
refuses existing unmanaged system users, databases, or Papertrail data rather
than assuming they are safe to overwrite.

## Daily operation

```bash
sudo papertrail status
sudo papertrail stop
sudo papertrail start
sudo papertrail check --public
sudo journalctl -u papertrail -u papertrail-proxy --since '10 minutes ago'
```

`stop` stops the application and its Git/email workers; the proxy remains available
and returns an unavailable response until restart. For a full network shutdown,
also stop `papertrail-proxy.service`. The application binds only to loopback and
trusts forwarded HTTPS/client-address headers only from loopback. The proxy replaces
those headers instead of trusting client-supplied values.

To recover the website root account from the server:

```bash
sudo papertrail reset-root
```

This prompts for a new password and invalidates root's other sessions and owned
agent tokens. It does not erase users or research. Ordinary users change their
password through Profile. Email-address changes retain their separate verification
flow and do not require entering the account password.

## Patch and version upgrades

Build each new version on a build machine, copy its package to the destination,
then use the installer included in that new package:

```bash
sudo python3 new-release/deploy/manage.py plan --bundle /path/to/new-release.tar.gz
sudo python3 new-release/deploy/manage.py upgrade --bundle /path/to/new-release.tar.gz
sudo papertrail check --public
```

The installer records the installed version, release checksum, storage format and
migration-file checksums in `/opt/papertrail/installation.json`. It checks these
against the incoming package before stopping the running application. Version
comparison is numeric (`0.27.10` follows `0.27.2`).

- A byte-equivalent release is a no-op; changing contents requires a new version.
- Downgrades and unapproved version jumps are refused. Each release declares the
  oldest/newest source versions it can upgrade. Follow intermediate releases when needed.
- Previously shipped migrations cannot be modified or deleted silently.
- Application packages and dependency environments are stored in separate release
  directories. The updater does not `git pull` into the running application's code.
- Before migration, all application writers stop and a database-plus-files backup
  is completed. Django applies only migrations not already applied.
- Database/schema, isolated LaTeX, configuration and service readiness must pass
  before the new version is recorded as installed.

The installer also verifies that the PostgreSQL application account has no
administrator, database/role creation, replication or row-security bypass powers.
Application code, dependencies and the compiler cache become root-owned and
readable by the service; only persistent data and the compiler coordination lock
remain writable by that account.

If preparation fails before a backup or migration begins, `sudo papertrail abort-upgrade`
can cancel that preparation while retaining the installed release. Later stages
require resuming or restoring, not cancelling.

An interrupted operation is recorded in `operation.json`. **Do not delete that
file to bypass recovery.** If migration or validation fails, the application stays
stopped. Re-run the exact upgrade command to resume using the original backup, or
restore that backup. It never blindly switches to older code against a newer schema.

For release maintainers: increment `release.json`, frontend version, API schema and
MCP version together; preserve old migrations; explicitly declare `upgrade_from`;
test the oldest supported source version and a previous patch. Changing installer
or storage contracts requires a supported migration, not just changing a number.

## Backup, restore and moving servers

```bash
sudo papertrail backup
```

This briefly stops the application, then restarts it if it was running. It saves a
consistent PostgreSQL dump, paper artifacts/repositories, private keys, email settings,
installation secrets and the exact application package. Backups reside under
`/var/backups/papertrail/<backup-id>/`, accessible only to the administrator. They
contain confidential research and credentials: copy them off-host over a secure
channel and encrypt the destination storage. Configure your own retention and
scheduled invocation; there is no automatic deletion of old backups.

Restore a **trusted completed backup** by its exact ID:

```bash
sudo papertrail restore --backup /var/backups/papertrail/BACKUP_ID \
  --confirm-restore BACKUP_ID
sudo papertrail check --public
```

Restore replaces the database and paper state with the snapshot, including users,
password hashes, permissions and comments. Later changes disappear from the active
state. A pre-restore snapshot and the previous runtime directory are retained.
Restores keep the destination's current application port/proxy mode. Backups older
than 0.30 contain managers that only support managed Caddy/application port 8765;
reset to that configuration before restoring such a backup, or restore on a separate
legacy-compatible installation. An external-proxy installation must use the latter
path. Unsupported network combinations are refused before stopping or changing data.
Code and data are restored together. A failed/incomplete-state snapshot is marked
for manual diagnosis and cannot be mistaken for a completed recovery point.

To move to another supported server, install the package saved in the backup on
the new server, using its DNS name. Then copy and restore the entire backup directory.
The destination hostname is retained; the saved accounts, papers and secrets are
restored. Keep the original website stopped during the move so two installations
cannot publish competing updates. Public certificates are issued on the new server;
copying another machine's certificate private keys is unnecessary.

The existing SQLite demonstration/SSH preview is **not** a managed PostgreSQL
installation. This installer refuses to adopt it. Migrating that existing dataset
requires a separate, explicit SQLite-to-PostgreSQL transfer and validation; do not
copy `accounts.sqlite3` into the production data directory or point two services at it.

## Storage and troubleshooting

| Location | Contents |
| --- | --- |
| `/opt/papertrail/releases/` | Application releases and their Python environments |
| `/opt/papertrail/current` | Active release link |
| `/etc/papertrail/config.json` | Private service configuration, mode 0600 |
| `/etc/papertrail/known_hosts` | Administrator-verified Git server host keys |
| `/var/lib/papertrail/` | Durable paper files, private repository keys and email configuration |
| PostgreSQL database `papertrail` | Accounts, preferences, discussions, chats and tasks |
| `/var/cache/papertrail/` | Rebuildable compiler/package cache |
| `/var/lib/papertrail-proxy/` | Caddy's certificate state |
| `/var/backups/papertrail/` | Private, complete recovery points |

If the LaTeX preflight fails, inspect the service journal and the machine's policy
for unprivileged user namespaces/bubblewrap. Do not remove the sandbox or give the
application host-administrator capabilities to make it work. Both direct preflight
and the actual systemd service execute the isolated compiler check.

Do not run production setup on the PACE login host to test it. Repository tests use
temporary runtimes, local test databases and simulated service commands. A real
machine must pass `papertrail check --public` after installation; certificate issuance,
firewall/DNS and host security policy are specific to that machine.

### Validation performed for 0.30.0

90 installer/runtime checks pass, including a real isolated tmux/HTTP port switch,
busy-port preservation, stopped-state retention, failure recovery, cross-host
guards, supported OS selection, RHEL package commands, interrupted upgrades and
legacy restore guards. Privileged provisioning/services are mocked. 37 security/
account cases complete with one PostgreSQL-only skip; 41 MCP/client checks pass.
The frontend build, API schema export and unchanged database migrations are verified.
Existing 0.28/0.29 release packages are checked for migration/upgrade compatibility.
No public site, host package, firewall or live service is changed by these tests.

### Validation performed for 0.27.0

Tests cover release compatibility/corruption, failed-upgrade resumption, database
permissions, authentication, proxy trust and private backups. An isolated PostgreSQL
17.7 instance passed schema0025 →0026 migration, repeat migration and dump/restore
with retained account hashes, preferences and discussion records. A real Caddy HTTPS
proxy passed secure login, CSRF, agent authentication and origin checks using a local
test certificate authority; that authority was not installed in the system trust store.
Locked Python dependencies installed into a fresh environment, and the frontend
build and unit tests passed. The opt-in integration suite is
`test_native_integration.py`; it requires a disposable PostgreSQL cluster.

Full Ubuntu/Debian installation and systemd activation have not been run on this
PACE host. The installer and actual service both require the destination's sandbox
check to pass. Public certificate issuance is verified after DNS points to the real
server; the local HTTPS test does not claim that external DNS or certificates work.
