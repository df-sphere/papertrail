CURRENT — 2026-12-09: Installer destination recovery0.31.1 COMPLETE/PACKAGED; source checkpoint requested.
Baseline master7fb9b3b. A failed placeholder mkdir left destination.json and prevented
selecting real path. install_bootstrap now checks unused prior path/mount and permits
explicit path change; --fresh --install-dir resets unused options only. Does NOT
abandon/reset a real partial or completed installation. Missing/changed mount,
started reservation, files, permission errors, changed host/path or symlinks refuse.
Host/reserved journal fields added after successful reserve; normal resume preserves
files, and missing reserved directories cannot be recreated. No real server access.
23 new bootstrap cases;133 combined installer regressions+1health check pass. Frontend
build/typecheck, schema, Python3.9/shell/help and bundle compatibility checks pass.
Package .runtime/releases/papertrail-0.31.1.tar.gz (relative to paper_platform),158files;
release_id ac2dd061e3b6442bb9070c237e8af9047292043a2b67ea1764408fa45ff02f1c.
SHA256 16d7e71448c5319042e9fba19f31e5f1fc9e53d71b6cf6cf45b62a3e0eaba31e.
Evidence paper_platform/test-results/installer-recovery-0311/package.json.
Source checkpoint: Fix stale installation destinations and add safe fresh setup.
No running test processes/services or push/deployment. Old archives unchanged.
Updated source must reach amrnd; installed archives alone do not contain source
bootstrap. There run:
./install.sh --fresh --install-dir /home/diego/amrnd/projects_rnd/DFT/papertrail_service --mode https --domain papertrail.stochastic-rnd.com --port 8770
After files exist retry without --fresh. Never read/run/diff user credential scripts
(token.sh/zagent.sh/ztoken.sh); preserve unrelated AGENTS.md/pending_paper.txt/run-meeting.sh.

HISTORY — CURRENT — 2026-12-09: Private installer0.31.0 COMPLETE/PACKAGED; source checkpoint requested.
User explicitly approved the previously blocked0711 traversal change. No permission
question remains. Clarified chosen path holds all payloads; small systemd definitions,
/run sockets, journal/source pointer and existing OS prerequisites remain elsewhere.
New install path omitted -> prompt, default inside checkout (may itself be root disk).

FINAL APPROVED IMPLEMENTATION:
Layout.prepare_service_paths validates exact owned directories and changes only root,
tools, config, logs, tmp and selected tools/latex-* to0711 for HTTPS. Nonrecursive;
local layouts700, privatefiles600, data/database/control/backups700. No ancestors
changed. Unsafe compiler/outside/symlink fails before chmod. Called after PG init and
before service registration. Systemd resolves its initial executable before dropping
UID (verified officialv252execute.c), so ExecStart uses /usr/bin/env -- privatepython
wrapperargs. Root never needs to open private Python paths on root-squashed NFS.
stdin unit registration/read-only stat checks retained; inaccessible ancestors or
server policy need admin configuration, never silently broadened by installer.

VALIDATION:110 focused tests pass after final changes; permission bounds/idempotency/
symlink and integration ordering covered. Unit syntax passes inclspaces, shell/Python/
whitespace okay. Final frontend build passes (existing bundle-size advisory).
Earlier168 broad runtime/MCP/client tests + additional NFS cases, real fresh copied
install/retry/start/stop/port/cold backup/restore/root retention, synthetic.31.1 patch
upgrade+restore, real PG0025->0026+interrupted cold restore all passed. Backend37 with
1PG-only skip also retained. No schema change. No actual privileged target/systemd
execution or root-squashed NFS/SELinux/publicTLS test on amrnd; disclose that limit.

FINAL PACKAGE: paper_platform/.runtime/releases/papertrail-0.31.0.tar.gz
158 files, release_id b61fbfb769e01136bc7d9e23ffbedf50285ac776065bec7ee3dfede0cc33e2e2
SHA256 93b874bf5d98a5013d5aaaf8325ac2af48eb05ef6a8ef3ba9972b5c045a57de6
Verified previous manifests .28/.29/.30; earlier archives untouched. Preserve final
archive immutability: new bundled changes require a patch version. Test evidence and
final-package.json in paper_platform/test-results/private-install-031.

Source checkpoint: Add resumable private-directory installation (baseline6ca04a6,
master). No push/live restart or host package/service change; see git log for hash. Preserve user's AGENTS.md,pending_paper.txt,
run-meeting.sh and NEVER read/run/diff token.sh,zagent.sh,ztoken.sh.
No active tool sessions/goals/subagents. Prior temporary local andPGservers stopped.
/tmp/papertrail-031-cli is a disposable test clone/controller at synthetic.31.1,
installed restored old.31.0 and stopped; do not copy its version into real source.
/tmp/papertrail-031-private-test keeps prepared tool cache and older testcluster;
oldcluster predates newclusteridentity marker, don't adopt/reset it automatically.

To run new install on chosen server:
./install.sh --install-dir /YOUR/NFS/PATH/papertrail --mode https --domain papertrail.stochastic-rnd.com --port 8770
./run.sh
If interrupted rerun same source/command; completed stages/data preserved, known
incomplete artifacts safely rebuilt. No automatic removal of prior system RPMs.
Completed legacy layouts stay on old lifecycle; explicitnewpath withlegacyrecord
requires separateclone/migration. No other task work should be inferred.

HISTORY — CURRENT — 2026-12-09: Resumed task; implementation/tests done except NFS permission decision.
NOT PAUSED; user resumed. Do not commit unless asked. master HEAD6ca04a6 unchanged.
See latest SUMMARY. Local tmux stop bug FIXED via verified recorded wrapper PID and
SIGTERM (no tmux pane dependency). Root/private installation files remain0700/0600.

IMPORTANT APPROVAL REVIEW REJECTION:
Tried to permit traverse-only0711 on root, tools, config, logs, tmp, selected
 tools/latex-* so root-squashed systemd namespace construction can reach bind paths.
Automatic review rejected as broader access not specifically authorized. Patch did
NOT apply. Do not retry/bypass without new user authorization or a genuinely safer
alternative. We DID safely change root unit copy to install /dev/stdin, plus a
read-only sudo stat preflight. Preserve0700 until decision. Need user approval for
this six-directory category change, explaining other OS users can follow known
paths but cannot list these directories; private files, runtime/control/backups
remain private. Ancestors outside selected root may still need admin configuration.
Do not claim generic root-squash systemd startup verified. Public target untested.

DONE SINCE PAUSE:
- Serialized source bootstrap + destination reservations; safe no-symlink0600 locks.
- Child dependency commands inherit lifecycle lock after launcher death; background
  tmux service explicitly does not inherit it. Initial mount saved in source pointer.
- Early same-version/source immutability check before creating new operation journal.
- PG init data checksums and cluster installation-id marker; never reset existing DB.
- Activation guard outside control blocks automatic app start during migration/restore.
- Real local port retry/backup/restore/start/stop/compile/root hash retention allpass.
- Actual synthetic patch upgrade0.31.1 and restore to0.31.0 in /tmp copy allpass.
- Real PG0025->0026 and interrupted cold restore allpass with accounts/preferences/
  discussions/files retained. Test is test_private_postgres.py, opt-in
  PAPER_TEST_PRIVATE_TOOLS=/tmp/papertrail-031-private-test (uses NEW disposable DB).
-168 broad regression passes. After new registration/probe tests:30 focused private
  passes (previous28); combined logical total170. Prior backend37,1skip retained.
- Candidate build completed: 7f6fb721ef73cb08ae2f2fe482d909d5e49c27801381081553cf3a03ac80f543 (158 files).
  Exact artifact path is recorded in test-results/private-install-031/candidate.json.
 0.28/.29/.30 manifest compatibility passed. No final publication until permission
 decision; no tool sessions remain. Previous candidate was superseded.
- systemd-analyze verify exit0, Python3.9 bootstrap syntax, frontend/typecheck pass.
- Documentation now explicitly states NFS systemd traversal requirements and same-UID
  service mounts are defense-in-depth, not strong hostile-process isolation.

FIXTURE STATE:
/tmp/papertrail-031-cli/source is a disposable COPY of current source at synthetic
0.31.1, controller permits restore; installed runtime has been RESTORED to old
0.31.0-ccf2bb2438272873 and STOPPED. Never copy fixture version into real repository.
No port-change journal remains. Backups071006-9745acd5 and071917-30cb4154 available.
/tmp/papertrail-031-private-test old DB stopped; it predates cluster marker feature,
so do NOT silently adopt/reinitialize it. Opt-in PG test creates a separate temp DB.
Its control/install.lock was0600-fixed only in disposable fixture (old helper had
created644 before CLI umask). New production locks always0600. All user/real data
untouched. No running test servers. No active goals/subagents.

NEXT: finish candidate collection/history, ask explicit narrowly scoped permission.
Once authorized, apply permission changes only inside selected root, adjust tests/
docs and NFS root-access checks; test/build/package final0.31, update statuses.
If user declines, preserve0700 and determine alternate service/storage arrangement.
No extra broad testing needed beyond changed behavior and final package validation.
Preserve AGENTS.md, pending_paper.txt/run-meeting.sh and NEVER inspect credential
scripts token.sh,zagent.sh,ztoken.sh. Tools need explicit /bin/bash login:false with
approved require_escalated for workspace/isolated tests; no host privilege changes.

HISTORY — CURRENT — 2026-12-09: USER REQUESTED PAUSE for dinner. Do not resume until asked.
0.31.0 private destination installer is IN PROGRESS, NOT deployment-ready or committed.
Worktree master at6ca04a6; user AGENTS.md/pending_paper.txt/run-meeting.sh retained.
Never read/run/diff credential scripts token.sh,zagent.sh,ztoken.sh. No subagents.
Mandatory instructions already read. Implementation approval persists; no reapproval
needed on resume. Need finish approved --install-dir and safe interrupted retries.

Added modules: paper_platform/install_bootstrap.py; deploy/storage.py,
private_runtime.py, runtime-lock.json, python-lock.txt, portable.py,
portable_services.py, portable_service.py; test_private_install.py.
Modified entry.sh/setup_cli/release builder and fixture, metadata .31.0, source/MCP
schema version+openapi.json, help, README/RUN/DEPLOYMENT/SECURITY and history docs.
No live website restart, system package installation, service registration, commit/push.

IMPLEMENTATION:
- New installs: all heavy runtime/software/build/cache/data/backup files in selected
  root owned by installing OS user; only static units/sockets/source pointer outside.
  Private PBS Python3.13.18, Node22.23.5, Caddy2.11.9, conda-forge PG16.16 (21 exact
  package hashes via private micromamba). No system apt/dnf for new layout; existing
  OS small prerequisites (bwrap/prlimit/git/ssh/curl/findmnt/tmux or sudo/systemd/ss).
- Python wheels in deploy/python-lock.txt have sha256, --only-binary and pip
  --require-hashes. They match requirements.lock.txt/Linux x86_64/Python3.13.
  Automatic review rejected an earlier attempt to remove require-hashes because
  requirements.lock.txt lacked hashes; resolved SAFELY by generating this hash lock.
- Layout marker records owner/id/host/mount. Source destination pointer saved before
  bootstrap; exact owned incomplete artifact ledger permits rebuild, completed data
  or unknown dirs never cleared. Atomic initdb candidate renamed only after success.
- New NFS requires hard+HTTPS/PG; local SQLite NFS rejected. Check mount every op.
  Service namespace recognizes systemd's readonly bind of same recorded filesystem;
  operator check still rejects readonly/missing/changed mount. Needs destination test.
- systemd static units same installing UID, separate mount namespaces; application
  control/DB/backups hidden, code/tools readonly, mutable data/temp/logs allowed.
  Unit names hash(destination), /run same id private PG socket, no TCP DB listener.
  sudo only install unit definitions and systemctl. No user code executed as root.
- Portable install journal preserves same source/settings/backup, consistent cold
  snapshots (app+PG stop), checksummed restore retains replaced data. Restore journal
  resumes mid-swap; earlier release/tool paths retained, backups not standalone.
- source ./run.sh routes private mode, email settings, set-port, backup/restore/check.
  Legacy completed layouts use original path/managers (no automatic conversion).
  New source-bootstrap supports initial3.9 and locates3.11+ for legacy if needed.
  Pending new destination blocks accidental legacy-preview startup fallback.
- Fresh interrupted legacy (user deleted root dirs on amrnd): no blind RPM/user
  deletion. Private layout unique services avoids account conflict. If source record
  completed legacy survives, use separate clone; stale public listeners need inspection.

TEST RESULTS / EXACT PATHS:
1. /tmp/papertrail-031-private-test: real Python/PG/Caddy/Node installed. PG cluster
   init/auth/role+database provisioning/retry preserved recovery_probe row; STOPPED.
   Its socket override was <root>/socket for isolated test (not production /run).
   Config is HTTPS test papers.example.org. Never use it for local-mode config.
   tools/python-6b9a3ca15bd1a146/python/bin/python3
   tools/postgresql-220ce558c8e60b5f/bin, tools/caddy-5b8cb7faf8726a20/caddy
   tools/latex-9de4457fa427be3c (real article+REVTeX cache prepared successfully).
   First built bundle cache/release-612c290c15f83f04c4fed0f38ca88b5f62b330c801d279824ec42f0e5dce2671.tar.gz
   prepared releases/0.31.0-af47aa478d374eec (earlier code snapshot, not final).
   tmp/unit-validation/*.service: systemd-analyze verify exit0 after scalar-path fix.
   Only warning unreadable unrelated node_exporter unit. No units installed.
2. /tmp/papertrail-031-cli/source: copied checkout, full actual install.sh successful.
   /tmp/papertrail-031-cli/installation: new local SQLite private install, release
   0.31.0-ccf2bb2438272873. Generated random test-only root password not printed/saved.
   install uses copied source (not latest worktree). install.sh repeat passed, accounts
   preserved; run.sh start on18774 passed. Port change to18775 FAILED:
   'can't find pane: =papertrail-a52d7bd35572' in portable.stop tmux send-keys.
   stop also failed for same target. On pause verified recorded PID/host/uid/cmdline
   then SIGTERM to temporary wrapper; it shut down cleanly. REAL SITE NOT TOUCHED.
   This fixture retains control/port-change.json target18775. Database/account files
   and all artifacts retained. No backup/restore actual flow completed in this fixture.
   Fix send-keys pane target (e.g. =session:0.0, validate with real tmux) next.
3. /tmp/papertrail-031-python-wheels:37 exact downloaded wheels used to generate
   python-lock hashes; source copied install used PIP_NO_INDEX=1 and this directory.
   /tmp/papertrail-031-runtime has original PG solver metadata/micromamba dry-run.
4. /tmp/papertrail-031-regression.log:110 tests pass (private/deployment/setup/network/
   legacy real port launcher/runtime lock/serve). This predates latest three added
   private tests and bootstrap guards; rerun appropriate focused tests after fixes.
   /tmp/papertrail-031-backend.log:37 tests,1 PG-only skip, other36 pass; isolated
   PAPER_RUNTIME=/tmp/papertrail-031-backend-tests, workspace.test_security/accounts.
   /tmp/papertrail-031-schema.log exported schema copied to source openapi.json.
   Frontend built via private Node in destination, tsc+Vite passed (size advisory).
   No ongoing tool sessions/tasks remain besides completed schema session76781
   (may still be collectable). No subagents, no goal tool active.

RESUME PRIORITIES / REVIEW GAPS:
A. Fix/test tmux stop target. Extend real copied CLI run through port retry, backup,
   restore, check, final stop and root password hash equality. Source copy is older;
   don't overwrite immutable installed files. Controller code may be updated in the
   isolated source for testing, or simulate proper patch upgrade with version0.31.1
   ONLY inside test copy, then test restore to .31.0. Actual task release stays .31.0.
B. Recheck backup/restore interrupted phases with real PG/migrations, not just mocks.
   Source test_private_install.py added three tests after110-pass run, not yet run.
C. Bootstrap/storage concurrency: reserve occurs before layout.lock. Source early
   reservation id allows interrupted marker retry, but competing fresh launchers can
   race writing destination pointer/marker. Add source bootstrap lock or robust
   reservation serialization. Preserve exact root paths and unknown-directory guard.
   Bootstrap pending now remembers explicit mode/domain/port/proxy before downloads.
D. init_database recognizes existing PG_VERSION16 plus credentials; strengthen with
   installation-id cluster marker if needed; no data deletion. --data-checksums useful.
   New service check mount-bind matching verified only mocked; root-squashed NFS /
   SELinux actual systemd execution unavailable here. Do not claim tested deployment.
E. Runtime ready markers verify pinned archive identity/executable existence, not
   every installed file. Release verify checks manifest files but dependency venv only
   existence. Document trust model accurately. Malicious tar links blocked; review.
F. Snapshot incomplete .incomplete-* directories preserved, not accepted; docs allow
   explicit operator cleanup. No automatic cleanup of old complete releases/backups.
   Preserve original backup on migration retries; resume restore swap covered by unit.
G. Legacy compatibility: new release builder now requires deploy/runtime-lock.json
   and python-lock.txt; test_deployment fixture adjusted. Old bundle inspection still
   works. Verify final package against retained0.28/.29/.30 migration hashes/interval.
H. Final tests/build/package: syntax, help everyarg, focused tests (110+new), security
   if touched, no new migrations, schema, final frontend, immutable .31 bundle after
   all bundled edits complete. No .31 artifact in repository yet. Old .30 archive
   .runtime/releases/papertrail-0.30.0.tar.gz must not change. Existing .29 clients
   remain protocol1-compatible; do not rebuild/bump needlessly.
I. Review docs consistency (README/DEPLOYMENT now .31 private; older native sections
   retained), update PLAN/VERSIONS/agent_pending/SUMMARY actual completion/pass counts.
   No commit unless asked. Final user needs generic --install-dir example and same
   command retry assurance; distinguish remaining OS prerequisites and real-server test.

TOOLS: default exec sandbox fails ENOENT. Use /bin/bash login:false and approved
require_escalated exec only for workspace edits/isolated /tmp tests, never root host
changes. apply_patch works except delete+add samepath in single patch; use Update.
Do not use shell command substitutions for user strings or print secrets.

HISTORY — CURRENT — 2026-12-08: 0.31.0 approved implementation IN PROGRESS.
User explicitly approved destination work and safe retry cleanup after interruption.
New private layout modules and source routing are present but not yet fully tested.
Actual pinned Python/PG/Caddy test prefix /tmp/papertrail-031-private-test.
Continue portable lifecycle tests, help/docs, version bump, compatibility and package.
No system packages/services/deployment/commit. Earlier approval-pending notes below
are historical. Preserve user files and never access credential scripts.

HISTORY — CURRENT — 2026-12-08: Configurable destination/cleanup audit; implementation approval pending.
Latest: user reports deleting every listed native data/config/cache/backup directory,
including /var/lib/pgsql/data and /opt/papertrail (journal lost), on amrnd. User says
website not yet run, but install itself starts PostgreSQL and later the app. User now
confirms SQL was not used on this machine previously: fresh database setup is appropriate.
RPM packages, system users/units/wrapper and source launcher state can remain. Old
installer refuses existing unmanaged papertrail users; plan controlled fresh recovery
after inspecting destination state, not blind service-account or package deletion.
Work on master (user switched); HEAD6ca04a6 contains0.30 installer. User halted own
amrnd installation due small root filesystem, wants --install-dir PATH/prompt with
NFS support and asks where Caddy/other newly added packages are for removal. Do not
ask for a hardcoded destination again; implement generic flag after plan approval.
Need actual amrnd DNF history to distinguish newly installed vs preexisting packages;
cannot infer from this HPC host. Caddy/usr/bin/caddy installed via DNF; do not manually
delete RPM-owned files or blindly undo transactions containing core-system upgrades.
Proposed0.31 scope in PLAN: app/private deps/PG data/cache/temp/backups under chosen
path; minimum system registration/prereqs explicitly reported; durable recorded paths,
NFS hard-mount/root-squash/permissions/security checks, compatible interrupted recovery.
NFS PostgreSQL supported conditionally per official docs; do not claim always unsafe
or safe. Root ownership and root-executed code on writable NFS need explicit design.
No installer edits/removals/live changes yet; planning and history files only.
Current .30 release metadata/package untouched; no new tests needed for read-only audit.

HISTORY — 2026-12-08: RHEL9 and configurable ports0.30.0 IMPLEMENTED/PACKAGED, not deployed.
User approved RHEL support and requested install port prompt plus later port changes.
./install.sh --port PORT --proxy managed|external; interactive setup prompts.
./run.sh --set-port PORT; native equivalent sudo papertrail set-port --port PORT.
Busy-port check precedes stop; restart only if active; rollback/journals retained on
failure; root-owned network metadata authoritative for source wrapper. Managed Caddy
updated automatically; external HTTPS proxy requires applying regenerated snippets.
DNS/443 unchanged. RHEL uses system Python3.11+, AppStream PG16 on fresh install,
official Caddy COPR; existing DB streams/SELinux/firewall not replaced or disabled.
167 checks pass,1PGskip. Real isolated tmux/HTTP fixture confirms running/stopped/
occupied-port behavior and preserved test records. Root provisioning mocked; cannot
claim actual RHEL systemd/enforcingSELinux/publicTLS until destination amrnd testing.
Frontend/schema/syntax and old0.28/0.29 manifest/migration compatibility pass.
Native151-file package .runtime/releases/papertrail-0.30.0.tar.gz, release
7b595ed5fce93bee6adcc5dbb6c94307115a42f3f08f993719418cd6c2c9ac65.
Evidence paper_platform/test-results/installer-*. Existing0.29 client archives kept;
protocol1 unchanged. No live restart, package installation, credential read, commit or
push during implementation. User subsequently requested source checkpoint:
Add RHEL installation and configurable application ports. No deployment/push requested.
Preserve user AGENTS.md, pending_paper.txt, run-meeting.sh and credential scripts.
Never read/run token.sh,zagent.sh,ztoken.sh. Current hostgnr-1; live historygnr-2:8766.
Default exec sandbox failed to create processes; explicit /bin/bash + approved
escalated execution worked for isolated tests. No global/system changes performed.

HISTORY — 2026-12-08: Portable client0.29.0 COMPLETE; source checkpoint8397422, not deployed.
Approved Linux/macOS scope fulfilled: root client_agent.sh + tar bundles/private
Python3.13.18/offline wheels/provider pins, full help, stable startup resume, explicit
--new-session/--session-id/--chat-id and private origin/agent/provider/cwd binding.
Final archives48files each at paper_platform/.runtime/client-releases/0.29.0:
linux-x86_64,linux-aarch64,darwin-aarch64; hashes in test-results/client-final-archives.json.
Only Linuxx86_64 executed natively; other targets inspected. Intel macOS unavailable
because cryptography50.0.2 removed Intel wheels; no downgrade.169 tests pass,1PGskip;
real copied archive final smoke + fresh source install-only pass. No model/login calls.
Website package149files/release64cedbf3214a1ed78a5055abf48112f93141ce384d9956ae7c995aa09177ab7a,
compatible from0.28.0; no migration. Live gnr-2 not restarted/upgraded. Source version0.29.
Root README maintenance and client README complete. Public download/test caches removed
after quota pressure; final archives/logs retained. Existing MCP-only bundle preserved.
Do not read/run token.sh,zagent.sh,ztoken.sh; preserve user AGENTS.md/unrelated files.
Source checkpoint title: Add portable agent client with persistent sessions.
Includes RUN.txt and login clarification; no further implementation required;
do not automatically launch agents, change authentication or restart live services.

CURRENT — 2026-12-03: Two-command install/run0.28.0 COMPLETE, source checkpoint requested.
Checkpoint title: Add two-command installation and optional email setup.
User approved BOTH modes. ./install.sh and ./run.sh implemented with full --help,
private root prompt, optional Resend configure/skip/input flags, local version/source/
migration guards, recoverable backups/journal/repair and native HTTPS reuse. No demos.
77 operational cases pass;42 backend cases with1 PostgreSQL-only skip. Actual fresh
install, interrupted resume, offline REVTeX, lifecycle/reinstall, email pipe and
simulated patch upgrade retain root password/email/port and complete backup. Final
CLI suite30/30. Evidence test-results/setup-*; source baseline c71038f.
Terminal closure moved sessiongnr-2→gnr-1 and stopped live/test processes. Recovered
initial test copy at .runtime/setup-validation. Final isolated path recorded in
setup-final-path.txt (test-only0.28.1); both test sites stopped. Existing website
RESTORED on ORIGINALgnr-2:8766, health0.28.0,47 live tables/831 rows retained. No live
password/email edits, no migrations or real emails. Current terminal hostgnr-1;
use authenticated SSH to original host for runtime operations; preserve host locks.
Native package .runtime/releases/papertrail-0.28.0.tar.gz,149files, release
68dc6e685af2efc7c7628c07e73bafb17533fbfd89e46229c3c65da01db61556 verified/source-matched,
compatible with immutable0.27.1. Actual apt/systemd/public certificate checks require
supported Ubuntu/Debian destination; do not try those on this RHEL HPC. Main runtime
remains legacy/local; setup would require stopping its service and preserving data.
Keep user AGENTS.md/pending_paper.txt/run-meeting.sh and credential scripts untouched;
never read/run token.sh,zagent.sh,ztoken.sh. No further implementation work pending.

CURRENT — 2026-12-03: MCP context/monitoring0.27.1 COMPLETE/LIVE, checkpoint requested.
Checkpoint title: Complete MCP context and recurring agent request monitoring.
User requested all MCP context/details and recurring chat/comment checks. Added context
checklist/all guides, metadata discovery across123 operations, pinned chat/task overview
with request/proposal details (no master fallback), fresh discussions on worker requests,
room/thread/reply/attachment metadata and explicit history/prompt omissions. Inbox pages
via next_offset; owner preferences/current grants retained, no auto-resolution. Worker
poll interval configurable1–60s(default2),5s heartbeat; oldest eligible private/inbox
work selected to prevent starvation. Active terminal guidance60s+task boundaries;
MCP cannot wake idle models. Reconnect terminal MCP sessions and restart updated worker
files; do not read/run credential scripts or automatically restart user model services.
50 protocol/worker,56 backend,11 HTTP MCP,34 deployment,9 client-bundle tests and build
pass. Restricted socket tests interrupted then passed with allowed local sockets; no
real model calls. Source baseline d6fa3e7; user subsequently requested this checkpoint.
Live preview remains same host gnr-2:8766, now health0.27.1; unauthenticated MCP/schema401,
frontend assets exactly match staged build. No new UI changes. Before restart, backed up
SQLite to .runtime/preview/accounts-pre-mcp-context-20261204T022216Z.sqlite3 (0600), applied
previously pending0026 login-index migration, and verified47 tables/831 rows unchanged.
No new schema for MCP features. Source package .runtime/releases/papertrail-0.27.1.tar.gz,
release567913e2bc8ac9bb35ab14ccd707cf92a40d73d2daf9a3511e18b27eab8825f7; verified compatible
with immutable0.27.0 package. Evidence mcp-context-* in test-results. Public destination
systemd/certification and SQLite-to-production transfer still separate from local preview.
Preserve user AGENTS.md/unrelated files, never inspect credential scripts, do not commit
unless requested. Required implementation complete; no model/user content was fabricated.

CURRENT — 2026-12-03: security/deployment0.27.0 implemented, packaged; NOT activated on preview.
User approved native Linux/Caddy/PostgreSQL and version-aware patches/upgrades.
See paper_platform/DEPLOYMENT.md, SECURITY.md, release.json and deploy.sh. User requested
source checkpoint: Harden authentication and add version-aware deployment. No push or
activation requested. Preserve user AGENTS.md/pending_paper.txt/run-meeting.sh; never read/run/stage
credential scripts token.sh,zagent.sh,ztoken.sh. Existing live owner gnr-2:8766/0.26.2;
do not run the root installer on PACE or point it at the shared preview runtime.
New managed deployments start empty; no hard-coded root password or demo data. Private
config authoritative; supervisor loads it BEFORE runtime locks. Source/dependencies and
compiler cache become root-owned; compile lock/data remain service-writable. Fixed local
PG database/role; ambient PG settings scrubbed for admin/backup; excess privileges fail.
Manifest IDs/checksums/version ranges prevent downgrades, conflicting same-version builds,
modified old migrations and unsupported jumps. operation.json records recovery phase;
failed migrations stay stopped and exact resume reuses original backup. Never delete
journal to bypass recovery or switch old code onto a newer database. Restore code+data.
Migration0026 adds login expiry index, not applied live. Package built at
paper_platform/.runtime/releases/papertrail-0.27.0.tar.gz; ID in test-results/deployment-
package-final.json. Repackaged final reviewed source after an earlier uninstalled test build.
34 operational unit,52 SQLite(1 PG-only skip),47 PostgreSQL,27 email,2 real native HTTPS/
PG scenarios,23 frontend files/build pass. Fresh dependencies tested in /tmp/papertrail-
fresh-venv. PostgreSQL17.7 built from verified official source, isolated Unix-only test
cluster stopped after tests. Caddy2.11.9 official SHA-512 verified; local CA not installed
in system trust; all test web processes stopped. No real emails/model calls/live writes.
Destination Ubuntu/Debian systemd activation/public certificate remains untested here;
local systemd verification reports missing installed executable/PostgreSQL service paths.
Actual service ExecStartPre checks configuration/schema/isolated REVTeX; no sandbox bypass.
Old SQLite preview migration is separate. Review targeted tests/logs before any future
activation. No subagents unless explicitly authorized.

CHECKPOINT — 2026-12-03: user-requested source commit0.26.2.
Commit title: Add email notifications and tabbed account settings (after bf572ba).
Includes completed email, account tabs, launcher ownership and sign-in work. User
AGENTS.md edit and unrelated local files remain outside this checkpoint. No push,
new service restart or additional test runs; prior recorded validation applies.
Current live owner remains gnr-2:8766; sender setup/delivery validation separate.

CURRENT — 2026-12-03: account tabs/email password removal0.26.2 COMPLETE/LIVE.
Current service and shell now gnr-2, verified ownership and restarted there. gnr-1
has no managed session; do not follow older host notes without checking locks.
EmailSettings/password check removed; human-only API+CSRF+verification retained.
SettingsTabs keeps panels mounted/hidden to preserve unfinished forms; keyboard tests
and root/nonroot separation pass.46 backend,23 unit files,19 browser workflows pass.
Staged .runtime/settings-dist, live JS index-C1mlWk-s.js/CSS index-BpzyAkcR.css.
Evidence settings-* reports, email-browser-summary/accounts-browser-summary.json.
Source still uncommitted, including earlier email/launcher/sign-in changes. No new
migration or live content write; no real email validation. No remaining task work.

CURRENT — 2026-12-03: cross-host startup fix0.26.1 launcher patch COMPLETE.
User tried stop/start on gnr-2; gnr-1 was still healthy and held shared worker lock.
New runtime_lock.py plus serve.py holds service.lock across all child lifetimes;
email-worker.lock also records hostname/PID. run.sh detects foreign ownership before
spawn/log truncation, waits shutdown and supports --start/--stop aliases.23 unit cases
and isolated worker smoke pass. Restarted existing gnr-1 only; HTTP200 and owner locks
verified. Actual gnr-2 start/stop refuse with gnr-1 address, no local session/log loss.
Reports test-results/runtime-owner-* and runtime-email-smoke.json. No schema/frontend
changes; API/frontend0.26.0. No commit requested. Email sender setup remains separate.
Current terminal gnr-2; use SSH gnr-1 for managing this shared runtime. Do not move the
service or remove lock files to bypass ownership. Unlocked stale metadata is harmless.

CURRENT — 2026-12-03: Resend feature0.26.0 COMPLETE/LIVE; sender setup pending.
User approved Resend implementation. AccountEmail, EmailDelivery and migration0025;
verified email/private human endpoints, DB prefs master off/default General off;
transactional comment/chat enqueue + Pending task scanner (merge drafts included).
Email worker under serve supervisor; setup: .venv/bin/python manage.py configure_email
--from '<verified address>' --url '<website URL>' prompts key, saves0600 runtime JSON.
No key/domain/URL supplied; no email sent. Use same running host gnr-1 for restart;
current terminal gnr-2. No duplicate site against shared DB. Root/Alice email records
remain absent. Backend/API/frontend0.26.0; source baseline bf572ba, prior0.25.4 sign-in
fix uncommitted and preserved.87 distinct backend cases,23 UI test files,8 browser flows,
14 launcher/supervisor checks pass. Reports test-results/email-*. Migration retained45
old tables/820 rows; backup .runtime/preview/accounts-pre-email-20261203T191447Z.sqlite3.
Exact assets verified; index backup .runtime/email-index-before-20261203T191447Z.html.
Next: user chooses sender/address/URL and privately configures API key; real delivery
still untested. No source commit requested. Preserve user files and credential scripts.

DISCUSSION — 2026-12-03: email notifications, not implemented/approved yet.
Recommend Resend HTTPS API after reviewing official pricing/domain/API docs. Existing
preferences and Pending support recipient rules; no email delivery currently configured.
Questions pending: follow Pending vs every new paper comment; domain vs institutional
sender. Proposed verified account email, per-category DB preferences/master switch,
durable deduplicated queue/retries and configured links (SSH access still required).
No provider account/token/sending/runtime changes. Frontend0.25.4 fix remains complete.

CURRENT — 2026-12-03: sign-in landing fix COMPLETE, frontend0.25.4 live.
Baseline bf572ba. Logout now navigateTab(Paper), setMergeRequested(0), clear legacy
destination. Prevents prior Pending tab/merge request reopening after authentication;
explicit review links through login continue to work. New signin-browser.mjs has five
passing flows, unchanged paper heads and no JS errors. All22 frontend test files,
build/typecheck/diff checks pass. Assets .runtime/signin-dist activated on gnr-1:8766;
exact index/JS/CSS verified via SSH from gnr-2. Reports test-results/signin-*;
backup .runtime/signin-index-before-20261203T184559Z.html. Backend/API0.25.0 unchanged,
no restart/migration/live data/model operations. No required work remains or commit
requested. Preserve user files/credential scripts; no push.

CURRENT — 2026-12-03: compact anchor controls COMPLETE, frontend0.25.3 live.
User requested commit: Compact paper comment navigation controls, based on1525516.
See git log for milestone hash; only11 related source/test/doc files included.
User asks whether number and Show on paper duplicate actions and requests one row.
Confirmed both call open(false); number is comment ID, separate Page N is PDF page.
AnchorNote now has one button combining badge/page/action, with repair actions in the
same wrapping row. Relocated status compact Moved + explanatory tooltip; uncertain
anchors retain original-location/reattach. Source baseline1525516.
Build .runtime/anchor-controls-dist activated. Updated anchors-browser asserts one button,
inline alignment, reduced area-note height and navigation via both badge/action paths.
All15 annotation workflows and22 frontend test files pass; screenshot inspected.
Logs/reports test-results/anchor-controls-*; exact served assets verified on gnr-1:8766
from current gnr-2 shell. API0.25.0; no live data changes, migration, restart or model
calls. Backup .runtime/anchor-controls-index-before-20261203T183216Z.html. No required
work remains. Preserve user files and credential scripts. No push requested.

SOURCE MILESTONE — 2026-12-03: user requested commit; frontend0.25.2/API0.25.0.
Commit scope is all completed application work sincefb36b5b, title:
Add authenticated agent collaboration and private Chat rooms.
101 selected source/docs/test files; whitespace and credential-pattern scan clean.
Keep user AGENTS.md edits, pending_paper.txt, run-meeting.sh and credential scripts
outside commit. Generated clients/runtime/builds ignored. No push requested. Check
git log for final milestone hash; SUMMARY records validation and scope. All approved
implementation tasks complete; site remains on gnr-1:8766, shell on gnr-2.

CURRENT — 2026-12-03: Chat room removal COMPLETE, frontend0.25.2/API0.25.0 live.
User approved Chat rooms only. Single Members > Remove member picker/confirmation;
no default target, allowed human/agent choices, self-leave, last-person guard, Cancel
focus, inline errors and stale membership selection invalidation. General.tsx uses
existing API with duplicate-submit gate. Paper/account controls untouched.
4 new unit cases,22 frontend test files,1 backend test,9 removal browser workflows
and4 inbox regressions pass. Initial hidden-label selector collisions corrected and
both browser suites rerun. Dark/narrow screenshot inspected. Exact served assets match
tested .runtime/room-remove-dist on gnr-1:8766; no service restart/migration/live DB
writes/model calls. Reports test-results/room-remove-{browser,activation,live}.json;
inbox regression also updates agent-inbox-browser.json. Old index backup
.runtime/room-remove-index-before-20261203T181945Z.html. Current terminal is gnr-2;
do not start duplicate service. No required work remains; no commit requested.
Preserve all earlier uncommitted work and never inspect credential scripts.

PREVIOUS IMPLEMENTATION — 2026-12-03: Chat room removal only, frontend0.25.2 testing.
User approved rooms-only scope. Added RemoveRoomMember.tsx and roomMembers.ts:
single Members action, no default radio selection, searchable allowed people/agents,
Continue then explicit confirmation with Cancel focused, Back/Cancel/Escape, local
errors and stale-target invalidation. Last person blocked; self-leave uses same flow.
General callback reuses existing API, gates duplicate writes; no backend changes.
Build staged .runtime/room-remove-dist;22 frontend test files pass (4 new unit cases).
Synthetic room-remove-browser and updated agent-inbox-browser currently running;
logs test-results/room-remove-{browser,inbox-regression,backend}.log. Need finish
validation, inspect dark/narrow screenshot, activate assets only and verify gnr-1.
Current terminal gnr-2; no duplicate service/restart. Live frontend still0.25.1/API0.25.0.
No commit requested; preserve prior changes and never inspect credential scripts.

PREVIOUS DISCUSSION — 2026-12-03: consolidate removal controls; scope pending.
User asks opinion on one Remove button, then target list and conscious confirmation.
Inspected General.tsx (human/agent rows), Collaborators.tsx and Users.tsx; each has
per-row buttons. Recommend one entry per view, no selected target by default, explicit
named final confirmation; preserve existing permissions/history. Clarify rooms-only
versus also paper access/account removal before implementation. No code/runtime/tests
changed; no commit requested. Existing frontend0.25.1/API0.25.0 site on gnr-1:8766.

PREVIOUS — 2026-12-03: Chat scroll fix COMPLETE, frontend0.25.1/API0.25.0 live.
Room sends now merge into loaded history instead of replacing latest50/forcingbottom.
chatScroll.ts supplies bottom tolerance8px + contiguous/filtered message merging;
General uses layout effect after message render; Agent chat no forcedbottom on send.
5 unit cases,21 frontend test files,8 synthetic browser workflows all pass. Reports
test-results/chat-scroll-{browser,activation,live}.json + logs. Live assets verified
on gnr-1:8766 via SSH from current gnr-2 terminal. No restart/migration/live DB writes,
model calls or commit. Old frontend index .runtime/scroll-index-before-20261203T175342Z.html.
No required work remains. Preserve prior uncommitted work and credential scripts.

PREVIOUS — 2026-12-03: approved Chat/agent task COMPLETE, 0.25.0 live.
Resumed and reread all instructions/history. This terminal is on gnr-2; service is
still on gnr-1:8766. Read-only SSH to gnr-1 confirmed expected frontend assets and
papertrail-preview tmux session. Do not start a duplicate instance on gnr-2 against
the shared database. No further implementation/activation/testing required. No
commit requested; preserve all prior uncommitted work and credential scripts.
User controls: Chat > Members for human/agent membership; Account & agents for
off-default automatic replies. Inbox remains agent-only; statuses are beside source
requests. Existing workers need restart to load updated prompts/tools; no worker was
restarted or model called. Current host check did not change DB/preferences/content.

CHECKPOINT — 2026-12-02: 0.25.0 activation and live checks COMPLETE.
All required targeted tests now pass, including15 new lifecycle/concurrency cases,
41 connector/worker checks,20 UI test files,4 new +8 existing browser workflows.
Private migration rehearsal preserved42 tables; final username/plural build passes.
Completed: tmux session papertrail-inbox-upgrade ran paper_platform/.runtime/
finish_agent_inbox.sh. Durable state: paper_platform/test-results/agent-inbox-finish.
status and .log; activation and live JSON reports beside them. Inspect these first
on resume. Backup accounts-pre-agent-inbox-20261203T040035Z.sqlite3 created.
Activation JSON confirms42 old tables/71 files preserved and defaults off. Website
0.25.0 running on gnr-1:8766. Live root screenshot confirms username footer but was
captured before member rows finished loading; await roster render before any later
visual assertion/screenshot. Isolated full browser workflows already passed.
Do not repeat activation if its report exists. User authorized this work;
no further input needed, no commit requested. Auto-reply preferences remain off.
Live root/alice checks passed: exports/preferences unchanged, no JavaScript errors.
Completion status saved; no required work remains. No commit requested.

PREVIOUS CHECKPOINT — 2026-12-02:0.25.0 implemented, browser/rehearsal/activation outstanding.
User approved entire plan and asked if inbox is website-visible; agent tool only, status
beside origin requests. New modules agent_inbox.py/room_presence.py, migration0024, explicit
RoomAgent; one shared claimed queue consumed by existing service claim or papertrail_inbox.
Isolated native session per request, owner-only approvals via Open execution; no auto-resolve.
Schema118ops, MCP17tools/12guides. API/UI source0.25.0; live stillUI0.24.1/API0.24.0.
Build staged .runtime/inbox-dist. New frontend/agent-inbox-browser.mjs is synthetic test.
Browser checkbox initially delayed state; optimistic save corrected; current reruns active.
Backend13 new cases across runs pass (including concurrency, grants, own-branch staging),
prior98case run one membership fixture corrected; HTTP10tests two count/explicitmembership
fixtures corrected and passing targeted.40 connector+worker and1 new MCP tool pass outside
sandbox; sandbox single-tool run timed out. Logs test-results/agent-inbox-*.
Must finish browser/regression, backup/rehearse/activate migration+frontend safely, liveverify,
docs/exportopenapi/history. Never rerun old room_chat activation script (legacy counts stale).
Do not inspect credential scripts; no commit requested; retain all prior uncommitted work.

PREVIOUS PROPOSAL — 2026-12-02:Chat presence/removal/automatic inbox (now approved).
User also wants human labels username-only:alice, agent sqr_chat (alice). Current
RoomMember has user only; room_chat.enter checks request.user, agents inherit owner
membership. mention_candidates exposes active scoped agents; members API GET/POST
only. Worker.run claims private ChatJob only;heartbeat5s/live45s. MCP-only activity
must not imply continuous listening. Add shared leased inbox for both executors,
distinct room/thread model contexts, owner preferences, direct addressed human triggers
and staging rules. Confirm removers/plan before implementation. No code/tests/runtime
changes this review; versions still frontend0.24.1/API0.24.0. Do not read token scripts.

CURRENT — 2026-12-02:History task list removed, frontend0.24.1 live; API0.24.0.
User approved removal. main.tsx drops task accordion/list/buttons but retains focused
task discussion from Pending. Saved task snapshots and exports remain unchanged.
The preceding A→B task-button bug is superseded by removing that path, not a general
focusedDiscussion fix.4 backend tests,5 browser checks and live root/Alice pass.
Persistent runner frontend/history-tasks-browser.mjs uses synthetic temp data; reports
test-results/history-tasks-removal{,-live,-activation}.json and related logs/screenshots.
Assets activated without restart/migration/content writes; old index backup
.runtime/history-index-before-20261203T025003Z.html. README and tracking docs updated.
No required work remains. No commit requested; preserve all existing uncommitted work.

REVIEW — 2026-12-02:History tasks audit complete,0.24.0 unchanged.
New workspace/test_history_tasks.py4tests pass. Snapshot titles/status/counts and
branch isolation work; legacy task owner free text does not assign Pending. Personal
reminders separateDB. Task discussion resolution independent of task.status.
ConfirmedP2 in main.tsx:2471-2485:Pending opens taskA focusedDiscussion; Discuss taskB
only setTarget(B), !focused blocks B, focused.targetA remains active; commentpostsA.
No fix yet (user asked review). .runtime/review_history_tasks.mjs audits synthetic
runtime against current frontend/dist;5checks pass,1finding. JSON/logs/screenshot
under test-results/history-tasks-review*. No live data/service/content/commit changes.

CURRENT — 2026-12-02:0.24.0 Chat completed/live gnr-1:8766. No commit requested.
Read newest SUMMARY/PLAN for full task and evidence. New room_chat.py/models/migrations
0022/23; General.tsx now private member Chat stream, Agent Chat unchanged. Required
descriptions public; root no privacy override. Tags alone create Chat-message Pending;
access requests visible all paperusers until resolved. DB attachments10MiB/file,
5/message/50unsent sender/room. Any member invites paperusers/decidesrequests.
Migration imports8legacy messages/4rooms, preserves authors/times/links/status and
existing access; starterdesc. Old records/views retained, populated downgrade refuses.
MCP16tools/11guides/111operations. Latest newtest14 +57regression +10HTTP =81distinct;
16stdio+24worker+9launcher=49;20UItestfiles;8Chat+10account browsers all pass. New queued
revocation/replay test passes. Rehearsal37oldtables unchanged; activation preserves71
paperfiles and business DB values. Backup accounts-pre-room-chat-20261203T013346Z.sqlite3.
Live root/Alice checks pass with no new messages/members/content/preference changes.
Scripts .runtime/{rehearse_room_chat,activate_room_chat}.py and verify_room_chat_live.mjs;
reports/logs test-results/live-room-chat-* and chat-*, room-chat-*. Do not rerun migration
rehearsal/activation scripts designed for pre0022 DB; now already migrated.
Do not inspect/run token.sh,zagent.sh,ztoken.sh. All previous uncommitted work preserved.
Standalone copied bundle0.22.12 unchanged: old room tool signatures need generic new
routes/rebuild; local worker processes load new MCP implementation next restart. No
worker restarted, external/model calls or real agent credentials issued/read. No required
work remains.

CURRENT — 2026-12-02:REVTeX support fixed; compiler/setup0.23.1, site0.23.0.
latex-bootstrap-revtex.tex and latex-setup.sh cover journal class plus smaller and
nested-script math font families (Tectonic lazily fetches only exercised fonts).
Warm only trusted repo fixtures online, never user papers; runtime offline sandbox
unchanged. Cache now serves named DFT proposal76e73f69-1efc-4267-96f4-048b915d6b6e
revision2,6 pages/102165 bytes. .runtime/verify_revtex_draft.py and verify_revtex_live.mjs
confirm offline and HTTP200 previews with unchanged source/status/head. Private PDFs,
logs/reports under test-results/revtex-*. No service restart or publication.25 editing/
certificate cases pass across runs after adding explicit publish grant to old authorized-
agent test fixtures; last REVTeX test rerun after cache warming completed. Initial
missing font failures and warm-up race resolved. No source commit. Do not run tests
while adding new package/font fixtures to the shared cache; finish warming first.

CURRENT — 2026-12-02:0.23.0 website MCP completed/live gnr-1:8766, no commit.
/mcp or /mcp/ (Streamable HTTP), every request requires Bearer agent credential.
config/asgi.py routes Django+SDK; serve.py supervises Uvicorn+sync_upstream. Official
SDK2.3.0 dependencies installed in website .venv; combined requirements.lock updated.
workspace/remote_mcp.py per-request ContextVar/InternalAPI uses real WSGI middleware,
not loopback networking/test clients. Context isolation, revocation, scopes, origin,
body limits verified. Stateless HTTP keeps no implicit task; pass proposal/revisions
explicitly and use restricted credentials for review-only executors. OAuth unsupported.
Schema describes every94 API operations; mcp_discovery supplies11 guides/catalog/
operation reference closure via existing authenticated schema endpoint.16 tools,
new read-only papertrail_help added to worker trust registry (running worker loads
on its next restart; not restarted here). Existing0.22.12 portable bundle unchanged.
Remote MCP is not the chat polling worker or model runtime. Account copies URL.
Live root/Alice UI/schema401 checks, unchanged members/heads/preferences, assets and
noJS errors. Backed up accounts-pre-remote-mcp-20261202T172241Z.sqlite3; all business
DB values and57 files preserved/no migration. Logs remote-mcp-*.log; preserve/live
reports live-remote-mcp-*.json. Activation .runtime/activate_remote_mcp.py and browser
verification .runtime/verify_remote_mcp_live.mjs. No token scripts read/issued, model
calls or real content/account/membership edits. User files preserved.99 distinct
backend cases/58 connector+worker+launcher checks/20 UI test files/10 ASGI browser
flows pass across targeted runs. Test logs retain earlier fixed fixture/registry
failures; final HTTP/SDK/worker logs are clean. No pending implementation work.

CURRENT — 2026-12-02:0.22.12 connector bundle delivered, website still0.22.11.
Root papertrail_mcp_client/ is generated/ignored,9.6MB with28 original wheels and
manifest/hashed lock/standalone connector/setup/run/README. No credentials. Target
Linux x86_64/CPython3.13/glibc>=2.34 verified here; destination async question not
answered yet, don't assert compatibility elsewhere. Rebuild via build_mcp_client.py
into a NEW output directory; it refuses overwrite. Downloaded tested wheels also
in .runtime/mcp-client-test-dist/wheels. Maintain sources client_bundle/* and
requirements-mcp.lock.txt; avoid source-copy drift by rebuilding distribution.
setup verifies hashes/Python/minimumglibc then offline installs in a new marked
venv. Never copy its installed venv to another machine. mcp_server main(argv)
supports help/version/url/token-file/check; Service imports and stdio worker use
unchanged.16 test_mcp +9 test_mcp_bundle cases pass; verify_mcp_bundle.py confirms
offline copied-path install and15 tools via real stdio against synthetic loopback.
Run protocol/integration outside sandbox; sandbox in-memory calls timed out while
outside passed. Public wheel downloads required approved network; no real tokens
read/issued, server restart or commit. Final manifest checks pass. User files and
existing uncommitted website changes remain preserved.

CURRENT — 2026-12-02:0.22.11 live on gnr-1:8766; work completed, no commit.
Activation .runtime/activate_account_permissions.py backed up accounts-pre-account-
permissions-20261202T160929Z.sqlite3 and old index. No migration, business DB values
and57 files retained. Live root/Alice script verified saved profile inputs, protected
root/removal controls, unchanged members/heads/preferences, matching assets/schema,
no JS errors. No real account/access/name changes, worker restart or model calls.
Existing worker must restart to load404 cancellation fix; server access revocations
already enforce current roles.28 backend,84 units,10 browser flows and worker unit
pass; reports in test-results/live-account-permissions-*.json and accounts-browser-
summary.json. Preserve prior uncommitted0.22.8–0.22.10/user files/credential scripts.

Prior staging verification — 2026-12-02:0.22.11 account controls tested.
account_control.py handles confirmed account soft-removal and paper-only access
removal; serialize with membership grants using initial user-row writes. Preserve
authorship and private records; cancel jobs/approvals, expire task credentials,
leave worker slots reserved until acknowledgement/lease expiry. Root protected;
global removal guards sole active owner. UserAccounts and Collaborators confirmations
refresh current members and recipients. Session now includes raw saved name; profile
is controlled with separate creation fields and @username, unchanged name omitted
on password updates. Root saved name was already Workspace administrator, not Diego.
28 backend,84 units,10 browser workflows, worker cancellation unit, build/drift pass.
Two expanded account cases rerun pass. Browser uses temporary DB only; new access
after removal defaults to editor, so test explicitly selects reviewer when regranting.
Prepared .runtime/activate_account_permissions.py and verify_account_permissions_live.mjs.
No migration; stage chat-dist current. Worker404 cancellation applies on next restart;
do not restart existing real worker/model just for tests. No actual membership changes
or source commit. Never inspect credential scripts token.sh/zagent.sh.

CURRENT — 2026-12-02:0.22.10 collaborator controls live on gnr-1:8766.
users_view GET requires root + collaborators capability for root agents, returns
only active id/username/name. POST account creation unchanged. Collaborators.tsx
owns async list/member/selection/loading/result state. CreateUserForm callback
selects new username; root menu places collaborator form beside creation. POST
response directly replaces attached member list, onMembersChanged refreshes main
participants with paper/account guards. Existing editor/reviewer updates retained;
owner options disabled and server protection unchanged. Same-role submit disabled
with explanatory text. Separate generation/lifetime guards and queued reload handle
creation finishing during an access save. No real user grants performed during tests.
15 account tests,84 units,7 browser workflows pass. Explicit aria-labels needed for
select queries; participant labels are usernames, not full display names. Real site
GET users4 accounts, reported paper2 members; root/Alice read-only checks preserved
memberships/heads/preferences, no JS errors. Backup accounts-pre-collaborators-
20261202T152450Z.sqlite3; .runtime/activate_collaborators.py preserves business DB
values and57 files, excluding only upstream checked_at/next_attempt_at and worker
last_seen. No migration/worker restart/model call/source commit. User files and
credential scripts remain untouched. Previous0.22.8/0.22.9 uncommitted work retained.

CURRENT — 2026-12-02: provided other-agent paper-update handoff and root login.
Actual installed MCP interpreter: paper_platform/.runtime/mcp-venv/bin/python;
required MCP imports pass. README portable .mcp-venv does not exist here. User must
create one scoped token per external agent for selected paper; default review-first.
Root fixture checked against active DB hash, never log/store its password in docs.
No real token issued, paper updated, service started or commit created in this turn.

CURRENT — 2026-12-01:0.22.9 shared PDF settings live on gnr-1:8766.
New ZoomControl/pdfZoom helpers; generic account preference setter handles numeric
pdfZoom25–300. Every Pdf instance receives one shared value/save/error callback and
numbered download name. CompareCommits adds optional two-viewer PDFs; native links
get zoom fragment. PaperNumber is durable metadata independent of disposable Paper;
migration0021 backfills Membership/Upstream/index UUIDs. Never delete number mappings
on remove/reindex. Safe filename helper permits matching paper-number name override
so HTTP headers honor the current UI title. Blob downloads use HTML filename.
84 units,37 backend checks and27 browser flows pass. Data-preserving activation helper
initial post-start strict audit flagged only upstream retry times and worker heartbeat;
SQL comparison confirmed this before live verification. Live Alice/root controls,
actual PDF headers, assets, schema and preserved heads/preferences pass. Later browser
preference saves/discussion changes are user activity; do not roll them back or expect
current DB to equal the pre-update backup. Four archives validate; SQLite integrity ok.
Reports live-pdf-settings-{preservation,verification}.json. Backup accounts-pre-pdf-
settings-20261201T222953Z.sqlite3. .runtime/activate_pdf_settings.py now excludes only
expected startup timestamps in its post-start check; migration check stays exact.
No commit requested. Preserve earlier0.22.8 work and user files/secrets. Browser fixture
must await Matches this draft before leaving editor, else a second compilation correctly
fails with busy compiler. No product compile change made. Number+short title was the
stated default after optional filename question received no answer.

CURRENT — 2026-12-01:0.22.8 room request chooser follow-up live on gnr-1:8766.
Prior room badge toggled onlyTagged globally, hiding other rooms without a jump.
User wants choices when multiple requests exist, expanding selected conversation.
RoomRequests.tsx now mounts a bounded scrollable list under each room badge,
fetches only unresolved addressed threads with pagination, groups by conversation,
and shows each targeted comment as its own choice. General selects exact focus
(thread/comment/request sequence), restores all rooms, and reuses existing expand/
scroll/highlight path even for older threads. Closing/switching aborts list reads;
loading/empty/retry states local to chooser. Global Requests for me stays independent.
80 actual frontend unit cases pass outside sandbox. NOTE: sandbox Node runner emitted
only19 passing file wrappers; use approved npm run test:unit outside sandbox to
confirm individual cases.11 isolated browser workflows passed with final bounded-list CSS; build/diff clean.
Static assets activated; Alice/root live checks confirm matching assets and preserved
heads/preferences, no JS errors. Fixture rooms lacked current request badges;
chooser interactions verified against isolated data. No API/model/migration changes,
service restart or DB/content writes. Previous index retained as
room-request-chooser-index-before-20261201T214058Z.html; reports live-room-request-
chooser-{activation,verification}.json in test-results.
Pending separate requests: shared PDF zoom preference, download naming, Private
label explanation, discovering root Add paper / Account & agents→Papers and SSH setup.
No source commit. Preserve user files and secret token.sh/zagent.sh.

CURRENT — 2026-12-01:0.22.8 General visibility/request navigation live on gnr-1:8766.
Baselinefb36b5b, no source commit requested. Migration0020: nullable hide_resolved_
general_conversations preference default false; RoomThreadView unique(user,thread)
atomic UPSERT for expanded. Unset open expanded/resolved collapsed; explicit choices
survive status changes. Human GET annotates personal view in one query; normal agents
see defaults. Shared CollaborationEvent receipts exclude personal fields; decorate
responses after mutation. Recipient helpers use structured To identities and all
owned agents; no free-text @mentions parsing. Pending latest explicit target wins
over later General reply; tagged counts overlap General but totals count once.
General room counts/filter, Go/Next highlighted comments and Pending comment_id
navigation implemented. Room aggregation needs explicit created_at,id order for
stable pagination. View sequence guards prevent old polls overwriting local choice;
finished overrides clear once a subsequent server read includes them. Native state
preserves unsent replies across expansion; filters/navigation only persist view state.
30 backend,79 units,8 new +9 existing browser workflows pass; build/schema/migration/
diff checks pass. Live Alice/root checks pass.57 common files and all previous DB
values retained; backup accounts-pre-general-conversations-20261201T212233Z.sqlite3.
Helpers .runtime/activate_general_conversations.py and verify_general_conversations_
live.mjs; reports test-results/live-general-conversations-{preservation,verification}.json.
One initial live login returned SQLite locked in LoginAttempt.get_or_create while
worker polling continued; retry passed. Track login locking as separate follow-up.
No worker restart, actual model call or real content edits. Preserve AGENTS.md,
pending_paper.txt, run-meeting.sh and secret token.sh/zagent.sh. Do not read secrets.

CURRENT — 2026-12-01: user requests source milestone0.22.7, parent8f6d5e1.
Title: Improve editor navigation and highlight search matches. Completed editor/PDF
work, tests and documentation included. Recorded77 units/32 browser checks plus
build/schema/live verification pass; no code changes since validation.
Next pending request (interrupted before any implementation): General hide-resolved
checkbox in Preferences, per-user persistent expand/collapse for all conversations,
Pending tagged indicators and room highlights/navigation to addressed conversations.
Preserve AGENTS.md/pending_paper.txt/run-meeting.sh and secret token.sh/zagent.sh.
No source push or live changes requested by the commit action.

CURRENT — 2026-12-01:0.22.7 editor navigation/search live on gnr-1:8766.
SourceEditor uses an in-flow transparent pre mirror for natural height/highlights
and an overlaid native controlled textarea. Never height:auto the focused source;
old browser repro shifted635px, final typing keeps exact scroll. Title measured
out of flow. revealSource only runs for explicit Find or reverse lookup; PDF
navigation only adjusts its own container. lineForPage chooses first valid line
on current page, lineRange preserves UTF-16 offsets. Reverse button guarded by
current source signature; skipFollow prevents round-trip PDF repositioning.
PdfViewer continuousReading enabled for main edit/staging/review previews. Shared
pdfText helpers extracted from annotations; TextLayer ranges project real glyph
bounds for Find. searchSequence cancels obsolete searches. PdfPage retains the
followed request ref across lazy highlight remounts, preventing old-match jumps.
Both preview controls say Compile preview; PDF-panel aria-label distinguishes it.
77 units and32 browser checks pass:5 navigation,15 annotations,11 agents,1 gray.
Live Alice/root check search highlights, matching assets and unchanged heads/prefs.
Activation backup accounts-pre-editor-navigation-20261201T204536Z.sqlite3 preserved
all prior DB values and53 paper files. Reports live-editor-navigation-{preservation,
verification}.json in test-results. Schema parity/diff clean. No migration, model
call, live content edit or agent-service restart. No commit authorized. Preserve
user files/secret launchers. Optional toolbar/comment-approval choices unchanged.

CURRENT — 2026-12-01: user requests source milestone0.22.6, parent2fd15e1.
Title: Polish PDF rendering and agent chat history. All completed PDF/chat polish,
regression tests and docs included; existing live0.22.6 remains unchanged.
Next pending user request (turn interrupted before implementation): stop textarea
editing from jumping the cursor line to viewport bottom while preserving source-to-
PDF page following; highlight PDF Find matches and add highlighted source-editor
Find. These features are NOT implemented in this milestone. Record next version
when work begins. Toolbar and comment-approval optional choices remain unanswered.
Preserve user AGENTS.md/pending_paper.txt/run-meeting.sh and secret token.sh/zagent.sh;
no source push requested. Validation73 units/32 backend/18 browser checks already pass.

CURRENT — 2026-12-01:0.22.6 PDF/chat polish live on gnr-1:8766.
PdfPage uses render identity and hidden canvas until completion; pdfRender.ts paints
into an offscreen HTML canvas and copies once. Release buffer after settled render;
clear task before release because PDF.js cancel() may call endDrawing after success.
Unit tests cover publication timing, original colors, cancellation, failure and
post-completion cleanup. Frame sampler confirms zero visible white frames in gray
mode through real manual/idle compilation and failure recovery; original colors pass.
Chat recent_drafts_collapsed lives in conversation.client_state (default expanded).
UI persists optimistic collapse with rollback; atomic fresh-state PATCH prevents
composer autosave from overwriting it. No migration. Human answer messages include
input_exchange metadata and readable question/answer body. Older generic system
messages are enriched via retained ChatApproval/event UUID at read time, stable IDs,
no DB rewrite or duplication. Private-marked answers masked; scoped privacy retained.
Answer submit fetches history immediately and avoids updates across chat switches.
SQLite worker_service(lock=True) reserves writer with no-op update before reads;
fixes observed heartbeat upgrade error and retains instance fencing.
73 units/32 backend pass;1 focused PDF +11 remaining chat +6 draft-link browser
workflows pass. Combined run exited143 after5 passes; split remaining run finished
cleanly, no final browser/server errors. Build/schema/migration/diff/live checks pass.
Backup accounts-pre-chat-polish-20261201T200122Z.sqlite3 retains all prior DB values/
53 files. Helpers activate_chat_polish.py/verify_chat_polish_live.mjs and reports
live-chat-polish-{preservation,verification}.json. Source uncommitted on2fd15e1.
No actual worker/model calls or live content edits. No worker restart needed.
Preserve user AGENTS.md/pending_paper.txt/run-meeting.sh; never expose or commit
secret token.sh/zagent.sh. Toolbar choice and comment-approval scope still pending.

CURRENT — 2026-12-01: user confirms the preview works and requests0.22.5 commit.
Source milestone Add agent chat, shared drafts and preview controls, parent5e13e88,
includes completed0.22.0–0.22.5 and tests/docs. Keep user AGENTS.md, pending_paper.txt,
run-meeting.sh and secret token.sh/zagent.sh outside commit. Runtime data stays ignored.
No push requested. Last68 units/12 chat browser flows/build/live checks pass; prior
backend/worker/draft-link results recorded. Toolbar choice and comment-approval scope
remain pending; do not infer a decision. User reports working preview; no new changes
or manuscript repair needed for this commit request.

CURRENT — 2026-12-01: 0.22.5 preview feedback live on gnr-1:8766.
User reports both manual and continuous human edits absent from PDF. Latest retained
EditorDraft contained exact empty prefix \textbf{\textit{\begin{itemize}\n\item \n\end{itemize}}}
before documentclass; compile_error Missing begin{document}. No retained source
changed. Expanded real-LaTeX browser suite passes on both0.22.4 and0.22.5: human
manual/idle preview before and after agent repair, safe undo/collisions and staged
repair. No synchronization failure reproduced; do not claim one was fixed.
previewStatus.ts prioritizes current failure over matching old successful signature.
Editor shows compile failures once beside PDF with stale-output notice and expandable
Compiler details; top banner retained for other errors/hidden preview. CSS bounds log.
68 units (three new),12 browser flows, build/schema/diff and live Alice/root pass.
Backup accounts-pre-preview-status-20261201T190848Z.sqlite3 preserves all DB values/
53 paper files. Helpers activate_preview_status.py/verify_preview_status_live.mjs;
reports live-preview-status-{preservation,verification}.json. No source commit or
real worker/model actions. User toolbar preference question (remove/relabel) pending;
keep toolbar until answer. Prior comments-approval question also remains unchanged.
Do not expose/commit secret zagent.sh/token.sh or alter user-owned instruction/files.

CURRENT — 2026-12-01: 0.22.4 saved draft controls live on gnr-1:8766.
staging.delete_draft uses archive lock, human owner and exact expected revision,
confirmation/idempotency checks, active ChatJob exclusion and Git publication
protection. Write-only atomic block marks deleted, retains a StagingRevision and
revokes scoped StagingCredentials. No primary agent credentials are changed.
get_proposal denies deleted except internal deletion retry; list/inbox/message
enqueue exclude deleted. Published drafts and merge reviews cannot be deleted.
EditorDraft buffers/history are retained; publication to deleted proposals fails.
Conversation detail recent_drafts aggregates latest job time across all jobs,
deduplicates proposal IDs before limiting to three; deleted proposals omitted.
Chat labels rank/title/branch/status/time, number 1 Latest. UI Delete draft on
saved cards/open review confirms and closes the deleted review, with stale errors.
59 backend, 65 frontend units and 5 isolated draft-links-browser workflows pass;
build/schema/migration/diff checks clean. Live Alice/root check passes. Backup
accounts-pre-draft-links-20261201T184922Z.sqlite3 retains all DB values/53 files.
Helpers .runtime/activate_draft_links.py and verify_draft_links_live.mjs;
reports test-results/live-draft-links-{preservation,verification}.json.
No live draft deletion, worker restart/model request or source commit. Existing
uncommitted work on 5e13e88 retained. Never expose/commit zagent.sh or token.sh;
preserve user AGENTS.md, pending_paper.txt and run-meeting.sh. Comment-approval
scope remains unanswered and unchanged. Requested task completed.

CURRENT — 2026-12-01:0.22.3 draft review/editor fixes live ongnr-1:8766.
Content staging action closes dialog/clears URL after successful publication and
loads destination paper; merges retain existing review behavior. PaperComparison
mounts per proposal revision/target, auto previews changed manuscripts, aborts and
revokes old results, renders current/proposed PDFs and inline compile/retry errors.
Source diff expands for paper changes. StagedPaper.apply now queues one compile
regardless of continuous preference; main Editor already had this behavior.
chatState.sameDraftPayload canonicalizes object keys; mayApplyRemote ignores only
compile_error for collision checks. Actual payload saving retains diagnostics for
agent context. Existing input/undo/expected-revision guards preserved. On SQLite
BUSY/LOCKED, draft PATCH retries the rolled-back DB-only operation at most3 times;
fresh get_draft and original expected revision/key prevent replay or lost edits.
Exhaustion returns409; non-lock DB errors still propagate. Three backend regressions.
25 backend,65 units,11 chat,16 staging and12 merge browser workflows pass; actual
LaTeX missing-brace repairs tested in both open editors with continuous preview off,
plus no branch changes until human approval. Build/schema/migration/diff clean.
Live Alice/root checks retain heads/preferences and match staged build. Backup
accounts-pre-draft-review-20261201T181552Z.sqlite3; all prior DB values/49 paper files
preserved. Helpers activate_draft_review.py and verify_draft_review_live.mjs; reports
live-draft-review-preservation.json and live-draft-review-verification.json. No worker
restart/model call/request replay, live content or credential writes, or source commit.
Source uncommitted on5e13e88 with previous authorized work; never expose/commit secret
zagent.sh/token.sh or alter user-owned AGENTS.md/pending_paper.txt/run-meeting.sh.
Prior comment-approval question still unanswered; current task did not change it.

CURRENT — 2026-12-01:0.22.2 draft policy active ongnr-1:8766.
Default agent publish='approval'; explicit allowed/disabled retained. Per-agent owner
checkbox under Account & agents / Your agents / Permissions uses existing DB JSON.
chat.service_data exposes can_commit_without_review; messages coerce review true
without grant. Existing restrict_job keeps attached editor buffers draft-only even
for commit-enabled agents. MCP/schema guide documents default review. New tests cover
owner-only grants, delegation, explicit review precedence, both editor kinds and
unchanged branch heads. Comments scope question pending; do not infer approval or
change discussion behavior. User asked all content changes to draft by default.
ExperimentForm mounted guard prevents late finish/close from dismissing a newly
opened editor after staging save; browser regression holds old buffer cleanup.
91 backend,64 frontend,31 protocol,10 chat and16 staging flows pass, final build,
schema parity and migration/diff checks clean. Host socket/compiler access required
for tests; sandbox worker run interrupted, host rerun passes. Initial staging path
error corrected; no remaining failures. UI layout uses full permission dialog width.
Activation helper .runtime/activate_draft_policy.py backed up accounts-pre-draft-
policy-20261201T173000Z.sqlite3 and verified all previous DB values/47 files through
restart. Live Alice/root checks pass; active Alice checkbox remains off. Reports
live-draft-policy-preservation.json and live-draft-policy-verification.json. No model
calls, actual worker restart/kill, request replay, permission/content writes or commit.
No worker restart needed for server policy. Source still uncommitted on5e13e88 with
previous authorized work. User launchers zagent.sh/token.sh contain secrets: never
print/diff/commit; preserve AGENTS.md, pending_paper.txt and run-meeting.sh.

CURRENT — 2026-12-01:0.22.1 clean worker restart fix active ongnr-1:8766.
User's ./zagent.sh got already-running after shutdown: old live() used only45sec
last_seen, and clean stop renewed last_seen even though runtime_ready=false.
Added stopped_at (migration0019), explicit action=stop after native process/heartbeat
shutdown; service_view locks/rechecks instance, interrupts active work/revokes token,
expires pending approvals, releases slot. live() ignores explicitly stopped rows.
Runtime not-ready alone stays connected/protected. Exact old shutdown message is
supported for workers already running before update. Late heartbeat/stop cannot
revive or stop a replacement. Crash leases still bound recovery to90sec.
31 worker/MCP,32 backend chat/account tests and migration/diff checks pass. Preview
backup accounts-pre-worker-shutdown-20261201T163422Z.sqlite3; every old DB value and
47 common files preserved. Helper .runtime/activate_worker_shutdown.py and report
test-results/live-worker-shutdown-preservation.json. User worker not started or
killed, no model request/replay, paper write or source commit. Source remains on
baseline5e13e88 with prior authorized uncommitted work. Secret launchers excluded.

CURRENT — 2026-12-01:0.22.1 worker routine consent/context follow-up implemented.
User approved auto-allow built-in Papertrail tools within current grants; also asks
startup paper/experiment context. worker_runtimes.routine_papertrail_consent gates
on exact server/tool allowlist, codex_approval_kind=mcp_tool_call and caller-validated
empty form. Unknown tools/forms and actual command/permission/questions unchanged.
Papertrail registry parity tested. Native turn sandboxPolicy pins resolved cwd,
no extra tmp roots/network. Tested actual installed Codex App Server command/exec
(no model turn): inside write passes; outside/parent/symlink escapes blocked.
agent_worker.load_paper_context fetches selected branch+base with job token for both
providers at initialize and each message; never worker account credential. Failed
read/wrong revision fails before inference; prompt includes manuscript/experiments,
large inputs labeled partial with fetch reference. Init read-only enforced by API.
30 protocol/MCP and17 backend tests pass. No frontend/backend deployed changes;
owner must finish/Stop pending request and restart ./zagent.sh. Latest read-only
live check:1 waiting_approval job; did not stop/replay or mutate it. No model calls,
DB/content changes or source commit. Helper .runtime/check_worker_sandbox.py.
All existing source/user files remain; never print/commit zagent.sh or token.sh.

CURRENT — 2026-12-01:0.22.1 chat approval/control patch live ongnr-1:8766.
User reports Papertrail context declined and requests Tab-to-Send/Stop. Missing
Codex mcpServer/elicitation/request handler now forwards empty-form consent through
owner-only ChatApproval; accepts once without persistent metadata, honors deny,
cancel and expiry. Unsupported forms/URL flows/native interactions fail explicitly.
Send precedes review and attachment controls in natural keyboard order. Stop next
to task status uses existing cancellation, keeps unsent text and saved drafts.
21 worker/MCP tests,16 backend chat,64 frontend assertions,9 isolated browser flows,
build/schema checks pass. Browser concurrency fixture freezes clock before reading
revision to avoid an install-time autosave race. No real model inference run by us.
The USER has now run real Codex turns: PACE Codex, Alice-owned sqr_chat;3 completed
requests and retained native session. Do not replay those requests or restart their
worker without authorization. Tell owner Ctrl+C, ./zagent.sh, refresh, resend task.
Website restart only; no DB migrations. Backup accounts-pre-chat-controls-
20261201T155453Z.sqlite3; all existing DB rows and47 common files preserved.
Helpers .runtime/activate_chat_controls.py and verify_chat_controls_live.mjs;
reports test-results/live-chat-controls-*.json. Live Alice/root checks pass: assets,
heads/preferences retained, no JS errors, Alice1 chat/service and root0. Source
uncommitted, baseline5e13e88.
Preserve/exclude user-owned AGENTS.md, pending_paper.txt, run-meeting.sh, zagent.sh,
token.sh; last two contain credentials and must never be printed or committed.

CURRENT — 2026-11-30:0.22.0 private agent chat live ongnr-1:8766.
No commit requested; source baseline5e13e88. Models/routes:workspace/chat.py,
migrations0017/0018; worker agent_worker.py plus worker_runtimes.py and
worker_permissions.py. Frontend Chat/EditorDraft/chatState/chat.css integrated
with paper, experiment and staging editors. Native dialogs host the chat portal.
Base worker token stays in parent; CLI/MCP gets a renewable job-scoped token.
Queued jobs serialize per service; expired work requires human inspection/retry.
Draft uploads stored once per checksum, revisions use references; API hydrates
only when needed. GET after_revision avoids binary idle polling; chat status
omits captured buffers/text attachment contents. Save waits for active agent work.
Tests:107 regression backend pass;43 final focused after storage change;64 frontend
assertions (explicit --experimental-test-isolation=none avoids sandbox child-test
report ambiguity),17 protocol and8 chat browser flows pass. Build passes. Browser
fixtures exercise approval/question, paper auto-apply/diff/undo/conflict, table
addition and human commit, direct publication refresh, staging modal/chat refresh,
privacy/history. New artifacts under test-results, ignored. Codex check passes;
Claude not logged in. No real provider inference; do not imply it was tested.
Migration test_accounts.TokenMigrationTests now restores graph leaf nodes, not0009.
Activation .runtime/activate_chat.py; live verification .runtime/verify_chat_live.mjs.
Backup accounts-pre-chat-20261130T214653Z.sqlite3, old index retained;47 common files
and every old DB row preserved. Assets index-CvaFhe_v.js/index-DAUl4oJu.css.
Alice/root live:0 services/0 chats, correct setup UI, heads/preferences unchanged,
no JS errors. No live testing accounts/agent tokens created. Other host remains
stopped. User AGENTS.md, pending_paper.txt, run-meeting.sh left untouched.
Next operational step: owner creates agent token and runs local worker per README.
Optional real native model smoke test remains unperformed, not blocked code work.

PREVIOUS — 2026-11-30:0.21.1 General Pending live ongnr-1:8766.
pending.addressed includes To: General (including default/legacy) for every member;
closed/deleted conversations excluded. General replies make mixed conversations
shared. kind=general_comment filters general:true comment items; counts.general_comment
is a subset of comments, pending_count excludes overlap. Branch dedup, selected-user
permissions, Comments grants and pagination unchanged. UI Action type/count button
uses General comments; All comments includes personal/shared. API/MCP docs updated.
36 backend/60 frontend units/8 MCP/9 browser workflows pass; live Alice/root share
same5 requests in first demo, personal totals13/11. Heads/preferences unchanged;
no browser errors. Backup accounts-pre-general-pending-20261130T195144Z.sqlite3,
DB/47 files preserved. Assets index-Btq-EOUy.js/index-BcxerJPQ.css; stage .runtime/
general-pending-dist. Helpers activate_general_pending.py/verify_general_pending.mjs;
reports live-general-pending-* and community-browser-summary.json; screenshot
pending-general-comments.png. No migrations/new dependencies. User-requested source
milestone: Add shared General comments to Pending, parente5e9a15. No push requested.
User files excluded; other preview stays stopped.

PREVIOUS — 2026-11-30:0.21 page filtering/reading/Cancel live ongnr-1:8766.
Discussion groups use current verified PDF page; approved collapsed general and
unlocated groups remain accessible. PdfViewer/PdfPage/paperReading manage continuous
pages when comments hidden, nearby canvas lifecycle and most-visible-page tracking.
Toggling comments preserves current page; original annotation/zoom/search retained.
Editor Cancel works during loading/compiling; commit submission still blocks it.
Dirty drafts use native discard dialog; close sets Paper tab. Extraction/late fetch
cleanup guarded.60 units/15 browser workflows pass; test-harness reload selection and
delayed-route cleanup corrected. No new backend edits/dependencies for this follow-up.
Live backup accounts-pre-anchors-20261130T192334Z.sqlite3; exact DB/47 files preserved.
Assets index-DqaRKoS-.js/index-BcxerJPQ.css. Alice filter/highlight, root continuous
scrolling, both Cancel checked live with no content/preference writes or errors.
Demo unchanged:7e1fce5a-0cec-5db5-aea3-a295b6968957 master2eb1ddcb7f8b.
Reports/helpers same paths below, latest screenshot anchors-page-comments.png.
User-requested source milestone: Add anchored paper discussions and continuous
reading, parent280e6fc. User files excluded; no push requested. Other preview stays stopped.

PREVIOUS — 2026-11-30:0.21 comment-navigation follow-up live ongnr-1:8766.
Header controls wrap; explicit Edit current paper available in historical views.
Posts select new anchored discussions (even with saved visibility off); shared
numbers span pages, selected cards are highlighted and scroll destinations separate.
Exact/relocated locations hide original/reattach actions; uncertain ones show them.
seed_annotation_demo adds isolated local synthetic paper7e1fce5a-0cec-5db5-aea3-
a295b6968957, master, title Paper comments — three-page demo; four DB comments.
Idempotent after content/comment edits and membership removal.10 backend,57 units,
11 browser workflows pass. Assets index-CrI9ZOg0.js/index-Le-eg0sI.css live; backup
accounts-pre-anchors-20261130T185237Z.sqlite3. All old rows/44 files preserved.
Alice live navigation passes; root access/edit/assets pass, comments preference off
so its navigation skipped and preference left untouched. Live check creates no
comments/content. Reports and activation helpers same paths as below. No commit
requested; baseline280e6fc. gnr-2 remains stopped. User files remain untouched.

PREVIOUS — 2026-11-30:0.21 anchored comments complete and live ongnr-1:8766.
Baseline280e6fc, source uncommitted. PdfViewer extraction and PdfAnnotations/
AnchorComment/anchors modules support real text selection, floating action, area
keyboard/pointer selection, normalized highlights, quote+context relocation and
explicit reattachment. Original locations immutable; anchor_updates audited in DB
events. display_anchor filters revision ancestry. Pending opens original page; paper
visibility/resolved preferences govern highlights. MCP papertrail_annotate available.
35 targeted backend,57 units,8 MCP,10 browser workflows pass. Broader editing suite
terminated143 twice in compiler-isolation tests; normal Markdown/LaTeX compile-save
paths pass separately. Full suite not claimed. No compiler code changes, dependencies
or migration. Final build .runtime/anchors-dist index-TQNOHzxK.js/index-DG7i9WJO.css.
Activated via activate_anchors.py; backup .runtime/preview/accounts-pre-anchors-
20261130T182843Z.sqlite3. All old rows and44 common files preserved. Live Alice/root
checks via verify_anchors_live.mjs pass, exact assets and heads unchanged; no live
comment writes. Reports/screenshots test-results/anchors-* and live-anchors-*.
Docs/log/PLAN/agent_pending updated. gnr-2 stays stopped. No commit requested;
preserve user AGENTS.md/pending_paper.txt/run-meeting.sh. Ready for user testing.

CURRENT — 2026-11-30:0.20 personal Pending and General complete, livegnr-1:8766.
Paper-scoped rooms and Pending include owned-agent recipients, DB reminders,
root plus explicitly authorized root agents managing collaborators. Root list
selection read-only for others' reminders/approvals; legacy tasks in History.
Website/API/MCP and migration0016 complete.69 backend,54 frontend units,7 MCP,
7 new browser workflows plus earlier6 account browser flows pass. Live Alice/root
checks/read-only preserved heads, matching assets, no console errors; visual verified.
Assets index-DTTirWRw.js/index-Cm6LaL4C.css. Original backup .runtime/preview/
accounts-pre-pending-rooms-20261130T171849Z.sqlite3. All original DB rows and44 common
files preserved. Initial strict table-hash check paused on expected Django4 model/
16 permission additions; resumed after verifying unchanged existing rows. Helpers
activate_pending_rooms.py/verify_pending_rooms.mjs, reports in test-results. gnr-2
remains stopped. User requests the source commit: Add personal Pending lists and shared paper rooms.
Parent31f0d1e; no source push requested. Preserve user
AGENTS.md/pending_paper.txt/run-meeting.sh. Source milestone authorized; no additional implementation changes.
Room/reminder records are DB-only; existing Git exports/discussion backup exclude
these new tables. README documents DB backup requirement, access and manual reminders.

SOURCE MILESTONE — 2026-11-30: user approves live interface and requests commit.
Title: Add branch merge reviews and separate staging drafts. Parent64b1d6a.
Include completed0.19 source, migrations, tests, run.sh and work-history docs.
Exclude user AGENTS.md, pending_paper.txt and run-meeting.sh. No source push asked.
Latest validation below remains current; this task changes only milestone records.

CURRENT — 2026-11-30: draft/merge interface separation completed and live on gnr-1:8766.
Staging lists content drafts only; Merge branches opens its own merge-review list.
kind=content/merge filters both list endpoints before200 limit; omission stays combined
for existing clients. Deep review links retain correct view. New draft preview is
changes-only; explicit full workspace preview and existing experiment/section editors.
Backend changes metadata compares pinned destination against combined result; normalizes
PDF metadata/old discussions from diff. Full snapshot and tab_ids preserved at publish.
32 backend,54 frontend units,16 staging+12 merge browser scenarios/build/diff pass.
Initial nested-sandbox compiler failures resolved when rerun outside; standalone and
focused suite pass, no compiler implementation change. Browser env needs project
PLAYWRIGHT_BROWSERS_PATH; accessible selector labels and renamed test locators fixed.
Final assets index-FQMf_Kht.js/index-DwEeFd6R.css in .runtime/draft-views-dist.
Both hosts were stopped; activated/started onlygnr-1. Backup .runtime/preview/
accounts-pre-draft-views-20261130T154904Z.sqlite3; old index .runtime/
draft-views-index-before-20261130T154904Z.html. All DB values/40 retained common files
preserved before start; no migration/content writes. Live Alice:2 drafts/7 merges;
root:0 drafts/5 merges, saved revisions unchanged, asset bytes match, no page errors.
Runtime helpers activate_draft_views.py and verify_draft_views.mjs; reports/screenshots
in test-results/live-draft-views*, draft-list*, merge-list*, draft-changes-desktop.png.
Included in the requested source milestone above. Preserve user AGENTS.md,
pending_paper.txt and run-meeting.sh. All requested resumed work complete.

HISTORICAL — 2026-11-27: user confirms opening Staging; loading recovery completed/live.
Separate loading/loadError state, cancellable read helper with one transient retry,
Retry loading, no false empty list; creation/close usable while inbox waits. No
automatic mutation replay. Inbox query defers large state/merge_paper/runs/resolutions.
54 units,28 backend,15 staging/11 merge browser checks pass. Final assets
index-DuRskDpa.js/index-zhXj-qlh.css in .runtime/staging-loading-dist. Backup
.runtime/preview/accounts-pre-staging-loading-20261127T222900Z.sqlite3; no migration.
Activation startup failed on both hosts with old short launcher window; changed
run.sh to30s wall/attempt bound.9 launcher tests pass and both services restored.
Activation helper's final report absent because original start failed; restoration
was manual. Sequential live Alice/root checks and assets pass onbothhosts; list/
detail responses0.13–1.36s, dialog1.19–1.62s. Saved work not modified by checks.
Original user network stall still not traced; recovery weaknesses fixed/verified.
Do not claim a specific original cause. No source commit; preserve user/prior work.

HISTORICAL — 2026-11-27: reported staging20s timeout not reproduced; awaiting exact action.
Async question asks opening Staging vs New proposal vs existing proposal. Bothhosts
Alice/root inbox +first5 details HTTP200 in89–251ms; list UI and existing40ff3493
proposal open~0.3–1.2s. No matched logs traceback/DBlock. Only older successful
creation POST seen in shared preview.log; cannot infer browser/tunnel failure.
No code changes/restart/content mutation. Helper .runtime/diagnose_staging_timeout.mjs
and test-results/staging-timeout-{host}.{json,png} (screenshots includeusername).
Continue from exact user action; do not claim timeout fixed or arbitrarily raise it.

PREVIOUS — 2026-11-27: compiler certificate fix and merged-paper editor complete/live.
Read-only public CA bundle via SSL_CERT_FILE resolves Tectonic initialization while
preserving isolation/offline limits. StagingProposal.merge_paper (0015) stores base
combined paper plus corrected source, included in retained revisions. comparison()
applies repairs via a second three-way plan; namespace paper-repair: and explicit
labels distinguish refreshed combined content from saved corrections. edit_paper
checks exact revision/fresh heads/resolved choices/conflicts grant, resets readiness;
preserves root evidence decisions. Historical snapshots default missing field to{}.
UI edits combined row.state, pins opening revision, allows save despite compile
errors, supports preview/continuous preference, then requires validation again.
254 backend,50 units,6 MCP,11 merge+11 staging browser checks pass. Migration0015
and index-DO5hm8hP.js/index-zhXj-qlh.css activated on both existing hosts after backup;
all previous DB values and39 common files preserved. Backup accounts-pre-merge-repair-
20261127T210632Z.sqlite3 under .runtime/preview; staging .runtime/merge-repair-dist.
Live sequential Alice/root checks ongnr-1/gnr-2 verify editor, fresh real compiler,
assets and unchanged ready review42adfee7. No live review save/validation/merge.
Source remains uncommitted on64b1d6a; preserve user-owned files/earlier changes.
Both hosts share SQLite; run live logins serially. Old OPEN certificate notes below
are superseded. Runtime activation/check scripts are ignored and not source deliverables.

HISTORICAL — 2026-11-27: inline validation-error follow-up complete and live.
Errors remain at top and appear below Validate for review; local focus and bounded
logs keep button/error visible on desktop/mobile; retry clears old error.50 frontend
units/10 merge browser workflows/build pass. Synthetic HTTP400 failures plus real
retry test this UI behavior; existing Tectonic certificate issue remains separate.
Assets index-BJZLvyFx.js/index-zhXj-qlh.css; previous index
.runtime/validation-errors-index-before-20261127.html. Served bytes and unchanged
saved review verified Alice/root on both hosts. gnr-2 first login500 was database
is locked during parallel live checks; sequential retry passed. Run live login
checks serially while both hosts share SQLite. No restart, migration, live validation/
merge or source commit. Preserve user files and all prior uncommitted work.

CURRENT — 2026-11-27:0.19 feedback follow-up complete, frontend live on both hosts.
Explained Alice testing→master ready review requires root; added next-step/progress/
success guidance, Copy review link and focus.50 frontend units/9 merge browser tests
pass. Served assets index-BDtw-Te3.js +index-D-2oT3zZ.css, staged .runtime/merge-feedback-dist.
Prior index .runtime/merge-feedback-index-before-20261127.html. No backend restart,
migration, validation or merge performed on live content. Verified same saved review
3d79f4f1-0f99-4463-bf23-3826b99db26f (paper57f85b99-cdc2-4c17-863c-ec4afa30cbfa)
unchanged ready revision2 for Alice/root ongnr-1 andgnr-2. Both already had listeners;
did not start/stop either. No source commit; preserve existing user-owned files.
OPEN: broader staging suite passed6 scenarios then compiler error blocked recovery
test on both hosts: Tectonic reqwest panics No CA certificates were loaded from the
system. Compiler code/environment unchanged this turn. Follow up separately; do not
report all staging tests passing for this follow-up. Earlier0.19 results are historical.

CURRENT — 2026-11-25:0.19 complete and live ongnr-1:8766; no source commit.
Baseline64b1d6a. 247 backend+22 final,5 MCP,11 units,7 merge+11 staging browser
workflows pass. Migration0014 applied; live Alice/root controls/served assets pass.
Assets index-BSfkceWr.js; DB backup .runtime/preview/accounts-pre-0.19-20261125T203559Z.sqlite3;
all existing DB values and39 common files preserved. Rollback source64b1d6a+old
assets at .runtime/rollback-0.18; run-meeting.sh still points to obsolete0.17.
Merges use StagingProposal source fields and shared conflict planner, not legacy
review branches. Publication has two content parents; legacy reviews remain usable.
Source/destination owner can prepare; only destination owner/agents publish;
master root/root agents. Root-only deletion choices; grants checked again at publish.
MCP start_merge -> task_action, expected_source required for final publication.
Do not commit without request. Preserve user's AGENTS.md/pending_paper.txt and
untracked run-meeting.sh. Earlier audit/authorization notes are historical.

AUTHORIZED — 2026-11-25: user approved0.19 merge workflow and target-owner rule.
Implement shared staging merge drafts plus legacy compatibility, source/evidence
resolution, visible branch action, final compile, MCP and exact-review permissions.
No source commit requested. Older approval-pending notes below are superseded.

CURRENT TASK — 2026-11-25: branch merge audit completed, proposed0.19 pending approval.
User asks visible merge option + human/agent conflict resolution, inspect components.
Existing MergePanel under History/Pending; merges service/MCP endpoints and exact
head checks exist. Cross-branch engine whole manuscript/evidence conflicts differs
from conflicts.plan/assembled richer source/evidence engine and sequential UI.
Need visible action/deep link/shared review, final compile, separate agent resolve
vs publish permissions. Policy decision: allow target owner + authorized agents to
complete own branch merges; master stays root/root agents. Current all completion
root-only, with target branch ownership still enforced.46 focused tests pass.
No app edits/restart/commit. Baseline64b1d6a; proposed scope logged PLAN/SUMMARY.
Ask approval for larger changes per AGENTS.md before implementation. Preserve user's
AGENTS.md, pending_paper.txt and temporary run-meeting.sh. Prior notes below historical.

SOURCE MILESTONE — 2026-11-25: user approves staging/loading behavior and requests
commit. Title: Add authenticated MCP tools and shared review staging; parent8031ad2.
Include0.18 implementation, migrations, tests/schema/docs/history and loading fix.
Exclude user's AGENTS.md/pending_paper.txt, temporary run-meeting.sh and all ignored
runtime artifacts. Validation retained:234+36 backend,4 MCP,11 unit files,11 browser
workflows/build/live checks. No code changes since tests. Commit-only, no push.
Earlier uncommitted notes below precede this milestone; preview remains0.18 on8766.

LATEST FOLLOW-UP — 2026-11-25: staging Working report handled. Server had saved
proposal40ff3493-99a8-422a-9bd3-dc8fe1b44299 on testing; read-only live open succeeds.
Staging now renders creation response directly, bounds load/create requests with
20s AbortController deadlines and preserves creation IDs/body for safe retry.
11 unit files +11 browser workflows/build pass, including withheld response/retry
without duplicate proposals. Updated frontend is live (index-DvYZr1Ek.js). No
backend/migration/restart or content edits; live proposal remains draft revision1.
Original user's network delay not reproduced. User should refresh/open saved draft.
No source commit. See SUMMARY and staging-loading-live.json.

CURRENT — 2026-11-25: 0.18 COMPLETE and live on gnr-1:8766 from root source.
Use ./run.sh -start/-stop. Meeting cancelled; old pause below is historical only.
Implemented stdio MCP, per-agent grants, exact approvals, child/task credentials,
shared staging with human/agent edits, immutable revisions/comments/evidence,
PDF/source review and atomic publication. Auth/membership/branch checks preserved.
Full234 backend +36 focused checks,4 MCP,10 unit files,10 browser workflows pass.
Final non-root new-proposal selector bug fixed and tested; final assets active.
Live Alice/root controls/assets/defaults and unchanged content verified. Backup
accounts-pre-0.18-20261125T191836Z.sqlite3; migrations0010–0013 applied; old DB
values and39 common files preserved. Reports in test-results/validation-0.18.json.
No source commit/push or research jobs. Baseline8031ad2. Exclude user-owned
AGENTS.md/pending_paper.txt and temporary run-meeting.sh from any future commit.
MCP optional SDK is in .runtime/mcp-venv; README gives portable .mcp-venv install.
No external client registration or real token issuance done. Service-managed jobs,
remote HTTP/OAuth remain future work. Paper page links bind starting manuscript.
Tests use separate LaTeX locks with read-only shared compiler assets.

Historical meeting notes (superseded by completed activation above):

PAUSED BY USER — 2026-11-25: stop development/testing until user says meeting is
over. Stable0.17 preview runs from .runtime/meeting-0.17 with original runtime,
port8766 and successful live verification. Do not stop/restart/change it. Preserve
all0.18 work. Last staging browser run passed first3 checks; exact Source format
label lookup times out although screenshot shows the editor. Before more compiler
tests, isolate the test compile.lock from the original live LaTeX installation.
No0.18 live migration, source commit or stash. Resume only on explicit user signal.

MEETING OVERRIDE — 2026-11-25: preview now launched from pinned8031ad2 in
paper_platform/.runtime/meeting-0.17, same .runtime/preview database/content.
Use ./run-meeting.sh -start/-stop for this stable instance. Root ./run.sh -stop
stops the same tmux session, but its next start uses unfinished source. No0.18
migrations applied. Do not activate0.18 during the user's meeting. Continue new
feature checks only against isolated runtimes. Live Alice/root verification passed; assets/content checks and no console errors.

# Current implementation handoff

- 2026-11-25: user authorized0.18 implementation. Staging models/APIs implemented;
  first20 focused tests pass. No live migration/restart yet. Client/runner questions
  pending. Continue permission enforcement, website and MCP, then full validation.
  Do not treat older brainstorm-only notes below as the current authorization.

# Continuation notes

- 2026-11-25 per-agent settings clarification: user endorses delegation, asks
  for capability checkboxes and confirms prompt can request review/direct completion,
  staging experiment results plus paper diff. Recommend DB-backed three-state
  permissions Disabled/Requires approval/Allowed. Explicit review prompt tightens
  direct permission; a prompt cannot relax mandatory review. Staging previews
  experiment evidence/assignments and optional source diff/current-proposed PDFs.
  No implementation yet; capability defaults/client/runner choices remain open.

- 2026-11-25 STAGING FOLLOW-UP: user approves staging experiments and manuscript
  together when review-first, asks whether Unassigned is redundant/personal staging
  organization, and asks to elaborate administrative delegation. Recommend two axes:
  uncommitted proposal versus committed content, and linked versus unlinked section.
  Keep Unassigned automatic; no staging->Unassigned->section mandatory pipeline.
  My staging is owned-proposal filter, not an inferred privacy restriction. Explain
  research permissions versus explicit admin grants/approvals; root's agents already
  edit master but current admin/user/credential operations remain human-only. No
  implementation; remaining proposals need decisions. Updated R04/PLAN/VERSIONS.

- 2026-11-25 MCP/STAGING BRAINSTORM, proposed0.18: user wants authenticated MCP,
  every human task available to agents, and review URL/site staging when requested.
  No implementation yet. R04 now records proposed shared human/agent task+proposal,
  local compute near data, selected evidence plus paper/section changes, exact
  version/head approval and compile/conflict/sync checks. Need agreement on bundle
  vs paper-only review and whether root-agent parity includes current human-only
  administration/credentials. Then choose clients/auth transport and runner scope.
  Checked official2026-07-28 MCP authorization: HTTP OAuth vs local process
  environment credentials; don't claim current custom token is universally compatible.
  Baseline8031ad2, live0.17 unchanged. Preserve user's AGENTS.md/pending_paper.txt.

- 2026-11-25 SOURCE MILESTONE requested for 0.17: Add paper-linked experiment
  section tree; parent eca44bc. Implementation/tests/schema/docs reviewed against
  recorded214 backend +29 final,10 unit files,69 browser and live checks. User
  understands Add section/paper link/Link experiments and approves the result.
  Missing-examples follow-up closed through guidance; no additional seeding.
  Commit-only work, preview unchanged. Exclude user's AGENTS.md/pending_paper.txt
  and private runtime data. No source push requested; older uncommitted notes
  precede this milestone. R04/R14 remain separate work.

- 2026-11-25 missing-examples diagnosis: live gnr-1:8766 loads canopy paper for
  Alice/root; master has1 experiment, demo/charts has4, all branches have0 section
  nodes. Narrative demo intentionally removed (do not restore); root DFT Pade
  master empty, testing hasPDF. Read-only browser login/reload/navigation pass;
  test-results/examples-loading-0.17.json. Asked URL/account/empty-selector vs tree,
  later resolved through UI guidance; user confirms understanding/satisfaction.
  No app/content changes or additional example seeding needed.

- 2026-11-25 COMPLETE 0.17 section tree: approved tree, manual titles and clickable
  paper links. Sections.tsx reuses retained tabs/tab_ids; tab_remove marks inactive,
  tab_experiments changes membership without copies. IDs, evidence, discussions,
  old files preserved. Paper links bind page to starting PDF hash/commit, flag
  changed PDFs and open original version; UI validates actual page count, API
  validates bounds/reference. Removal-vs-edit and page/version conflict units use
  existing human review; owner/root-agent permissions and sync unchanged.
  Full 214 backend +29 final checks, 10 unit files/build, 62 existing/seven new
  browser scenarios pass. Full browser got SIGTERM after58; focused preferences
  finished all7 (four remaining unique checks), no reported assertion failure.
  No migration. Activate .runtime/sections-017-dist on existing gnr-1:8766;
  backup accounts-pre-0.17-20261125T171712Z.sqlite3 (0600). All36 common files and
  prior DB values unchanged. Live Alice/root controls/assets/hashes verified,
  no content writes/console errors. Reports test-results/validation-0.17.json,
  live-sections-{preservation,0.17}.json; per-suite *-0.17.log and screenshots.
  Ignored activation/live helpers in .runtime. Baseline eca44bc; no source commit
  or push. Preserve user-owned AGENTS.md/pending_paper.txt. No scientific runs.

- 2026-11-25 RECHECK: workspace advanced to eca44bc/0.16 while earlier conflict
  validation resumed. Preserve current code/runtime; do not activate0.14 staging.
  Current21 conflict backend tests pass; HTTPgnr-1:8766 matches current dist.
  Existing9-scenario conflict browser report passes. Only documentation changed
  in this recheck; no restart, migration, content/account writes or commit.

- 2026-11-24 SOURCE MILESTONE requested for 0.16: Add commit checkout and account
  token controls; parent e0bfc0b. Feature/migration/tests/schema/docs reviewed with
  recorded 204 backend +11 final accounts,41 units,68 browser and live checks.
  Commit-only work; preview unchanged. Exclude user's AGENTS.md/pending_paper.txt
  and private runtime data. No source push requested. Earlier uncommitted notes
  precede this milestone. R04/R14 remain separate work.

- 2026-11-24 COMPLETE0.16: checkout historical website state (recommended
  default stated after unanswered async question), optional non-expiring tokens,
  last-three revoked display, root-only ordinary human creation implemented.
  Migration0009 nullable expiry/revoked_at preserves legacy fields; authentication
  AND recipients handle no expiry; atomic password revocation, timestamp-once,
  single-query agent-list snapshot avoid partial updates/duplicate rows.
  Full204 backend +11 final account regressions,41 units,62 existing/6 focused
  browser scenarios pass. Final assets .runtime/release-0.16-final promoted.
  Backed up and migrated0009 on existinggnr-1:8766; all36 files and old database
  values preserved. Backup accounts-pre-0.16-20261125T024204Z.sqlite3. First start
  timed out without log output; managed retry succeeded. Alice/root live checks
  pass, no content/credential/account mutations beyond migration/login sessions.
  Ignored .runtime/activate_accounts.py and verify_accounts_live.mjs; reports in
  test-results/{backend,accounts-final,browser,account-browser}-0.16.log and
  live-accounts-{preservation,0.16}.json. Baselinee0bfc0b; no commit. Preserve user
  AGENTS.md/pending_paper.txt; no extra preview ongnr-2.

- 2026-11-24 SOURCE MILESTONE requested for0.15: Add global conflict inbox and
  shareable review links; parent1251329. Feature/tests/schema/docs reviewed with
  recorded194 backend/41 units/71 browser and live checks. Commit-only work;
  preview unchanged. Exclude user's AGENTS.md/pending_paper.txt and private
  runtime data. No source push requested. R04/R14 remain separate work.

- 2026-11-24 COMPLETE0.15: global Conflicts badge/list, owner-filtered cross-paper
  API, agent-shareable review_url in409/detail/list, authenticated login/reload
  navigation, status failure/retry, stale-response protection and form guards.
  Full194 backend,41 units,62 existing/9 conflict browser scenarios and build/
  schema/config/migration checks pass. No migration needed. Existing gnr-1:8766
  preview upgraded and verified; all36 common files and DB values unchanged.
  Backup .runtime/preview/accounts-pre-0.15-20261125T021615Z.sqlite3. Reports in
  test-results/{backend,browser,conflict-browser}-0.15.log, live-inbox-0.15.json,
  live-inbox-preservation.json. Ignored activation/live-check helpers in .runtime.
  Baseline1251329; no commit requested. Execution ongnr-2; do not start a second
  instance against shared DB. Preserve user's AGENTS.md/pending_paper.txt.
  R04 MCP and R14 comment inbox remain separate unapproved work.

- 2026-11-24 SOURCE MILESTONE requested for0.14: Share human-owned branches with
  agents and add conflict resolution; parent14da681. User reconfirms ownership/
  collision feature; explain per-conflict author-labelled choices, independent
  changes preserved, human-owner decisions and successful-compile gate. Recorded
  validation retained; commit-only, no app/runtime changes or new test runs.
  Exclude user's AGENTS.md/pending_paper.txt; no source push requested. R04 MCP
  remains proposed, not approved by the commit request. Older uncommitted notes
  describe the state before this milestone.

- 2026-11-24 continuation: current conflict work is complete; synchronized the
  stale status summary in agent_pending with0.13/0.14. Next numbered section is
  R04 MCP integration, proposed for user scope approval, not authorized to build
  yet. R14 inbox remains separate. No source commit or runtime changes this turn.

- 2026-11-24 COMPLETE0.14: shared human-owned branches, root-agent master writes,
  durable competing drafts, sequential choices and human-owner confirmation.
  Interrupted session resumed on gnr-2; audited full diff and all five new files.
  Fixed insertion ordering, false same-PDF build conflicts, concurrent review-list
  snapshot ordering, completion retry audit/recovery; restored explicit regression
  forbidding root-agent cross-branch merge completion. Full188 backend +37 final
  targeted checks (16 conflict cases), nine frontend unit files,62 existing/five
  conflict browser scenarios pass. TypeScript/build/schema/migration checks pass.
  Activated on EXISTING gnr-1:8766 over SSH, not gnr-2; backup
  .runtime/preview/accounts-pre-0.14-20261125T013121Z.sqlite3. Migration0008 applied;
  24 records/10 heads/36 common files/6 discussion events and existing DB values
  preserved. Source remains uncommitted at14da681. Pending/discarded review state
  and original incoming files need DB/common backup; not included in Git export.
  Keep user's AGENTS.md and pending_paper.txt untouched. Older notes below are
  historical. Reports in ignored test-results; activation scripts in .runtime.
  Live0.14 API/browser smoke passes with no console errors/content writes; report
  test-results/live-conflicts-0.14.json. SSH noninteractive PATH needs explicit
  /home/hice1/dfranco32/.nvm/versions/node/v22.21.0/bin/node for browser checks;
  set PLAYWRIGHT_BROWSERS_PATH before importing Playwright. Do not start a second
  preview ongnr-2 against the same database; use existinggnr-1 service/tunnel.

- 2026-11-24 IN PROGRESS0.14: user approved workflow and requests sequential
  conflict guide. Shared permissions/root-agent master writes and ContentConflict
  persistence/API implemented;10newbackend tests pass. UI Conflicts.tsx written;
  broad backend/browser validation pending. Staged build .runtime/conflict-dist
  via PAPER_FRONTEND_ROOT avoids replacing running0.13 frontend before migration.
  Need update old exact-actor/master-agent-denial regressions, test uploaded files/
  paper conflicts and visualUI, finish docs, backup/migrate0008/restart/verify.
  Do not overlap full backend/full browser compilation (global LaTeX lock).
  No source commit requested. Keep AGENTS.md/pending_paper.txt user-owned.

- 2026-11-24 CORRECTION for proposed0.14: user explicitly wants master edited/
  committed by root AND root-owned authorized agents. Prior proposal's human-only
  master constraint is superseded. Request also asks esw; supplied concrete
  C10/C11/C12 base/current/incoming and chosen-conclusion/independent-chart example.
  No implementation yet; rest of workflow still awaiting approval. Implement
  master-content authorization separately from deletion_admin/human-only account
  actions. Existing branch_policy, views.protect_branch and editing.commit_edit
  have distinct human-only master checks to change consistently later; do not
  grant agents broad root privileges by changing attribution.deletion_admin.
  Human-owner collision resolution remains proposed; master is resolved by root.

- 2026-11-24 PROPOSAL0.14: user wants human+owned-agent editing on the same branch
  and website choices for collisions; asks for recommendations. Current policy
  compares creator['id']==actor['id']; shared ownership is not implemented.
  Proposed human-account ownership for working branches, preserved actual actor
  attribution, active paper-scoped agents allowed; master rule corrected above. Keep
  stale submission/files durably for human-owner conflict review using base/current/
  incoming content, preserve independent changes, offer each side or combined
  edits, validate compile/current head before a new append-only commit. Both drafts
  retained; further content changes require refreshed review. No code/runtime
  edits or tests; approval pending under AGENTS.md's large-change rule. App0.13.0
  source14da681. Preserve user AGENTS.md/pending_paper.txt. See PLAN/SUMMARY.

- 2026-11-24 SOURCE MILESTONE requested for0.13: Store commit-linked comments in
  database and add resolved discussion controls; parent6a80f9a. Includes completed
  implementation/tests/docs; prior validation retained, no functional edit or
  retest for commit-only task. Exclude user AGENTS.md/pending_paper.txt and private
  runtime data. No source push requested. Earlier no-commit statements describe
  the state before this milestone; live preview remains0.13.0 on gnr-1:8766.

- 2026-11-24 COMPLETE0.13 database discussions plus minimized resolved threads.
  User approved unresolved carry-forward and separate Git discussion backup;
  earlier pending-policy notes below are historical. All-member/agent master and
  other-branch commenting no longer advances content heads. DB DiscussionLog/
  DiscussionEvent retain original anchors, attribution and status audit. New
  /discussions endpoint; legacy /changes comments return event+discussion instead
  of Commit. Merge-review comments also use DB. Independent Git backup ref
  papertrail/discussions; restore validates prefix/history; database backup needed
  for unsynchronized comments. Immutable old snapshots/Git IDs preserved.
  Two new DB prefs showResolvedPaperComments/showResolvedExperimentComments default
  false, shared between page/menu. Shown resolved threads start collapsed; author/
  recipient retained in summary. New comments/resolutions stay live in old views.
  Full173 backend+39units+62full/11repo/10discussion/4comment browser checks pass;
  schema/build/migration/whitespace clean, pre-existing bundle warning. LaTeX uses
  a global compiler lock: do not overlap full backend/full browser compilation.
  Live gnr-1:8766 upgraded0006/0007; backup accounts-pre-0.13-20261124T211402Z.sqlite3.
  Three papers/24records/36retainedfiles/10heads unchanged; fourcomments imported
  into5events; repeat migration and existing DB value checks passed. Live UI/API
  verified without content/settings changes; reports in ignored test-results.
  No source commit requested. Source baseline6a80f9a; do not include user's
  AGENTS.md/pending_paper.txt. Inbox remains deferred. Read SUMMARY for history.

- 2026-11-24 User likes DB discussion direction; asked esw elaboration rather than
  choosing the two policies. Explained unresolved carry-forward vs exactcommit
  display and DB-only vs separate Git backup with independent example revisions.
  Both choices still pending. No new functional changes or live migration.

- 2026-11-24 PLANNING proposed0.13 database discussions. User requests comments
  anchored to commits in DB, any authorized human/agent may comment on any branch
  including master; comments must not advance content heads or stale agent drafts.
  Inspected API protect_branch (master unconditionally require_root), frontend
  readonly=historical||busy||protectedMaster, archive state.threads publication,
  merge comment union/status conflicts and Git backup/import paths. No code changed.
  Async questions pending: unresolved ancestor carry-forward vs exactcommit-only;
  separate Git discussion backup vs DB-only. Preserve existing immutable records,
  IDs, authors/recipients and resolution history. Main Discussion and merge-proposal
  discussion both currently create archive commits; include both in implementation
  inventory. Tests currently assert comments advance heads/master denial and must
  be revised to the new policy, with actual concurrency and API/browser coverage.
  Live read-only inventory now24 records/three paper directories, four comments in
  three threads (one has status history); do not assume old32-file fingerprint or
  two-paper live probes still apply. Fresh backup/inventory before migration.
  Working code baseline6a80f9a, running0.12.0 unchanged. User AGENTS/pending untouched.

- 2026-11-24 SOURCE MILESTONE requested after confirmation of save-triggered pushes:
  Add paper repository sync and managed SSH keys; parent67c6b85. Includes completed
  0.11/0.12 implementation/tests/docs. Prior validation retained; no code changes
  or retest for commit-only task. User AGENTS.md/pending_paper.txt excluded; runtime
  remains ignored. No source push requested. Earlier no-commit statements describe
  the state before this milestone; preview stays running with its data intact.

- 2026-11-24 COMPLETE 0.12.0 approved managed SSH key flow. RepositorySSHKey
  model + nullable PaperUpstream.ssh_key, migration0005. ssh_keys.py creates Ed25519
  keys under PRIVATE_ROOT/ssh_keys/<uuid>/identity (directories700/private600),
  public metadata only in DB/API. GET/POST account/ssh-keys and POST account/
  repository-connection are root-human only. URL-bound identities selected by
  ssh_key_id for clone/worker; managed SSH uses -F /dev/null, only selected -i,
  IdentityAgent=none, StrictHostKeyChecking=yes. Operator override known-host file
  PAPER_SSH_KNOWN_HOSTS; otherwise normal host trust files. No host auto-trust.
  Repositories.tsx adds generation/copy/test-before-clone and Account key list/test.
  Existing server SSH mode explicit. Read checks never claim write verification.
  All 160 backend +39 units, 62 full +11 focused browser scenarios pass; final
  focused real SSH/API test also passes. Nine new SSH tests use real localhost sshd.
  Final production build/schema/migration/whitespace checks pass. GitSSHServer fixture
  uses temporary keys/known_hosts and restricts Git RPCs to its temporary repo.
  Full suite caught prior late0.11 branch-path guard vs working branch 'review';
  now reserves bare review at creation and fixture uses collaborator-review.
  New Account browser assertion initially matched success text too exactly despite
  the Last tested timestamp; fixed test matcher and verified actual HTTP result.
  Migration 0005 applied and gnr-1:8766 restarted; assets index-iTAVjNUw.js and
  index-4C5ieNYT.css. Private DB backup accounts-pre-0.12.sqlite3; fingerprints in
  .runtime/preview/pre-0.12-files.json verify all 32 retained files unchanged.
  Live root UI/API/compile checks pass; seven heads/demo c9d2ee4b8f9f retained.
  Reviewed SSH setup desktop/mobile and Account dark screenshots. Reports in
  test-results/repositories-browser-summary.json(11), browser-summary.json(62),
  live-repositories-browser.json and live-ownership-login-ice-gnr-1.pace.gatech.edu.json.
  No live key or remote created. Preserve uncommitted0.11, AGENTS.md/pending_paper.txt.
  No source commit requested; baseline67c6b85. Ready for user to generate/authorize
  a repository public key in Add paper, test access and clone an approved URL.

- 2026-11-24 COMPLETE 0.11.0 repository management/outgoing synchronization.
  User superseded URL-edit settings with root-only add/remove papers. SSH clone
  accepts only empty repos or full Papertrail repos, rejects other contents.
  Models/migrations0003/0004 hold registration/removal, imported ownership boundary,
  outbox/status. upstream.py pushes original branch refs + papertrail/archive
  (all immutable records/artifacts) atomically, no force. serve.py supervises web
  and sync_upstream worker; run.sh uses dev.sh serve. Repositories.tsx adds UI,
  root account controls and all-branch status; logo returns to Paper. API writes
  queue after publication, periodic scans catch missed queues. Imported authors
  stay unchanged; request-local AttributedActor blocks accidental ID-based grants.
  Tests: initial147 backend,39units,8repo-browser,8launcher,4supervisor pass; later
  focused tests cover evidence roundtrip/import failures/Git-valid branch names.
  Full browser rerun62 passes after fixing overly broad table selector. Later tests
  add lost-readback recovery and bad Git reconstruction handling. Build/schema/
  migration/whitespace pass. Migrations0003/0004 applied and live gnr-1:8766 restarted;
  assets index-CQQmj_d5.js/index-B-jJY4jN.css. Live root management/add form/logo/status
  and API/Git/compile checks pass; all32 retained files/seven heads unchanged.
  Private DB backup .runtime/preview/accounts-pre-0.11.sqlite3 retained. Ignored live
  probe live_repositories_browser.mjs required approved host Chromium execution.
  No real upstream supplied/no source commit. Preserve AGENTS.md/pending_paper.txt.

- 2026-11-24 SOURCE MILESTONE requested after acceptance of page controls:
  Store account preferences in database and sync page controls, parent dac0910.
  Includes database preferences, migration, synchronized controls, no-store HTML,
  tests and docs. Validation retained as recorded below; no retest needed.
  Exclude user AGENTS.md/pending_paper.txt and ignored runtime. No push requested.
  Earlier no-commit statements describe the state before this milestone.

- 2026-11-24 COMPLETE page controls, maintenance 0.10.0: user clarified they want
  switches on each page AND Preferences; also consistent continuous compilation.
  commentVisibilityControl renders below Paper/Experiments/section headings using
  the same useAccountPreferences values/update path; no additional state or fields.
  Editor already uses the shared autoCompile value. Browser checks strengthened
  for bidirectional page/menu and editor/menu changes, persistence and failures.
  Seven focused preference scenarios and build pass; inspected paper mobile view.
  Live gnr-1 assets index-DgAR8N_R.js/index-BMa6C9ho.css; page/menu/editor values
  match DB in read-only probe, saved profile/heads retained. API/Git/compile check
  also passes, demo/charts c9d2ee4b8f9f unchanged. No restart/backend change needed.
  Docs complete; no source commit requested. Keep user AGENTS.md/pending_paper.txt.

- 2026-11-24 maintenance 0.10.0: user sees old Always show comments/browser-storage
  wording. Current served index-Dj_i3ojC.js has neither old wording nor old control.
  Live gnr-1:8766 API/schema0.10.0 correct; gnr-1:8765 closed. Exact user local URL/
  SSH command requested, pending. Added HTML no-store and 2 SimpleTestCase tests;
  frontend-serving + preferences =10 pass. Restarted real managed preview and
  fresh Chromium probe verifies new menu and paper visibility vs DB without writes.
  .runtime/live_preferences_browser.mjs; reports live-preferences-browser.json,
  live-preferences-menu.png. Live branch/Git/compile checks still pass. Provided
  http://127.0.0.1:8766/?refresh=preferences-db. If old UI persists, inspect user's
  actual tunnel/address before changing current preference logic. No new commit.

- 2026-11-24 COMPLETE 0.10.0: user approved database
  preferences, menu comment controls and separate paper/experiment switches.
  UserPreferences + migration 0002; /account/preferences/ GET/PATCH/POST (import
  only unset fields), human-only and account-derived. Nullable fields distinguish
  unset from explicitly false. Partial atomic SQL updates retain other settings.
  useAccountPreferences shares values with Editor; imports/removes legacy storage,
  reloads on focus and guards responses after account changes. No new local writes.
  Paper panel conditionally renders; experiment individual Discuss remains.
  Backend126/unit39/full-browser61/focused-preferences6/build pass; full browser
  sandbox terminated after23 passes, host rerun completed all61. No console errors.
  Live gnr-1 migrated/restarted; assets index-Dj_i3ojC.js/index-kVab-x9s.css verified,
  21 records/seven heads unchanged, demo/charts c9d2ee4b8f9f; compile preview passes.
  Source baseline dac0910; no commit requested. Preserve user AGENTS.md/pending_paper.txt.
  Migration consistency/schema/whitespace checks pass. Reports browser-summary,
  preferences-browser-summary and live-ownership-login-ice-gnr-1 under test-results.
  Docs complete; next user can refresh and use Account & agents → Preferences.

- 2026-11-24 SOURCE MILESTONE requested after user accepted dark mode:
  Add branch ownership and saved dark reading preferences, parent 258d4a5.
  Includes completed 0.9.0 and preceding saved preferences, tests and docs.
  Existing validation retained (118 backend; final 39 units/55 browser/build).
  Exclude user-owned AGENTS.md and pending_paper.txt. No remote push requested.
  Earlier no-commit notes describe the state before this milestone.

- 2026-11-24 COMPLETE dark reading mode, maintenance 0.9.0: user requested
  menu/preferences Light/Dark, gray paper with light text, and next-login retention.
  Added darkMode/originalPaperColors to existing username-scoped browser storage;
  App controls theme.css and PDF.js pageColors for main/compiled manuscript views.
  Menu Account & agents has Preferences/Theme. Original page colors is a saved
  reader checkbox; experiment figures/download bytes keep their colors. Unit39
  and build pass; all 55 full browser scenarios pass, including 3 theme checks.
  Verified pixels, figure hashes, refresh/login, account isolation, compiled PDF
  and mobile layout. Inspected dark screenshots. Browser suite exposed an existing
  logout/load race: onLogout now invalidates generation and clears busy; deliberate
  delayed refresh regression passes. Explicit Theme/mobile account aria-labels.
  Live assets index-us-vLH2H.js/index-Ck5mCfen.css verified on gnr-1:8766, unchanged
  seven heads and demo/charts c9d2ee4b8f9f. Reports browser-summary.json (55),
  theme-browser-summary.json (3), dark-*.png and live-ownership-login-ice-gnr-1.
  pace.gatech.edu.json under test-results. No backend changes/restart/source commit.
  Preserve all prior uncommitted work and user-owned files; baseline 258d4a5.

- 2026-11-24 COMPLETE 0.9.0: command runner recovered; user authorized work
  via yes/continue and try again. branch_policy.py derives first named-branch actor,
  enforces strict creator ID for content (including root and separate owner agents),
  and walks history to accept only discussion-only advances. Checks run under the
  archive lock; content routes preflight before blobs/compilation. Edit saves copy
  latest head and append to it. Master and managed review restrictions preserved.
  UI shows creator, disables nonowner content actions and defaults paper edits to
  a new branch. All 118 backend, 37 units and 52 browser scenarios pass; build passes.
  Nested runner sandbox caused false LaTeX cache errors; running tests
  with approved host permissions passes. Previous design questions do not authorize
  master discussion or owner-agent delegation. No source commit requested.
  Live host is now login-ice-gnr-1:8766 (this session's host). Both -1 and -2 had
  existing managed previews; refreshed both, but -2 returned SQLite disk I/O while
  accessing the shared runtime concurrently. Stopped duplicate -2; use one host.
  Live .runtime/check_branch_preview.py verifies schema 0.9.0, permissions, asset
  bytes, current/historical/Git equality, temporary LaTeX build and unchanged heads.
  demo/charts c9d2ee4b8f9f retained. Assets index-C-_7qnRj.js/index-7XEXsE4-.css.
  Reports test-results/live-ownership-login-ice-gnr-1.pace.gatech.edu.json and
  browser-summary.json (52).
  Branch ownership screenshot inspected. Preserve pending preference changes and
  user AGENTS.md/pending_paper.txt. Source baseline 258d4a5; no commit made.

- 2026-11-23 SUPERSEDED branch ownership design: user wants creator-only content
  changes, other members may comment, asks how this fits branch commits. Inspected
  protect_branch/access/fork and edit/evidence publication: no working-branch owner
  check exists; creation record has actor; all head advances currently stale edits.
  Recommend stable creator ownership, command-type permission checks, same-branch
  attributed comment commits/full snapshots and owner visible in UI. Proposed
  narrow carry-forward of latest discussions when non-discussion content has not
  changed, with real conflicts rejected. Not implemented or approved as a full
  change yet. Async questions: owner's agents share access? non-root comments on
  master? Recommendations yes to both; answers pending. Preserve deletion/merge
  safeguards; do not infer broader root/agent override powers. R03/D07 and PLAN
  updated. Prior preference work remains uncommitted, baseline 258d4a5.

- 2026-11-23 COMPLETED maintenance 0.8.0: saved Always show comments checkbox
  under branch/revision controls and continuous compilation preference. New
  preferences.ts/useSavedPreference.ts use browser local storage by username;
  both defaults false, preferences outside commits. Optional account-vs-browser
  question unanswered; stated browser default used. Paper discussion already
  visible; automatic option opens all experiment discussions, including custom
  tabs. Three new units and three preference browser scenarios pass (37 units
  total); build and all 49 existing browser scenarios pass. Live assets now
  index-B240nkRV.js/index-7XEXsE4-.css, no restart, unchanged heads by verification.
  Latest user branch state observed c9d2ee4b8f9f; task did not write live content.
  Reports preferences-browser-summary.json, preferences-*.png, live-comments-check.
  Mobile screenshot inspected; docs/history and whitespace checks complete.
  Preserve user AGENTS.md and pending_paper.txt; no source commit authorized.

- 2026-11-23 SOURCE MILESTONE 0.8.0: user requested commit of the completed work.
  Title: Add reproducible experiment evidence and addressed comments; parent
  9f3a1bc. Includes all pending 0.6.0–0.8.0 application work, fixtures, tests and
  documentation. Latest 109 backend/34 unit/49 full browser/4 comment browser
  checks and build pass; no subsequent implementation changes. User AGENTS.md
  edit deliberately remains uncommitted. Runtime excluded, no remote push.

- 2026-11-23 COMPLETED 0.8.0: user approved recipient proposal, all comments
  visible to all paper participants, General or one user/agent; inbox deferred.
  Implemented comments.py participant directory/resolution, auth usernames,
  archive comment recipient snapshots after retry checks, merge validation and
  shared Discussion selector/labels. All 109 backend tests, 34 units, 49 full
  browser scenarios and 4 focused comment scenarios pass; build and desktop/mobile
  inspection pass. Runtime restarted on login-ice-gnr-2:8766; live 0.8.0 schema,
  participants and exact assets verified, unchanged paper heads. New assets
  index-CUHAoP__.js/index-umZjLs62.css. Reports live-comments-check.json and
  comments-browser-summary.json under test-results; screenshots comments-*.png.
  The complete-snapshot test verifies manuscript+chart+table+comments+recipients
  against Git workspace.json, old API revision, fork, rebuild and export/restore.
  Initial fixture replacement uploaded obsolete figure too; corrected test uploads
  and duplicate imported test classes. Full browser expected prior display-name
  label; changed assertion to username and all 49 passed. Legacy names retained.
  Source milestone subsequently requested and recorded above. Previous unanswered
  questions below are superseded.

- 2026-11-23 Earlier design (now approved above): user requests experiment comments with username and
  General/user/agent recipient, asks for questions. Existing Discuss -> Discussion
  in main.tsx already supports experiment threads/replies and commits; auth.py
  attribution stores profile display names, archive.py comment records have no
  recipient. Proposed explicit username/agent-owner labels, per-comment recipient
  selector, server access validation and snapshot preservation with tests. Async
  questions pending: all-paper visibility vs private, one vs multiple recipients,
  approve comments only vs include R14 inbox vs discuss more. User subsequently
  approved shared visibility, General/one recipient and the comment scope above.

- 2026-11-23 COMPLETED 0.7.0 maintenance: user requested removing Expand all and
  Collapse all. Removed toolbar, unused ID list and styles; individual controls
  and compact defaults remain. Browser tests assert no bulk controls, independent
  toggling and restored canvas size. All 31 units, 13 focused evidence/table
  scenarios, 4 repeated-size scenarios and TypeScript/Vite build pass. Inspected
  desktop paired-card screenshot. Live homepage on port 8766 references new
  index-DDK6S4a7.js/index-BM0dphYx.css; both return HTTP 200. No restart, source
  commit or live workspace writes. README/requirements/future demo copy updated;
  existing committed example text remains historical. This supersedes the bulk
  collapse diagnosis and its unanswered browser question; do not pursue it.

- 2026-11-23 SUPERSEDED investigation: user said Expand all → Collapse all leaves figures large.
  Inspected current 0.7.0 UI/CSS and live assets (index-e-VyBoqF.js/LTkpSilj.css).
  Added collapse-browser.mjs + dev.sh browser-collapse, reusing isolated evidence
  runner with --collapse-only. Seeds both demos in temporary runtime, verifies 3
  expand/collapse cycles for paired/separate figures at 1500 and 390 px and no
  history writes. All 4 checks pass: desktop 1050x630 returns to 350x210. No actual
  app bug reproduced/fixed yet. Strengthened table-browser dimension assertions;
  initial false failure measured canvas before PDF load, corrected wait. All 13
  focused scenarios passed with actual collapse-size checks. Asked an async question:
  browser name and whether figure buttons read Expand or Collapse after bulk click.
  The subsequent removal request above ends that diagnosis. No server
  restart, source commit or live content changes. Reports collapse-dimensions.json,
  collapse-browser-summary.json and collapse-*.png in test-results.

- 2026-11-23 COMPLETED 0.7.0 implementation: user approved native tables, Scripts &
  inputs consolidation, compact-by-default figures/tables, per-item and all
  expansion, paired chart example. Implemented tables.py/tables.ts/TableEditor,
  EvidencePreview, Evidence/Research/CSS integration. Source CSV retained inline;
  literal string cells preserve precision and empty values; manual modification
  status derives from original CSV. Supporting code and named recipes share one
  area; old data shape remains compatible. seed_table_demo and summarize_demo.py
  add a new paired-chart/table experiment on demo/charts without replacing edits.
  All 102 backend tests, 31 unit tests, 49 full Chromium scenarios and build pass.
  Final 13 focused browser scenarios also pass after the one-column empty-cell
  CSV export regression fix. Initial full-run table helper omitted request UUIDs;
  fixed and reran successfully. Desktop/mobile screenshots reviewed; column units
  separated visually. Latest assets index-e-VyBoqF.js/index-LTkpSilj.css.
  Live setup published demo/charts commit 66bd4360873d; previous examples/edits and
  master retained. run.sh restarted preview on login-ice-gnr-2:8766, PID 3385087,
  tmux papertrail-preview. Live 0.7.0 schema/assets, two paired figures, native table
  and original CSV, five hashed downloads and temporary LaTeX preview verified;
  checks did not advance history. Reports under test-results: browser-summary.json,
  evidence-browser-summary.json, live-tables-check.json and tables-*.png screenshots.
  User path: Measuring urban canopy cooling → demo/charts → Current workspace →
  Experiments → Two charts and an editable table. Native tables edit inside Edit
  experiment/Edit subsection. No source commit. User AGENTS.md edit retained.

- 2026-11-23 Earlier discussion (implemented in 0.7.0 above): user requests
  updateable tables, asks whether
  tables should be figures and how supporting scripts differ from reproduction
  sets. Current metrics JSON drives the existing table; no general cell editor.
  Recommend native tables with CSV import/export and editing, optional rendered
  figures, full commit/history, and truthful generated-versus-manual provenance.
  Supporting scripts are optional experiment-wide code; reproduction sets bind
  outputs to scripts/input/commands/dependencies. No duplication needed. Shared
  Scripts & inputs UI is only a suggestion. Scope/implementation not yet agreed;
  record in agent_pending. No application changes or tests in this discussion.

- 2026-11-23 Chart discoverability: user ran run.sh -start but saw no changes.
  Live process remains updated 0.6.0, PID 3934209 on -2:8766. Live downloads/schema/
  assets/temporary compilation pass, unchanged heads. Browser requests loaded
  master; examples live on demo/charts. Explained branch dropdown below paper
  title, Current workspace, Experiments, Edit experiment. User navigation
  confirmation pending; no app code or history changes needed so far.

- 2026-11-23 COMPLETED implementation 0.6.0: user approved experiment subsections,
  uploaded charts/scripts/inputs, commit-on-save and synthetic examples. Backend
  evidence.py + POST experiments/ publish one full edit and immutable file blobs;
  experiment.evidence holds subsections plus shared reproduction map. Atomic merge
  evidence prevents mismatching figures/recipes. UI Evidence.tsx/ChartFigure.tsx,
  evidence.ts and Research/main integration provide editing/previews/diff. New
  seed_chart_demo management command (also dev.sh setup) creates demo/charts in
  first synthetic paper; live seed now published commit 151547ad0d56. Example
  source/CSV under examples/charts, deterministic ReportLab PDF outputs. All 95
  backend tests, 26 frontend unit tests, 42 Chromium scenarios and build pass;
  desktop/mobile screenshots inspected. README/OpenAPI/status/history updated.
  Preview restarted via run.sh on login-ice-gnr-2:8766, PID 3934209, tmux session
  papertrail-preview. Latest assets index-BXIwMgaS.js/index-0lGyp5cd.css. Live four
  downloads match hashes, schema/assets are 0.6.0, and three-page temporary LaTeX
  compilation passes without history changes. Reports: test-results/browser-summary
  .json, evidence-browser-summary.json and live-evidence-check.json. User can select
  demo/charts, Experiments, Synthetic chart editing example, Edit experiment.
  Scripts are stored, never executed; chart discussions/agent execution remain
  future work. No source commit requested or made; leave user AGENTS.md edit intact.

- 2026-11-23 Earlier discussion (superseded by completed 0.6.0 above): experiment
  edit workflow with subsections, charts
  and explanations. Each chart requires its producing script; saving must commit.
  User chose upload chart + script + reproduction inputs for the first version.
  Existing metadata editing/scripts/commits remain; subsection/chart asset model
  is not implemented. Proposed layout, commit grouping, reproduction metadata,
  chart discussion and replacement previews recorded separately under R07 in
  agent_pending. Continue this section's design; do not infer approval of all
  optional suggestions or expand into agent execution. Baseline is source commit
  9f3a1bc; only planning/history documents changed since that commit.

- 2026-11-23 User explicitly requested committing the pending source milestone.
  Reviewed R07 plus root launcher/hostname output, tests and documentation.
  Fresh validation: 83 backend tests, 22 frontend tests, 8 launcher tests and build
  pass. Same frontend asset hashes as the previously validated 36-browser-scenario
  run; no browser rerun. Commit title: Add versioned research tabs and a host-aware
  preview launcher. Runtime/credentials/build output excluded, no remote push.
  This supersedes earlier notes saying no source commit was requested.

- 2026-11-23 Launcher host display complete: run.sh prints Host: <actual hostname>
  first for start/stop, including failures and repeated calls; same host in SSH
  command. All 8 launcher tests pass; live -start confirms host -2 and leaves the
  existing server running. No restart, application version change or source commit.
  Prior LaTeX error was reported through a tunnel to -1. Current -2 compiles:
  normal/private-permissions editor tests and live 5,033-byte three-page PDF pass,
  with correct mapping and unchanged paper heads. Added private-server-umask test
  in workspace/test_editing.py; compiler code was not changed. Old-host cache
  failure cause remains unverified; browser retry after tunnel change pending.

- 2026-11-23 CURRENT preview and launcher: user requested root ./run.sh -start/-stop.
  Implemented executable script; named tmux session papertrail-preview, fixed
  loopback port 8766, safe repeated calls, startup checks and owner-only logs at
  paper_platform/.runtime/launcher/preview.log. Starts existing dev.sh serve; no
  install/build/seed on startup. All 8 isolated tests pass; actual stop/repeated
  stop/start/repeated start and HTTP 200 verified. Current execution host is
  login-ice-gnr-2.pace.gatech.edu, Python PID 4141837; this supersedes the older
  CURRENT note below. Use the SSH command printed by ./run.sh -start. Host -1 was
  not inspected/stopped remotely. Application remains 0.5.0 with prior uncommitted
  work preserved; no commit requested. Broad R01 deployment remains deferred;
  this specifically authorized local-testing wrapper is complete.

- 2026-11-20 R07 usability feedback: user cannot find new-tab/experiment/comment
  controls. Explained current branch protections: default Alice/master hides write
  controls; create/select a working branch and Current workspace to reveal them.
  Add tab is in sidebar, Add experiment is at the top of its page, Discuss opens
  item comments; tab comments are below experiments. No permission change or UI
  redesign implemented in this explanatory turn. Preview tmux process survived:
  port 8766 PID 3871172 still listening.

- 2026-11-20 Previous preview process: fixed the user's connection-refused report.
  No listener remained on 8766. Started detached tmux session papertrail-preview
  on login-ice-gnr-1.pace.gatech.edu; Python PID 3871172 listens on 127.0.0.1:8766.
  tmux has-session and HTTP 200 verified. Prefer this named session over transient
  exec sessions; check it and the listener before launching another copy. The old
  session 68716 is no longer the running preview. Reuse the same SSH forwarding
  command. tmux socket access/start required approved sandbox escalation. No app
  source changes; existing 0.5.0 test results and uncommitted work remain intact.

- 2026-11-20 COMPLETED: user explicitly requested implementing R07 plus documenting
  an inbox. Application 0.5.0 is implemented and tested. Added snapshot tabs/order,
  richer editable experiments and globally allocated experiment numbers, scripts,
  links to multiple section tabs, and comment targets for custom/Experiments/
  Pending/History tabs. UI uses one selected snapshot for all content; discussions
  have explicit targets and view-scoped draft state. New inbox R14 is documentation
  only. Root-only master/merge policy remains unchanged. All 82 backend tests and
  22 frontend unit tests pass; build and all 36 browser scenarios pass. New tests
  cover tab creation/reordering, shared experiment evidence, committed comments on
  all tabs, historical paper/content/discussions, restored branches, stale drafts
  and mobile layout. Fixed test waits/selectors and explicit populated textarea
  labels. Temporary focused-run wrapper was removed; dev.sh is unchanged.
  Latest assets index-RVgrbnHZ.js/index-B_adfULJ.css. Preview restarted on
  login-ice-gnr-1.pace.gatech.edu:8766, session 68716. Live 0.5.0 schema/new tab
  commands/assets and temporary LaTeX preview verified; paper history unchanged.
  Desktop/mobile screenshots inspected in test-results/section-tabs-*.png.
  R07 and PLAN marked complete; R14 remains documentation only. Existing docs edits
  and untracked agent_pending retained. No source commit requested or made.

- 2026-11-20 latest steering: user deferred deployment and asked to prioritize a
  working app. R01 hosting/install packaging/root-bootstrap proposals are ON HOLD;
  do not resume them or repeat the earlier startup approval question. Continue
  from existing 0.4.4 functionality, preserving section-by-section feature review.
  No next feature section has been selected. Local preview had stopped; restarted
  via dev.sh serve 8766, retained session 14191, PID 3429361, on
  login-ice-gnr-1.pace.gatech.edu. Verified HTTP 200, real demo session login,
  authenticated paper listing and logout, plus temporary three-page LaTeX preview
  with exact source-page mapping and unchanged paper history. Demo prefill present;
  same 0.4.4 assets. Live report in test-results/live-follow-check.json.
  Initial login probe was sandbox-blocked; its escalation was interrupted, then
  succeeded after the user said continue. No source feature change or commit.

- 2026-11-19 main-repository focus: user said "let's work on the main repo to run
  app then." Still R01. Inspected dev.sh, settings, seed_demo and README; current
  setup seeds synthetic accounts/papers, serve enables demo prefill. Proposed a
  root README/launcher, dependency checks/build, normal root bootstrap, persistent
  state and separate explicit demo, with startup tests. Do not treat this proposal
  as an approved design. The question about requirements agreement versus startup
  implementation was superseded by the 2026-11-20 deferral. Central hosting and concurrent
  websites for the same paper are deferred. Current compiler is Linux x86_64 with
  bubblewrap; cross-platform support and production hosting are not established.

- 2026-11-19 review steering: discuss agent_pending one requirement section at a
  time, agree the details, and NEVER move to the next until the user says to.
  Then-current section R01 (hosting/startup; deferred 2026-11-20). User clarified the model: download
  a repo and launch one's own website OR use a centralized website. Focus on this
  before setup-command details. Recommend same app/code and project format in both
  modes, separate application/paper repos, compute near data, one active website
  per paper initially. Recommendations are not approved details. Earlier question
  about alternative project homes versus simultaneous sites is now deferred.
  Earlier init/password-command proposals are deferred, not agreed.
  User confirmed editing/committing/View diff/Git diff are implemented; R06 now
  labels these as existing behavior, with only future integration rules pending.
  Earlier D01-D03 questions are deferred, not answered or approved by the user's
  acknowledgment. No implementation work requested in this discussion.

- 2026-11-19 requirements review: read ./agent_pending before planning new platform
  work. It reorganizes ./pending (left unchanged) into R01-R13 requirements, P01-P10
  proposed additions, D01-D08 open decisions, workflows and acceptance checks.
  Latest requirements change the intended target to terminal-configured one-paper
  repositories and multiple project owners able to merge/release. These policies
  are not implemented yet; 0.4.4 still has root-only master/final-merge enforcement.
  D01-D03 were asked asynchronously: agent merge/release powers, service versus
  direct Git publication, and owner approval for agent project access. No answers
  recorded yet; recommended choices are proposals, not approval. Other decisions
  cover deployment/common paths, upstream/runner, chat/approvals, branch rights and
  bootstrap/evidence retention. Current private Git trees omit PDF bytes and branch
  refs, so upstream/cloning requires an explicit content/migration design. No app
  changes, account changes, jobs, runtime checks or commit made in this review.
  Application baseline is 0.4.4, committed as f9c81d6; do not infer a new release.

- 2026-11-18 paper platform work in THIS workspace: see paper_platform/README.md,
  SUMMARY.txt and PLAN.md. Application 0.4.4 is separate from scientific versions.
  19 frontend unit tests, build, 30 Chromium scenarios and schema/security test pass.
  Publication backend unchanged; last full 71-test run passed in 0.4.2.
  Comparisons show only results matching current selectors; delayed replies are ignored.
  Added checksum-pinned Tectonic 0.17.0 and ~44 MB offline package cache; no npm/pip
  dependency additions. Build warns about the 729 kB PDF-containing bundle.
  Screenshots are in paper_platform/test-results/. Follow-up: preview NOW running
  on login-ice-gnr-1.pace.gatech.edu loopback port 8766, retained session 14191,
  latest assets and Alice prefill verified. Port 8765 belongs to a different Python
  service; leave it alone. User has connected successfully through SSH forwarding.
  User authorized continuation and requested automatic demo credentials: branches,
  restore-to-new-branch, graph and reviewed merges are complete. Managed review/
  branches preserve decisions/discussion. Current 0.4.4 enforcement: human root alone may
  append commits to master or complete any merge. Includes comments/PDF uploads;
  agents owned by root cannot bypass it. Empty-paper creation initializes master;
  later commits are protected. Root must have paper access (invite as editor/owner).
  Deletion decisions also need human root. Schema-1 archive bytes/Git IDs remain intact;
  schema-2 records add branch events and multiple parents. See README for API/CLI.
  Edit paper supports branch selection, full LaTeX source and existing Markdown,
  Compile preview, optional three-second Continuous preview, Done -> required comment,
  and View diff beside Commit. PDF-only source is escaped into a LaTeX template,
  with \papertitle supplied from the title field. Conversion cannot recover original
  LaTeX/layout. Existing Markdown offers Switch to LaTeX. Title/format/source diffs
  compare the pinned starting revision; PDF-only comparison uses converted text.
  Only successful current previews allow review/commit; failed/stale responses keep
  draft and last good PDF. Done now remains available for explicit compilation retries
  after a failure; editing clears previous compile diagnostics/failed-attempt state.
  A failed recheck of previously compiled source must compile again before review.
  Done now disables only for active operations/loading, with a visible reason.
  Source/branch/no-op validation no longer silently disables Done. Correcting back
  to imported text can compile/review and save its new LaTeX source. Unsaved typing
  and changes to the published source are distinct; only the latter gate Commit.
  Review explains missing comment, invalid destination or truly unchanged source.
  Actual synthetic new/existing branch commits after this correction are covered.
  Commit remains guarded. The server
  gate also rejects direct invalid LaTeX edits on all branches even after a valid
  earlier preview, without adding artifacts or changing heads. Follow edited line
  and Go to current edit use a bounded temporary SyncTeX version-1 line/page map;
  following defaults on. Turn it off to preserve manual PDF page during recompile.
  Blank/non-rendered lines use the nearest map entry; multi-page lines target first
  occurrence, unavailable maps leave manual controls. Desktop preview stays visible
  while long source scrolls. Optional include_source_map=true preview API returns
  base64 PDF plus source_map and digest; default raw PDF response is unchanged.
  Source leading/trailing whitespace is preserved; CRLF/CR normalize to LF.
  Builds use bubblewrap namespaces, read-only compiler/cache,
  no host homes/data/network, Tectonic untrusted/offline flags and resource limits.
  Setup: bash paper_platform/dev.sh latex-setup (trusted fixture fetches packages).
  Compiler root .runtime/latex is independent of PAPER_RUNTIME; tests use the real
  compiler in isolation. Tool sandbox blocks namespaces; run tests/server using the
  approved dev.sh escalation. No unsandboxed compiler fallback exists.
  Source/PDF/build settings/log/hash publish atomically. LaTeX Git trees include
  standalone manuscript.tex; old Markdown Git identities remain unchanged.
  Known limits: single file, cached standard packages, no figure/bibliography upload.
  Live preview compile verified without publishing; live-preview-check.json and
  browser-summary.json in test-results. Latest JS index--NbRGFlR.js, CSS index-C0Vc8IwY.css.
  live-follow-check.json confirms correct three-page mapping and unchanged history.
  Desktop/mobile follow-preview screenshots are in test-results. Live diff check confirms unchanged history;
  commit-comparison.png and commit-comparison-mobile.png visually inspected.
  Git diff beside the global revision controls compares any retained pair in the
  current paper. From/To branch and commit selectors include reachable ancestors,
  merged parents and All branches (review branches included); swaps reverse direction.
  Manuscript diffs/raw downloads use actual retained Git IDs, workspace JSON is
  pretty-printed for display, PDFs compared by digest with links to both artifacts.
  API GET compare/?from=RECORD_ID&to=RECORD_ID; agent_client.py diff PAPER FROM TO.
  Requires read membership/current agent scope. Fixed IDs, no Git expressions,
  external diff/textconv disabled. Missing private index rebuilds without publication.
  Raw/file previews max 256 KiB; formatted workspace max 262144 characters; truncation
  is explicit and incomplete raw patches are not downloadable. Source, branches,
  root protections and the active workspace selection are unchanged by comparison.
  Next milestone: richer manuscript editing/comparisons and annotations, or cluster connector
  planning; large new scope must follow AGENTS.md and PAPER_TASKS.txt boundaries.
  Production/shared storage, actual manuscript, chatbot provider and compute access
  have not been selected. No scientific or external sharing authorization inferred.
  PAPER_DEMO_LOGIN=0 disables local prefill. The serve wrapper defaults it to 1;
  prefill additionally requires DEBUG, anonymous loopback and valid Alice fixture.
  Default local runtime is paper_platform/.runtime/preview; synthetic credentials
  are in demo-access.json there. Old incomplete .runtime files are diagnostic only.
  Training data and research code were not touched. No deployment, source commit,
  external sharing or scientific compute. Existing research notes below are retained
  context, not the active paper-platform task. User explicitly requested a source
  commit: this directory now has its own source Git repository on main, separate
  from home Git settings/history. Runtime secrets, compiler caches, dependencies
  and generated output are ignored. Use project Git for subsequent source changes.

- Read AGENTS.md, AGENT.md, SUMMARY.txt, and PLAN.md before continuing.
- The canonical proposal is Phd.txt (capital P), as requested by the user.
- Complexity clarification: comparisons match free linear coefficient counts,
  not Kolmogorov complexity. K primes/regular frequencies give 2K+1 functions,
  2K free coefficients; Laguerre uses 2K+1 functions at the same budget. Scales,
  penalties, effective flexibility and numerical precision are separate. No
  description-length or coefficient-quantization study has been implemented.
- Current priority: outperform strong controls before extending toward a
  functional. 0.5v completed this bounded penalty comparison: 11 tests, 2,688
  selected models in 105.16s, all 1,344 original-norm fits replayed. Full audit
  checked 23 source/42 artifact hashes, every prediction and all 672 budgets.
  No process remains. Read experiments/0v/0.5v/RESULTS.txt before further work.
  Weighted validation-only largest-size median shape: prime .102%, regular
  .053%, Laguerre .033%; joint passes 24/30,25/30,28/30. Some favorable prime
  He/Ne medians, but paired comparison to updated Laguerre is worse overall.
  Guarded errors remain large and all eight development screens failed. This
  is a generic regularizer improvement, not a prime advantage. Control milestone
  remains open; do not tune the screen or weaken controls after results. No
  random/fresh-system confirmation launched, no functional/SCF/commit.
  Early smoke was audited before adding the second test invocation to run.sh;
  its earlier launcher hash is explained in README. Full final hashes passed.
- Previous exchange diagnosis: user-approved work under 0.4v/diagnostics/
  20261118_exchange/. Read RESULTS.txt there. Four new tests; 140 capacity fits,
  12,320 candidate reconstructions; 240 original selections replayed. All frozen
  hashes and actual fitted N/Ne tail quadratures passed. No active processes.
  Same 16 primes fit all-data N/Ne curves to 0.01372%/0.01556% shape error, but
  these are training diagnostics. Several selected N/Ne fits suppress nearly
  the entire curve and put most charge beyond 10 bohr; other fits fail across
  gaps despite good training residuals. Full validation remains difficult.
  Post-hoc test-informed candidate existence is not a selection improvement:
  prime 26/30 possible passes versus original 15/30; no jointly accurate,
  gain<=10 candidate among these three families at 32 free coefficients.
  Recommend same-span charge-bounded weighted-penalty comparison, preserving
  controls, holdouts and gain cap; not implemented yet. No extra primes justified
  by these failures alone. Separate signed tail charge from nonnegative mass.
- Completed benchmark: authorized 0.4v orthogonal basis implementation. Read
  experiments/0v/0.4v/RESULTS.txt and MATHEMATICS.txt. Final 67 tests passed;
  smoke 240 records, full 38,528 records in 957.22s. Completed 16:25:13 UTC.
  All processes finished. Full audit passed source/artifact hashes, every
  charge/gain/budget check, summary recomputation and 1,120 model replays.
  Saved audits, brief results, geometry diagnostic and curve plots are in
  outputs/. Prior hashed sources/artifacts unchanged. No commit or SCF work.
- 0.4v interpretation: numerical evaluation of the basis is stable, but sampling
  may remain extremely sensitive. Largest validation-only prime X median shape
  error 0.00748, C 0.79521; strict gain cap gives large interior bias. Regular/
  Laguerre group medians often better; no consistent prime advantage. Model
  charge alone does not enforce physical exchange negativity (violations occur).
- Concrete follow-up: unweighted norm's minimum-norm charge anchor can place
  normalization in distant tails (16-prime, ell=alpha=1 offset: -0.70621 beyond
  u=10). This is a geometry diagnostic, not each atom's fitted tail. A charge-
  bounded weighted-norm construction with identical raw finite spans is derived
  in MATHEMATICS.txt section 5, not implemented/tested. Check decay assumptions,
  physical anchor/sign/cusp and sampling; keep this separate from changing primes.
- Prior steering: user wanted a good prime basis designed before more fitting.
  Discussion compared damped log-prime-frequency oscillations in scaled
  separation with prime-exponent Muntz polynomials. On 2026-11-18 user liked the
  damped-phase direction; mathematical design is in 0.3v/diagnostics/20261118/.
  It derives overlaps, charge/energy, and origin formulas; moment spot-checks
  pass. Raw 41/43 complex modes still overlap by 0.99972 in unweighted dx at
  alpha=1. Do not promise damping/orthogonalization fixes intrinsic recovery.
  This discussion led to the authorized 0.4v implementation above. Keep phase
  coordinate, weight, component constraints, and sampling explicit.
- Prior completed run: 0.3v. Read experiments/0v/0.3v/RESULTS.txt.
  All 52 tests passed; final outputs/benchmark_final/ completed 22,016 synthetic
  + 55,040 atomic records in 388.20 seconds, including 13,760 reused baselines.
  No active computation. Audit checked source/artifact hashes, all baseline
  scores/budget choices/caps, and 2,240 model replays. Saved audit and compact
  summary figures are alongside the run; figure provenance is separate.
  Preserve completed hashed sources/artifacts. Job name run_0.3v.
  The earlier outputs/benchmark/ stopped after synthetic controls on a native
  grid guard: Li differs in 87 coordinates by up to 1.78e-15 bohr. Exact-grid
  grouping, regression coverage, and actual He/Li replay fixed this without
  resampling. Initial smoke (448 records) and incomplete first run are retained.
- 0.3v finding: gain cap 10 passes for both constrained policies; endpoint
  failures fall sharply. At 33 prime coefficients combined interior X/C median
  accuracy worsens; all revised selected prime budgets fail the joint accuracy
  goals in the 30 interior cases per component. No consistent prime advantage.
  This is a successful diagnostic, not an accurate functional or an SCF result.
  Next proposed work is an explicit common origin/tail form with an accuracy/
  sensitivity comparison, separately scoped and approved. A finite on-top h
  limit is stronger than making u^2*h vanish. No new commit requested.
- Prior diagnosis: read experiments/0v/0.2v/diagnostics/20261117/DIAGNOSIS.txt.
  Post-hoc analysis verifies 80 saved prime models and fits 50 full-grid
  diagnostics. Median all-data prime shape residuals are 0.00862% X, 0.474% C;
  these are not held-out or physical errors. Large coefficient cancellation,
  numerical rank 25/33 at alpha=1, and weak validation explain important failure
  modes. Original benchmark and the no-consistent-prime-advantage finding stand.
  0.3v implements synthetic controls and separate stability/validation changes,
  then their combination. A common boundary form remains a later experiment.
  User approved the implementation. No new commit requested.
- Current version: 0.4v; scripts/results: experiments/0v/0.4v/; SLURM job name:
  run_0.4v. New versions have no leading w. Requested commit prefix is phd:;
  do not commit automatically. Historical imported WDFT identifiers stay intact.
- User explicitly approved initializing the missing files and continuing the
  published-data inspection and normalization/energy-integral verification.
- Preserve dataset/: it is a saved scalar SCF catalog, not correlated hole data.
  PBE0 rows with blank hf_audit_passed are not failed HF audits; inspect their
  reference_reuse_status and match method/configuration before comparison.
- Current external source: article DOI 10.1021/acs.jpca.4c02717; supplementary
  dataset DOI 10.1021/acs.jpca.4c02717.s001; Figshare article 27091709.
- Local metadata: published_data/hou2024_xc_holes/raw/figshare_metadata.json.
  File 49371161: jp4c02717_si_001.zip; size 3328587 bytes;
  published MD5 74ce6a75328ff303dde89f21648d8d58;
  public download https://ndownloader.figshare.com/files/49371161.
  Metadata lists dataset license CC BY-NC 4.0; preserve that attribution.
- The public Figshare ZIP is downloaded and verified against size/MD5 and ZIP CRC;
  all acquisition/validation sessions have completed. SHA256 is recorded in
  published_data/hou2024_xc_holes/README.txt. No need to download again.
- 0.1v verification is complete: 16 tests passed; 30 integrals computed. Read
  experiments/0v/0.1v/RESULTS.txt and outputs/validation.json before fitting.
  Trapezoid reproduces 20/20 DFT hole energies to Table 2 rounding. Simpson
  differs substantially for compact Ne exchange; keep both results explicit.
  CCSD max |Qx+1|=5.404e-4, max |Qc|=4.959e-5, max energy/reference delta=1.819e-4 Ha.
- Parser explicitly handles Be's Br_u_ccsd header and Li's repeated u=5,10 joins.
  Raw data are unchanged; duplicate differences are recorded. Do not normalize
  away physical/numerical source residuals. LDA tails and PBE correlation cutoffs
  require care; the data do not establish a zero-error fitting target.
- Python 3.13.5 is available. Reproduce with the approved command:
  bash experiments/0v/0.1v/run_validate.sh
- Some shell commands (including rg and Python checks) fail at process creation;
  approved execution works, including rg, git diff, and the validation wrapper.
  sed, curl -L, mkdir -p, git status, and apply_patch have worked. Do not interpret
  these failures as scientific results or bypass a required execution approval.
- 0.2v representation fits have now been run; no new SCF or chaos calculations.
  Avoid inferring full states, lambda-resolved paths, or spectra from scalar or
  coupling-averaged data. Keep numerical evidence distinct from physical claims.
- Five atoms supply a reconstruction test, not a density-functional input/output
  dataset or a lambda-resolved state/Fisher/physical-spectrum dataset.
- User decision for 0.2v: no added delta/residual-correction model in the
  initial representation comparison. Measure remaining errors directly.
- User wants explanations in small sections. After discussing fitting, the
  density-to-coefficient map, and SCF, explicitly authorized implementation.
- 0.2v completed: 37 tests, 112-fit smoke, 13,760 fits per full run. Final files
  are in outputs/benchmark_final/. Initial benchmark/ was audited, then a launcher
  fix/test added for scheduler spool copies. Final rerun has identical models,
  summary, aggregates, budget choices, inputs/splits, report, controls, and plots.
  Earlier outputs retain their original hashes; current sources match the final
  manifest. Implementation/results are included in the user-requested 0.2v
  snapshot whose parent is b310dc4; manifests retain their runtime Git state.
- Current Python 3.13.5, NumPy 2.4.4, SciPy 1.17.1, Matplotlib 3.10.9. Approved
  wrapper: bash experiments/0v/0.2v/run.sh. --tests-only avoids fitting; use a new
  --output outputs/<name> for reproduction because existing outputs are rejected.
- Read 0.2v/RESULTS.txt before new modeling. No consistent prime advantage; large
  endpoint errors and perturbation amplification; selected prime budgets pass
  both pilot thresholds in 9/30 interior X tests and 0/30 C tests. No SCF claim.
  Log blocks have 2,3,8,18,43,103,244,579 native samples; sparse early bands limit
  interpretation. Fits are per atom, with no unseen-atom validation.
- The historical 0.2v proposal for better validation and stability controls is
  implemented in 0.3v above. An explicit physical boundary form remains future
  work, applied equally to all families and preserving no delta. New references/
  untouched data are needed for independent confirmation of a revised design.
