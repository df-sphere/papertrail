# Papertrail

Collaborative papers, experiments, reviews and authenticated agents.

After cloning on a supported Linux machine:

```bash
./install.sh
./run.sh
```

Installation asks for a **destination directory**, offers **local/SSH** or **public HTTPS**, asks for the application port, installs private dependencies,
builds the website and prepares the database and LaTeX compiler. Choose the
website `root` password at the hidden prompt. No default login or demonstration
data is created. Existing installations keep their accounts and papers.

To use a large disk or suitable NFS mount instead of the root filesystem:

```bash
./install.sh --install-dir /mnt/storage/papertrail --mode https --domain papertrail.stochastic-rnd.com --port 8770
./run.sh
```

New installations keep application releases, private Python/Node/PostgreSQL/Caddy,
papers, database, caches, temporary work, logs and backups in that directory.
Existing OS tools must already be available; missing tools are reported without
installing system packages. Only small systemd registrations, transient sockets
and launcher records remain outside the destination. NFS requires a hard mount
and PostgreSQL/HTTPS; local SQLite mode needs local storage.

If interrupted, rerun `./install.sh` from the **same source revision**. Saved
settings and verified downloads are reused; only registered incomplete artifacts
are rebuilt. Existing data/passwords are preserved. Do not delete control records.
Use `./run.sh --backup` for a complete stopped snapshot and `./run.sh --restore
/absolute/backup/path` for matching code/data recovery. Earlier releases and tools
must be retained. Completed older installations keep their legacy layout; using
`--install-dir` does not automatically migrate their data.

If a mistyped destination was never created (or remains empty), give the correct
`--install-dir` to start setup there. To explicitly reset unused setup choices, use
`./install.sh --fresh --install-dir /mnt/storage/papertrail` and supply your mode,
domain and port again. This checks the previous mount and never deletes files.
Once installation files exist, retry without `--fresh` to resume. It cannot reset
an installed site or bypass an unavailable mount.

Startup offers optional Resend configuration when email is not configured.
Press Enter to skip and continue. Users configure their receiving addresses and
notification preferences in the website separately.

```bash
./run.sh --configure-email  # Set sender, website URL and a hidden Resend API key
./run.sh --skip-email       # Start without the optional prompt
./run.sh --status
./run.sh --restart
./run.sh --stop
./run.sh --set-port 8770    # Preserve data; restart on this port if running
```

Local mode prints the URL and exact SSH tunnel command. Public HTTPS requires
Ubuntu 24.04, Debian 12/13 or RHEL 9 (including 9.6), administrator access and a DNS
name pointing at the server. Choose a managed Caddy proxy on free ports 80/443,
or an existing HTTPS server (`--proxy external`) and apply the generated route.
On other Linux x86_64 systems, local mode
requires the system prerequisites listed in help to be available. Neither script
changes DNS/firewalls or disables the LaTeX sandbox.

`--port` selects the local application listener (HTTPS default 8765, local default
8766). It does not change public port 443. If 8080 is busy, choose another local
port. If 443 is busy, the existing server can route this hostname to Papertrail:

```bash
./install.sh --mode https --domain papertrail.stochastic-rnd.com --port 8770 --proxy external
./run.sh
```

Apply `<install-dir>/config/proxy-snippet.caddy` or `proxy-snippet.nginx` to the existing
HTTPS server and reload it. Changing the application port later updates a managed
proxy automatically; for an external proxy, apply the regenerated snippet. Update
SSH tunnels/direct local URLs too. See [ports and existing proxies](paper_platform/DEPLOYMENT.md#ports-and-existing-web-servers).

Both scripts provide complete, dependency-free usage help:

```bash
./install.sh --help
./run.sh --help
```

For an update, stop the local site before replacing source, obtain a compatible
release, and run `./install.sh` followed by `./run.sh`. Version checks and
pre-migration backups protect existing data; an incomplete installation must be
resumed with the same source. Local and HTTPS databases are separate installations.

See [deployment and recovery](paper_platform/DEPLOYMENT.md),
[application and agent documentation](paper_platform/README.md), and
[security](paper_platform/SECURITY.md).

## Dedicated agent client

The website and agent client are separate installations. Run the client on the
machine with your research files, CPUs and terminal-agent login:

```bash
./client_agent.sh --help
./client_agent.sh --agent codex --login  # Or --agent claude
PAPER_API_URL=https://papers.example.org PAPER_API_TOKEN="$TOKEN" \
  ./client_agent.sh --agent codex --cwd /path/to/research --paper-id PAPER_UUID
```

For another machine, copy a matching **complete client tar archive**, extract it
and use its `client_agent.sh`. It includes private Python, offline dependencies
and provider downloads; no website installation is needed. The source launcher
fetches missing dependencies. Restarting retains the selected chat/native session;
`--new-session` explicitly starts another. Separate website chats stay separate.
See [client instructions](paper_platform/agent_client_README.md) for tokens,
profiles, existing session IDs, recovery, platform requirements and packaging.

## Maintaining compatible releases

Use [PLAN.md](PLAN.md) for active work, [VERSIONS.md](VERSIONS.md) for release
status and [SUMMARY.txt](SUMMARY.txt) for factual history. They should distinguish
implemented, tested, packaged and deployed changes. Do not include runtime files,
keys, credentials, native sessions, databases or research data in source/releases.

1. Start from a known release. Add tests for behavior and API compatibility before
   declaring it supported. Keep existing endpoints, fields, authorization and
   idempotency semantics stable. Add optional fields for compatible changes;
   breaking worker protocols need explicit negotiation and an upgrade path.
2. Assign a new semantic version (`major.minor.patch`). Never change the bytes of
   an already released version. Update `paper_platform/release.json`,
   `mcp_server.VERSION`, the final OpenAPI schema version, frontend `package.json`
   and its root lockfile versions, health expectations and release documentation.
   A patch fixes behavior compatibly; a minor version adds compatible features.
3. Declare the **tested** upgrade interval in `release.json`. 0.31.1 accepts
   website upgrades from 0.28.x through 0.31.0; older sites must first install a supported
   intermediate release. Never edit/delete applied database migrations. Add a
   migration, check forward compatibility with retained data, and restore matching
   code/data together if rollback is necessary. A database downgrade is not a
   supported recovery shortcut.
4. Keep Python/npm dependency lockfiles committed. Private website runtime pins
   live in `deploy/runtime-lock.json`; verify checksums from their official releases
   and the explicit conda-forge package metadata. When Python requirements change,
   regenerate `deploy/python-lock.txt` from the Linux x86_64 / CPython3.13 wheels
   and test installation with `--require-hashes`. Test cold PostgreSQL backups
   with the selected major version before changing its runtime lock.
   Update client Python/provider
   pins in `client-runtime-lock.json` from official release metadata and regenerate
   matching `client-python-lock.tsv`; verify SHA-256 checksums. Update the static
   help from `client_launch.parser().format_help()`. Test provider protocol peers,
   local approval/cancellation behavior and session resume before changing pins.
   A newer installed provider is not assumed compatible: the launcher keeps a
   tested private executable. Never bundle provider logins.
5. Run focused regression tests, export the API contract and build the frontend.
   Before release, test on a fresh installation and on the oldest declared
   supported previous version with representative retained data. Test both old
   clients against the new server and new clients against supported old servers.
   Include interrupted setup, failed upgrades, complete backups and restore.
   Run PostgreSQL migration/restore tests on the supported production database;
   SQLite-only results do not establish PostgreSQL compatibility.
6. Build immutable website and platform-specific client archives. Verify their
   manifests, migration hashes and checksums; test copied archives in clean
   environments without system Python/Node or repository imports. Record actual
   native OS/CPU test coverage: cross-building an archive is not a native test.
   Distribute archives/checksums through a trusted release channel.

Typical checks from `paper_platform` (use an isolated test runtime, never the live
runtime for deployment rehearsals):

```bash
.venv/bin/python -m unittest test_agent_client test_worker test_mcp test_mcp_bundle
.venv/bin/python -m unittest test_setup_cli test_deployment test_network_setup test_port_launcher
PAPER_RUNTIME=/tmp/papertrail-release-test .venv/bin/python manage.py test \
  workspace.test_chat workspace.test_security
PAPER_RUNTIME=/tmp/papertrail-release-test .venv/bin/python manage.py makemigrations --check --dry-run
PAPER_RUNTIME=/tmp/papertrail-release-test .venv/bin/python manage.py export_schema > openapi.json
(cd frontend && npm ci && npm run build)
.venv/bin/python deploy/manage.py package --output .runtime/releases/papertrail-0.30.0.tar.gz
.venv/bin/python build_agent_client.py --platform linux-x86_64 \
  --output .runtime/client-releases/papertrail-client-0.29.0-linux-x86_64.tar.gz
```

Client compatibility is separate from website database upgrade compatibility:
client 0.29 supports website 0.28.x and explicit `agent_worker.protocols: [1]`.
The 0.30 website retains protocol 1; existing 0.29 client archives remain usable.
Unknown older servers or incompatible protocols are rejected before work starts.
Keep protocol 1 until its fields and behavior can no longer be supported.

For **local/SSH updates**, stop the site, retain the old source, obtain the new
compatible source, then run `./install.sh` and `./run.sh`. The installer verifies
source identity, journals interrupted work and backs up before migrations.
Resume an interrupted installation with the same source. Read
[recovery instructions](paper_platform/DEPLOYMENT.md) before replacing data.

For **managed HTTPS updates**, transfer the verified website bundle, inspect
`deploy/manage.py plan --bundle FILE`, then use the documented privileged
`upgrade --bundle FILE` on the destination. Check health/login/paper editing,
comments, agents, synchronization and email after deployment. Keep the completed
backup and previous package until validated; restore through the documented
matching-code-and-data workflow. Never activate a package directly over a running
process or use an untested downgrade to recover.

For **client updates**, stop the worker, extract the new client alongside the old
one and restart with the same profile, `--cwd` and persistent state. Retain native
provider session storage. Do not copy server passwords or provider credentials
into a release. Release history must say whether live services were actually
upgraded; building a package alone does not deploy it.
