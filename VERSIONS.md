# Application versions

0.31.1 — 2026-12-09, unused destination recovery implemented/packaged; not deployed.
Corrected --install-dir recovers an uncreated/empty saved path; --fresh explicitly
resets unused setup choices. Existing data/reservations and unavailable mounts
block resetting. New host/reservation records protect retries. No schema change.
133 installer regressions plus health/version check pass; frontend/schema/syntax
and package compatibility from0.28.0/0.29.0/0.30.0/0.31.0 verified.158-file release_id
ac2dd061e3b6442bb9070c237e8af9047292043a2b67ea1764408fa45ff02f1c.
Source checkpoint requested; no push or amrnd deployment. Source installer must
also be updated there.

0.31.0 — 2026-12-09, private installation/recovery implemented and packaged; not deployed.
Selectable destination, pinned private runtimes, safe interrupted retries, backups,
restore, version/migration guards and explicitly approved narrow service traversal.
110 affected tests pass; broader and real installer/PG recovery evidence retained.
Final158-file release_id b61fbfb769e01136bc7d9e23ffbedf50285ac776065bec7ee3dfede0cc33e2e2.
Compatible with0.28/.29/.30 manifests; no schema change. Actual public destination
systemd/NFS/SELinux/TLS remains untested. Source checkpoint requested; no push.

0.30.0 — 2026-12-08, RHEL9/ports implemented and packaged; not deployed.
Native HTTPS accepts RHEL9 with system Python3.11+, fresh AppStream PostgreSQL16
and official Caddy COPR; existing supported PostgreSQL/data and SELinux preserved.
Installer prompts for application port/proxy ownership; run.sh --set-port updates
local/native listeners with busy-port checks, retained data, rollback and resume.
Managed Caddy follows the port; existing proxies receive Caddy/Nginx route snippets.
Upgrades keep port/proxy; old restore-manager limitations guarded before mutation.
167 checks pass,1PGskip; real isolated tmux port switch, frontend/schema/syntax and
0.28/0.29 package compatibility verified.151-file native package; no schema change.
RHEL privileged installation/systemd/SELinux/public TLS awaits destination testing.
Existing0.29 client archives remain compatible through protocol1. Source checkpoint
requested: Add RHEL installation and configurable application ports.

0.29.0 — 2026-12-08, portable client implemented/packaged; live site not upgraded.
Root client_agent.sh and platform tar distributions include private pinned Python/MCP,
provider bootstrap, full help/README, persistent per-paper/chat native resume selection,
explicit new/session/chat flags, private profile bindings and lost-response recovery.
Worker protocol1 advertised additively; new clients support0.28.x/protocol1, old0.28
clients remain compatible. Root README documents tested compatibility and maintenance.
169 checks pass,1 PG-only skip; final Linux copied archive offline/restart/relocation/
new-session/resume smoke, source setup and real provider version checks pass. Linux
ARM64/macOS Apple Silicon archives inspected only; Intel macOS dependency unavailable.
Website0.29 package compatible from0.28, unchanged migrations; no live activation.
Source checkpoint requested: Add portable agent client with persistent sessions.

0.28.0 — 2026-12-03, two-command setup implemented; existing site restored on gnr-2:8766.
./install.sh offers local/SSH or native HTTPS, locked dependencies/build/LaTeX/migrations
and private website-root password creation without demo users. ./run.sh defaults to
start with stop/restart/status, optional Resend setup and explicit configure/skip/input
flags. Full help, private config, repeat-install preservation, version/migration guards,
journals/backups/source recovery and --repair.77 operational tests and41 backend cases
pass (one PostgreSQL-only skip); real install/resume/lifecycle/email/patch-upgrade,
frontend build, offline REVTeX and native-package compatibility pass. No new migration.
Actual apt/systemd/public HTTPS activation remains destination-specific validation.

0.27.1 — 2026-12-03, implemented and live on gnr-2:8766.
Complete MCP context/all-guide discovery,123-operation contract and monitoring policy.
Overview pins chat/task branch+commit and returns request/proposal; no master fallback.
Worker preloads separate discussions, adds source/attachment/history metadata and
explicit omission notices. Inbox pagination, configurable2-second idle polling,
5-second heartbeat and oldest-eligible cross-queue selection preserve grants/review.
50 protocol/worker,56 backend,11 HTTP MCP,34 deployment and9 client-bundle tests pass;
frontend build and live health/auth/assets pass. No new migration; applied previously
pending0026 after backup, preserving47 tables/831 rows. Compatible0.27.1 package built.
Local workers require updated files/restart; ordinary MCP cannot schedule idle agents.

0.27.0 — implemented/package built, 2026-12-03; current preview not upgraded.
Strict production configuration, password bounds/validators, address-wide/concurrent
login limits, root bootstrap/recovery, HTTPS proxy trust and secure headers. Native
Ubuntu24.04/Debian12/13 x86_64 package with Caddy/PostgreSQL/systemd; checksummed release
metadata, compatible patch/minor upgrades, migration immutability, pre-upgrade backups,
interruption recovery and matching code/data restore. Migration0026 indexes login expiry.
34 operational unit tests;52 SQLite cases (one PG-only skip),47 PostgreSQL cases,
27 email cases,2 native integration scenarios and23 frontend unit files/build pass.
Real local HTTPS and PostgreSQL migration/restore verified; fresh dependencies installed.
Public certificates and full target-server systemd activation remain destination checks.
Source checkpoint requested: Harden authentication and add version-aware deployment.
Existing SSH preview/data left unchanged. See paper_platform/DEPLOYMENT.md.

0.26.2 — 2026-12-03, live on gnr-2:8766. Email address save/removal no longer
asks for the password; human/session/CSRF protection and email verification remain.
Compact account tabs: Appearance, Email, Agents, Profile; root also People/Papers.
One visible panel, keyboard navigation and unsaved-form preservation; light/dark/mobile.
46 backend checks,23 frontend unit files,19 browser workflows and live asset checks pass.
No migration, test email, content change or source commit; previous work preserved.

0.26.1 launcher patch — 2026-12-03. Shared service ownership before children
start; hostname/PID metadata, foreign-host startup/shutdown explanations, shutdown
wait and --start/--stop aliases.23 unit checks, isolated email worker smoke test and
actual gnr-2 refusal/gnr-1 health checks pass. Site remains on gnr-1:8766; frontend/API
remain0.26.0. No migration, test email, data changes or source commit.

0.26.0 — 2026-12-03, live on gnr-1:8766. Verified private account email,
DB notification switches, Resend outbox/worker, Pending-aligned task recipients,
transactional comment/Chat alerts, access checks, deduplication and bounded retries.
Email links focus Pending items; private sender setup survives tmux restarts.
Migration0025 preserves45 tables/820 existing rows.87 distinct backend cases,23 frontend
test files,8 browser workflows,14 launcher/supervisor checks and live asset verification
pass. Sender remains unconfigured; no real email sent or live delivery validated.
No source commit. Backup accounts-pre-email-20261203T191447Z.sqlite3.

0.25.4 frontend patch — 2026-12-03, live on gnr-1:8766. Sign-out resets the
selected tab, prior merge trigger and legacy review destination so the next session
opens Paper. Explicit review links still survive login; saved reviews retained.
Five browser workflows,22 frontend test files, build/typecheck and exact live asset
verification pass. Backend/API0.25.0; no restart/migration/live data changes/commit.

0.25.3 frontend patch — 2026-12-03, live on gnr-1:8766. Combine duplicated
paper-comment navigation into one inline number/Page N/Show on paper control.
Compact area-note spacing; relocated status with tooltip; location-repair actions
share a wrapping row.15 annotation browser workflows,22 frontend test files,
build/typecheck and exact live asset verification pass. Backend/API0.25.0; no
restart, migration, live comment/content changes, model calls or source commit.

0.25.2 frontend patch — 2026-12-03, live on gnr-1:8766. Chat Members has one
Remove member action, searchable allowed people/agents with no default selection,
and a separate named confirmation. Cancel focus, keyboard dismissal, stale selection
invalidation, duplicate-submit protection and last-person guard. Self-leave uses the
same flow. Paper/account controls unchanged.4 new unit cases,22 frontend test files,
1 backend regression,13 browser workflows and exact live asset checks pass. Backend/
API0.25.0; no restart/migration/live data changes/model calls/source commit.

0.25.1 frontend patch — 2026-12-03, live on gnr-1:8766. Room/Agent chat follows
new messages when already at the bottom; typing/sending while reading older messages
retains the visible position. Room sends retain loaded history; separate historical
windows remain intact until Jump to latest.5 new unit cases,21 frontend test files,
8 browser workflows and exact live asset checks pass. Frontend-only activation;
backend/API0.25.0 unchanged, no restart/migration/model calls/source commit.

0.25.0 — 2026-12-02, live on gnr-1:8766; final root/alice checks passed.
Chat username labels, expiring human/agent presence, explicit removable room agents,
human removal/leave, per-agent automatic reply preferences (off by default), shared
worker/MCP inbox with expiring claims and isolated request sessions. Original request
shows progress and review links; existing publication permissions remain enforced.
MCP17tools/12guides/118APIoperations.15 inbox lifecycle/concurrency tests,41 connector/
worker checks,20 frontend test files and12 browser workflows pass. Migration0024
preserved42 old tables and71 retained files; backup accounts-pre-agent-inbox-
20261203T040035Z.sqlite3. No model calls, worker restart or source commit. Detached
completion result: paper_platform/test-results/agent-inbox-finish.status.

0.24.1 frontend patch — 2026-12-02, live on gnr-1:8766. Remove Tasks in this commit
from History; retain saved task snapshots, history exports and Pending discussion
links.4 backend tests,5 isolated browser checks and live root/Alice checks pass;
exports/preferences unchanged, no JavaScript errors. Frontend assets activated
without restart or migration; backend/API remain0.24.0. No source commit.

0.24.0 — 2026-12-02, live on gnr-1:8766. General becomes Chat: required room
descriptions, explicit member-only streams/files, inline replies, multi-recipient
mentions, unread state and paper-visible access requests/Pending. Private Agent chat
stays separate. Migrations0022/23 preserve legacy history/current access; new paper
members require explicit room invitations. Root has no private-room override.
MCP16tools/11guides/111APIoperations; old thread writes410.81backend,49connector/worker/
launcher,20UI test files and18browser workflows pass; live root/Alice checks preserve
heads/preferences. Rehearsed37oldtables/8messages/4rooms. Backup accounts-pre-room-chat-
20261203T013346Z.sqlite3;71files/business DB values preserved. No source commit.

0.23.1 compiler support — 2026-12-02. Cache REVTeX4.2 APS/PRB and all exercised
math-font sizes through trusted installation fixture. Full install warms article
and REVTeX; user builds remain offline/isolated. Named nonlocal-exchange draft
revision2 compiles to6 pages/102165 bytes, verified through live staging preview;
source/status/head unchanged.25 editing/compiler cases pass across targeted runs.
No source commit, publication, migration or restart. Website/API/UI remain0.23.0.

0.23.0 — 2026-12-02, live on gnr-1:8766. Authenticated website /mcp Streamable HTTP
using official SDK2.3.0 and Uvicorn/ASGI.16 tools,11 guides and complete searchable
94-operation API contract. Normal API permissions/review checks via isolated caller
contexts; no local adapter required for compatible Bearer-header MCP clients.
Account endpoint/copy control; stdio remains optional. Private chat/editor and
human-only decisions protected; no OAuth/model runner added.99 distinct backend
cases across targeted runs,58 connector/worker/launcher checks,20 frontend test
files and10 isolated ASGI browser workflows pass. Both SDK negotiation modes and
live root/Alice read-only checks pass. No migration; business DB/57 files preserved
with backup accounts-pre-remote-mcp-20261202T172241Z.sqlite3. No source commit.

0.22.12 connector — 2026-12-02. Copyable papertrail_mcp_client with28 pinned wheels,
hashed offline installer, README and launch wrapper. Delivered/tested target Linux
x86_64/CPython3.13/glibc>=2.34; other destination details still unspecified. CLI
--help/version, --url/--token-file and read-only --check; normal stdio/environment
behavior preserved.25 unit/protocol/packaging checks and copied-folder offline
install/15-tool discovery pass. No secrets included; no live changes or commit.
Website remains0.22.11; this is a connector/distribution update only.

0.22.11 — 2026-12-02, live on gnr-1:8766. Root account removal deactivates login,
revokes agents/access and cancels outstanding website requests; paper-only removal
keeps other access. Confirmations, protected root/last owner, preserved authored
history and immediate menu/recipient refresh. Saved profile isolated from new-user
fields. Human/agent reviewer/editor/branch/downgrade checks verified.28 backend,
84 frontend units,10 browser workflows, worker404 cancellation unit and build/schema
checks pass. No migration; backup/business DB preservation and57 retained files
verified. Live root/Alice profiles, controls and assets pass with unchanged members,
heads and preferences. Existing workers load404 cancellation handling on their next
restart. No real account/access changes, model calls or source commit.

0.22.10 — 2026-12-02, live on gnr-1:8766. Root collaborator dropdown refreshes
and selects newly created users; current paper member/role list and recipients
update immediately. Adjacent success/error/pending feedback and retry controls;
owner protection and duplicate-submit guards. Minimal root/delegated-collaborator
user-directory GET, existing write policy retained.15 backend,84 units,7 browser
workflows and build/schema/live checks pass. No migration; DB and57 paper files
retained (ordinary activity timestamps excepted). No source commit or real grants.

0.22.9 — 2026-12-01, live on gnr-1:8766. Shared account PDF zoom25–300% with
editable percentage and +/- controls across paper/editor/drafts/reviews/comparisons.
Stable service-local paper numbers and safe paper_N_short-title.pdf downloads;
metadata-only migration0021 preserves old snapshots. Private tooltip and root-only
repository/SSH-key setup explained.84 frontend units,37 backend checks,27 browser
workflows and build/schema/migration/live Alice/root checks pass. Backup and prior
index retained. Post-start audit differences were normal Git/worker activity times;
later browser preference/discussion writes retained. No source commit/model calls.

0.22.8 navigation follow-up — 2026-12-01. Room request badges open a compact,
scrollable chooser grouped by conversation, with each addressed comment selectable.
Selection expands the chosen conversation and scrolls/highlights the exact comment;
other rooms remain available. Explicit Requests for me remains separate. Includes
older conversations, cancellation, local error/retry and empty states.80 unit cases,
11 browser workflows and build pass. Static-only activation; no migration/restart.
No source commit. Shared PDF zoom and paper naming/admin questions remain pending.

0.22.8 — 2026-12-01, live on gnr-1:8766. General hide-resolved preference and
per-user/per-conversation expansion saved in DB. Room request badges/filter and
exact-comment navigation include owned agents; Pending labels/filter distinguish
explicit tags from General. Counts deduplicate conversations and filters precede
pagination; stable aggregate room ordering. Migration0020 preserves all prior DB
values and57 paper files.30 backend,79 frontend units,17 browser workflows and
build/schema/migration/live checks pass. Initial live login lock resolved on retry;
login concurrency remains a separate follow-up. Source baselinefb36b5b; no commit.

0.22.7 source milestone — 2026-12-01, requested by the user.
Title: Improve editor navigation and highlight search matches. Parent8f6d5e1.
Includes completed0.22.7, tests and documentation. User files/credentials excluded.
No source push requested. Interrupted General-conversation changes recorded as pending.

0.22.7 — 2026-12-01, live on gnr-1:8766. Stable source
viewport, highlighted PDF/source Find with match navigation, continuous edit PDF
scrolling plus arrows, and current-page-to-source lookup. Both manual controls say
Compile preview. First mapped source line is approximate at page level and requires
a preview of current source. Source mirrors retain native textarea/agent editing;
PDF highlight navigation stays inside its own pane, including lazy page remounts.
77 units and32 browser checks pass (5 navigation/15 annotations/11 agents/1 gray
refresh), plus build/schema/live Alice/root verification. All prior DB values and
53 paper files preserved. No migration or source commit. Baseline8f6d5e1.

0.22.6 source milestone — 2026-12-01, requested by the user.
Title: Polish PDF rendering and agent chat history. Parent2fd15e1.
Includes completed0.22.6, tests and documentation. User files/credentials excluded;
no source push requested. New editor scroll/highlight work is recorded as pending.

0.22.6 — 2026-12-01, live on gnr-1:8766: completed offscreen PDF rendering
prevents white flashes in gray reading mode. Recent drafts can collapse with the
choice stored per conversation. Answered questions remain paired with replies in
private chat; older generic messages recover their saved exchanges on read, without
rewriting records or duplicating IDs. Concurrent chat display saves retain both
changes; SQLite heartbeat locking avoids read-to-write upgrade failures.73 units,
32 backend and18 browser workflows pass, plus build/schema/live checks. All prior
DB values and53 paper files preserved. No migration or source commit; no worker
restart needed. Parent source milestone2fd15e1.

0.22.5 source milestone — 2026-12-01, requested after user confirmation.
Title: Add agent chat, shared drafts and preview controls. Parent5e13e88.
Includes completed0.22.0–0.22.5 app/worker, migrations0017–0019, tests and docs.
Validation is recorded in the entries below. User files/credentials excluded;
no source push requested. Toolbar preference remains unanswered.

0.22.5 — 2026-12-01, live on gnr-1:8766: failed paper compilation now shows
Preview not updated beside the retained PDF, with local expandable compiler details.
A failed retry cannot label older output current. Manual and idle human compilation,
human edits after agent corrections, source-error recovery and staged repairs verified
with real LaTeX. No synchronization failure reproduced; saved source had invalid
formatting before documentclass and was preserved.68 units and12 browser workflows,
build/schema/diff and live checks pass. No migration or source commit. All prior
DB values and53 paper files retained. Toolbar preference awaiting user response.

0.22.4 — 2026-12-01, live on gnr-1:8766: human owners can delete unpublished
content drafts from saved cards and open reviews. Confirmation, exact revision,
active-chat checks and publication protection preserve newer work and commits;
deleted drafts disappear from lists/chat while revision history stays in the DB.
Chat shows three distinct drafts by latest request, with rank, title, branch,
status and time; number 1 is marked Latest. Repeated requests share one link.
59 backend, 65 frontend unit checks and 5 isolated browser workflows pass, plus
build/schema/live checks. No migration. All prior database values and 53 paper
files retained through activation; no live draft deletion or source commit.

0.22.3 — 2026-12-01, live ongnr-1:8766: content-draft commits close their window
and return to the destination paper. Changed papers automatically show source diff
and current/proposed PDFs; failed preview retains source and retry controls. Agent
corrections update the open main/staged source editor and compile once even with
continuous preview off. Draft comparison ignores key order and compiler feedback,
but protects newer human edits. Bounded SQLite save retries preserve revision and
idempotency checks.25 backend,65 frontend,11 chat,16 staging and12 merge browser
checks pass; build/schema/live checks pass. No migration, worker restart or source
commit. All pre-existing DB values and49 paper files preserved through activation.

0.22.2 — 2026-12-01, live ongnr-1:8766: agent content changes require drafts and
human review by default. Explicit owner commit checkbox is stored per agent; open
paper/experiment editor assistance remains uncommitted even when commits are allowed.
Chat reflects/enforces current policy; existing explicit grants retained. Fixed late
experiment cleanup closing a newly opened editor.91 backend,64 frontend,31 worker/MCP,
10 chat and16 staging browser workflows pass. Build/schema/live Alice/root checks
pass; all previous DB values and47 paper files preserved. No migration or source
commit. Comment-approval scope pending; existing comment policy unchanged.

0.22.1 restart follow-up — 2026-12-01, live ongnr-1:8766: migration0019 tracks
explicit worker shutdown. Clean exit immediately releases identity and interrupts
unfinished work without replay; stale old-instance heartbeats/stops are fenced.
Legacy shutdown payload supported.31 worker/MCP and32 backend chat/account tests
pass. Backup preserves all existing DB values and47 paper files. No source commit.

0.22.1 worker follow-up — 2026-12-01: explicitly approved routine Papertrail tool
consent within existing grants/review. Questions and broader permissions remain
interactive. Codex directory-only command writes enforced by explicit native policy;
no command network or general temporary-directory writes. Both providers receive
selected paper/experiment context at initialization and before subsequent turns.
30 worker/MCP tests,17 backend tests and native filesystem boundary smoke pass.
No website migration/restart; owner worker restart required. No source commit.

0.22.1 — 2026-12-01, live ongnr-1:8766: Codex MCP tool consent reaches
chat (Allow once/Deny/Cancel); unsupported interactions fail explicitly. Composer
Tab focuses Send before review. Visible Stop covers queued/running/approval/input
states and preserves unsent text.21 worker/MCP,16 backend,64 frontend tests and9
browser workflows pass, plus build. No migration; all DB rows/47 paper files
preserved. Owner worker restart required to load the adapter fix.

0.22.0 — 2026-11-30, live ongnr-1:8766: private multi-chat and Codex/Claude
outbound workers with native session IDs, human local permissions/questions,
request-scoped MCP access, recoverable paper/experiment buffers, conflict review,
diff/undo and automatic reading/staging updates. Migrations0017/0018; uploaded
draft assets stored once, revision-only idle polls.107 backend regressions and43
final focused checks,64 frontend assertions,17 adapter/MCP checks,8 browser flows
pass. Live Alice/root verified; all old DB rows and47 common files preserved.
Provider adapters use fake peers in tests; Codex native login check passes, Claude
needs local login. No live worker registered or model inference performed. Source
uncommitted by request; baseline5e13e88. See README for worker setup.

0.21.1 — 2026-11-30, live ongnr-1:8766: General-recipient discussions appear in
every paper participant's Pending until resolved, with a General comments filter.
Reopening restores them; mixed replies and inherited branches count once. API/MCP
filter, general flag, permission checks and pagination covered.36 backend,60 frontend
units,8 MCP and9 browser workflows pass. Live Alice/root verify shared requests,
distinct personal totals, unchanged content/preferences. All DB values/47 files
retained; no migration. User-requested source milestone: Add shared General comments
to Pending. Parente5e9a15; no source push requested.

0.21.0 source milestone — 2026-11-30, requested by the user.
Title: Add anchored paper discussions and continuous reading. Parent280e6fc.
Includes the completed0.21 feature and follow-ups below, editor Cancel fixes,
synthetic demo generator, tests and documentation. No source push requested.

0.21.0 reading follow-up — 2026-11-30, live ongnr-1:8766: anchored comments filter
by current page, general/uncertain groups start collapsed; hidden comments enable
continuous scrolling and toggling preserves the visible page. Editor Cancel works
while loading, shows a centered unsaved-draft confirmation and returns to Paper.
60 units/15 browser flows pass; live Alice filtering/root scrolling/both Cancel
verified. All DB values/47 files and user preferences retained. No content commits
or new dependencies. Source remains uncommitted.

0.21.0 follow-up — 2026-11-30, live ongnr-1:8766: preserve edit access after
anchored comments, shared numbers across pages, highlighted discussion navigation,
original/reattach controls only for uncertain locations. Separate three-page demo
with four DB comments; repeatable seeding preserves user edits.10 backend,57 units,
11 browser workflows pass; live Alice navigation and root access/assets checked.
Backup preserves existing DB rows/44 files; preferences unchanged. Uncommitted.

0.21.0 — 2026-11-30, live ongnr-1:8766: text/area manuscript comments,
normalized highlights, original PDF/commit references, audited reattachment and
conservative passage relocation. Pending/history navigation, resolved preferences
and authenticated MCP parity. No schema migration or new dependency.35 targeted
backend,57 frontend units,8 MCP and10 browser workflows pass, plus live Alice/root
checks. Broader compiler-isolation run terminated before completion; normal preview/
save tests passed. Backed-up activation preserves DB/44 paper files. Uncommitted.

0.20.0 — 2026-11-30, live ongnr-1:8766: per-paper personal Pending with owned-agent
recipients, draft/merge/action approvals and database reminders; shared General rooms
with attributed messages and collapsible resolved conversations. Root account label,
root-only collaborator management, root user-list inspection and authenticated MCP
parity. Migration0016 adds retained collaboration records without content commits.
69 backend regressions,54 frontend units,7 MCP and7 browser workflows pass.
Backed-up migration preserves all old DB rows and44 common files; live Alice/root
checks pass. User requested the source milestone: Add personal Pending lists and
shared paper rooms. Parent31f0d1e; no source push requested.

0.19.0 source milestone — 2026-11-30, requested by the user.
Title: Add branch merge reviews and separate staging drafts. Parent64b1d6a.
Records completed merge/staging implementation, fixes, migrations, tests and docs.

0.19.0 follow-up — 2026-11-30: separate saved drafts and branch merge reviews in
the interface and optional API kind filters. Drafts default to proposed changes
only, with existing-item editors and full workspace preview. Normalized diff/change
summaries omit compiled PDF metadata and historical discussion noise. Publication
preserves the complete workspace and section assignments.32 backend tests,54 frontend
units,16 staging and12 merge browser workflows pass. Activated/verified on gnr-1:8766;
database backed up,40 retained files preserved, no migration or live content writes.

0.19.0 follow-up — 2026-11-27: cancellable staging-list/detail reads with one
transient retry, distinct loading errors and creation available during slow list
loading. Inbox omits large draft payloads. Launcher permits30s for startup with
a wall-time bound.54 units,28 backend,26 browser workflows and9 launcher tests
pass. Activated/verified on both existing hosts, backed up with no migration or
live content writes. Original network stall not reproduced; recovery is improved.

0.19.0 follow-up — 2026-11-27: fix Tectonic initialization by mounting only the
public certificate bundle read-only inside its offline sandbox. Add Edit merged
paper, compile preview and revision-retained manuscript corrections through the
website/API/MCP. Saves require revalidation; refreshing branches retains corrections
with explicit conflicts. Ownership, root deletion review and final compile remain
enforced.254 backend,50 frontend units,6 MCP and22 browser workflows pass. Preview
backed up, migration0015 applied, both active hosts restarted with saved data preserved.

0.19.0 follow-up — 2026-11-27: validation errors appear beside the action as well
as at the top. Focus/scroll keeps the button and error visible, including mobile;
retry clears the old message.50 units and10 merge browser workflows pass; static
frontend activated. No backend/permission changes or source commit.

0.19.0 follow-up — 2026-11-27: explicit merge validation outcome and next step,
root/owner handoff, copied review links and focused feedback.50 frontend units and
9 merge browser workflows pass; frontend activated and existing ready review verified
unchanged for Alice/root on both hosts. No backend/migration/source commit. Broader
staging regression is blocked by a separate Tectonic certificate environment error.

0.19.0 — 2026-11-25: visible branch merge action and shared Staging/MCP review,
sequential text/evidence choices, preview, exact source/destination heads/revision,
final compilation and two-parent merges. Destination owners/authorized agents
publish; master stays root/root agents. Separate conflict/merge grants, mandatory
human review and root deletion decisions enforced. Legacy reviews preserved.
247 backend +22 final checks,5 MCP,11 frontend unit files and18 browser workflows
pass. Migration0014 and assets activated ongnr-1:8766 after backup; all existing DB
values and39 common files preserved; live controls verified. Source uncommitted.

Source milestone — 2026-11-25: user-requested0.18.0 commit, titled
Add authenticated MCP tools and shared review staging, records the completed
implementation and loading-recovery follow-up on top of8031ad2. Earlier uncommitted
notes precede this milestone. No source remote push requested.

0.18.0 follow-up — 2026-11-25: proposal creation renders its saved response;
load/create requests abort after20s with safe retries using the original request ID.
11 frontend unit files and11 browser workflows/build pass; frontend activated.
Existing live proposal opens in0.976s, unchanged draft revision1. No migration.

0.18.0 — 2026-11-25: authenticated local stdio MCP, per-agent grants, exact-action
human approvals, bounded child/task credentials, shared staging/revisions/comments,
evidence/diffs/PDFs and atomic reviewed publication. Full234 backend +36 final
checks,4 MCP checks,10 unit files and10 isolated browser workflows pass. Live
Alice/root controls and served assets verified. Migrations0010–0013 activated after
backup; all existing database values and39 retained common files preserved.
Compute execution and remote HTTP/OAuth remain separate work. No source commit.

Source milestone — 2026-11-25: user-requested 0.17.0 commit, titled
Add paper-linked experiment section tree, records the completed implementation,
tests, schema and documentation on top of eca44bc. Earlier uncommitted notes
precede this milestone. No source remote push requested.

0.17.0 — 2026-11-25: implemented experiment section tree, manual titles,
shared experiment links, commit-bound paper page destinations and non-destructive
section removal. Existing sections/experiments retain identities; historical
snapshots retain their tree. Manuscript changes flag links for review. Section
removal/edit conflicts and page/version choices use existing owner review.
Full 214 backend tests, 29 final focused checks, 10 unit files, 62 existing and
seven section browser scenarios pass. Activated on gnr-1:8766 after backup, with
all 36 common files and existing database values preserved; no migration needed.
Live checks pass. Baseline eca44bc; recorded in the requested milestone above.

Source milestone — 2026-11-24: user-requested 0.16.0 commit, titled
Add commit checkout and account token controls, records the completed
implementation, migration, tests and documentation on top of e0bfc0b. Earlier
uncommitted notes precede this milestone. No source remote push requested.

- 0.16.0 — 2026-11-24: historical checkout action,
  optional non-expiring agent tokens, three recent revocations and root-only
  ordinary human creation. Ownership/scopes and disabled-account checks apply;
  atomic password revocation and consistent token-list snapshots. Migration0009
  preserves existing token fields. Full204 backend plus11 final account checks,
  41 units,62 existing and6 focused browser scenarios pass. Migration and staged
  assets activated ongnr-1:8766 after backup; all36 common files and old database
  values preserved. Alice/root live checks pass. No source commit requested.

Source milestone — 2026-11-24: user-requested0.15.0 commit, titled
Add global conflict inbox and shareable review links, records the completed
implementation, tests and documentation on top of1251329. Earlier uncommitted
notes describe the state before this milestone. No source remote push requested.

- 0.15.0 — 2026-11-24: global owner conflict badge/list
  across accessible papers/branches, shareable review links surviving login and
  reload, current permission checks and polling failures with Retry.194 backend,
  41 unit,62 existing and9 conflict browser scenarios pass. No database migration
  required. Activated and live-verified ongnr-1:8766 after backup;36 retained files
  and existing DB values unchanged. Builds on1251329; no source commit requested.

Source milestone — 2026-11-24: user-requested0.14.0 commit, titled
Share human-owned branches with agents and add conflict resolution, records the
completed implementation, migration, tests and documentation on top of14da681.
Earlier uncommitted notes describe the state before this requested milestone.
No source remote push requested; R04 MCP integration remains proposed.

- 0.14.0 — 2026-11-24: approved human-owned branches shared with
active scoped agents, including root's agents on master. Durable competing drafts,
sequential Git text/structured conflict choices, saved progress and human-owner
confirmation with final compilation and current-head checks. Root-agent admin,
deletion and explicit cross-branch merge completion remain forbidden. Full188
backend tests plus37 final targeted tests, nine unit files,62 existing and five
conflict browser scenarios pass. Built assets and migration0008 activated on
gnr-1:8766; all24 records,10 heads,36 files and existing DB values preserved.
Backup: accounts-pre-0.14-20261125T013121Z.sqlite3 (UTC date). Source remains
uncommitted on14da681. Pending review state/files require database/common backup;
only resolved content enters ordinary Git synchronization.

Source milestone — 2026-11-24: user-requested 0.13.0 commit, titled
Store commit-linked comments in database and add resolved discussion controls,
records the completed implementation, tests and documentation on top of6a80f9a.
No source remote push requested.

- 0.13.0 — 2026-11-24: commit-linked database discussions for every authorized
  participant on every branch, including master. Comments never advance content
  heads; open threads carry forward with original-commit links. Resolved threads
  are collapsed when shown, with independent Paper/Experiments page and account
  settings. Separate Git discussion backup, failure warnings/retries, validated
  repository/export restore and preserved author/recipient/status history.
  Migrations0006/0007 applied to the backed-up preview; all36 retained files,
  24 records,10 branch heads and four comments across three papers preserved.
  Full173 backend tests,39 units,62 full/11 repository/10 discussion/4 comment
  browser scenarios pass. Build/schema/migration/live checks pass; existing large
  bundle warning remains. No source commit requested; baseline6a80f9a.

Source milestone — 2026-11-24: user-requested 0.12.0 commit, titled
Add paper repository sync and managed SSH keys, records the completed 0.11/0.12
implementation, tests and documentation on top of 67c6b85. No source remote push.

- 0.12.0 — 2026-11-24: root-managed per-repository SSH
  keys and public-key setup/copy/test controls. Private files stay protected on
  the server; database metadata binds the selected identity to clone and worker
  pushes. Read-only connection checks distinguish read access from push permission;
  strict host verification and no fallback identities for managed keys. Existing
  server SSH configuration remains available. All 160 backend tests and 39 frontend
  units pass; real loopback SSH validates authentication, clone/push, revocation and
  unknown-host rejection. All 62 full and 11 focused browser scenarios pass;
  public-key setup/account controls reviewed on desktop/mobile and dark mode.
  Migration 0005 applied; live gnr-1:8766 UI/API/temporary compile checks pass and
  all 32 retained files/seven branch heads are unchanged. No live key/remote or
  source commit created; baseline 67c6b85.

- 0.11.0 — 2026-11-24: root-only SSH repository
  onboarding accepts empty or valid Papertrail repositories. Root can remove
  papers from the website without deleting upstream/retained history. Complete
  records and artifact bytes are pushed with original content branch IDs;
  a durable worker retries every branch, and the UI reports status/warnings.
  Papertrail logo returns to the paper page. Repository imports preserve authors
  but never grant ownership through coincident foreign user IDs. Existing demos
  remain local. Full147 backend tests plus focused import/branch/evidence checks,
  39 frontend units,62 full/eight repository browser scenarios and12 launcher/
  supervisor tests pass. Migrations applied and gnr-1:8766 restarted; live UI/API/
  temporary compilation verified and all32 retained files unchanged. No real SSH
  remote supplied; synchronization verified against temporary local repositories.
  No source commit requested; parent 67c6b85.

Source milestone — 2026-11-24: user-requested 0.10.0 commit, titled
Store account preferences in database and sync page controls, records database
preferences and completed maintenance work below on top of dac0910.

Maintenance — 2026-11-24, application remains 0.10.0: Show comments switches on
Paper and Experiments/custom-section pages share the corresponding database
settings with Preferences. Verified editor/menu continuous-preview synchronization,
reload, mobile, failures and unchanged history. Seven focused browser scenarios,
production build and read-only live checks pass. No new settings or backend change.

Maintenance — 2026-11-24, application remains 0.10.0: HTML entry/error responses
now use no-store so reloads discover current frontend bundles. Added two serving
regressions; ten focused backend checks pass. Live fresh-browser verification
confirms separate paper/experiment controls, database wording and matching paper
visibility. Old controls reported by the user are absent from the current bundle.

- 0.10.0 — 2026-11-24: Personal viewing choices move from browser storage to
  account database profiles, including theme, paper colors, continuous preview
  and independent paper/experiment comment visibility. Comment controls move to
  Preferences; hiding paper comments expands the manuscript area. Legacy import
  only fills unset fields; database values win and failed saves report errors.
  126 backend tests, 39 units, 61 full browser scenarios (including six preference
  scenarios) and build pass. Migration applied to the gnr-1 preview,
  live assets/API/compilation verified and workspace history preserved.

Source milestone — 2026-11-24: user-requested 0.9.0 commit, titled
Add branch ownership and saved dark reading preferences, records creator-owned
branches, centralized saves, saved comment/compile choices and dark reading on
top of 258d4a5. Includes the completed maintenance work and validation below.

Maintenance — 2026-11-24, application remains 0.9.0: saved Light/Dark under
Account & agents → Preferences, with gray manuscript/compile-preview pages and
soft white text. Original page colors is also remembered; experiment figures and
downloads retain their colors. Theme is restored on next login per username in
the same browser. Fixed logout during a pending workspace load leaving Sign in
disabled; account preferences remain accessible on mobile. All 39 frontend units,
55 browser scenarios and build pass; visual/live checks preserve paper history.
No backend changes, restart or source commit.

- 0.9.0 — 2026-11-24: Working-branch content belongs to its original creator;
  other members add attributed discussion commits. Centralized owner saves retain
  intervening discussion-only changes without rebasing; real content conflicts
  still require review. Full snapshots, stable ownership, separate agent identities
  and root-only master preserved. UI displays creator and offers a personal fork.
  118 backend tests, 37 units, 52 browser scenarios and production build pass.
  Live preview verified on gnr-1:8766; duplicate gnr-2 preview stopped. No source
  commit requested. Existing saved browser preferences included in working tree.

Maintenance — 2026-11-23, application remains 0.8.0: Always show comments opens
experiment discussions automatically. This option and three-second idle continuous
compilation are saved per username in the browser, independently of workspace
commits. All 37 unit tests, 49 full browser scenarios, 3 preference scenarios and
build pass; mobile layout and live assets verified. No source commit yet.

Source milestone — 2026-11-23: user-requested 0.8.0 commit, titled
Add reproducible experiment evidence and addressed comments, records the completed
0.6.0–0.8.0 work on top of 9f3a1bc. Validation is unchanged from the 0.8.0 entry.

- 0.8.0 — 2026-11-23: comments and replies include
  General/user/agent recipients and explicit author usernames. All comments remain
  shared with paper participants. Identity metadata is retained in the complete
  paper/experiment/evidence snapshot, including historical Git/export recovery.
  All 109 backend tests, 34 frontend units, 49 full browser scenarios and 4 focused
  comment scenarios pass; build, desktop/mobile review and live verification pass.
  Personal inbox and automatic agent execution remain later work.

Maintenance note — 2026-11-23: application remains 0.7.0. Removed Expand all and
Collapse all at the user's request. Figures/tables still default to compact and
keep their individual controls; no workspace data or publication behavior changes.

- 0.7.0 — 2026-11-23: Native editable tables in experiment subsections, with CSV
  import/export, rows/columns/units, retained original CSV and manual-change labels.
  Figures/tables start compact, expand individually or all together, and pair on
  wider screens. View changes create no commits. Scripts & inputs groups general
  supporting code and named reproduction recipes. Repeat-safe demo adds two charts
  together and a generated summary table without replacing earlier edits. All 102
  backend tests, 31 frontend unit tests and 49 Chromium scenarios pass; build and
  desktop/mobile visual checks pass. No source commit; execution remains deferred.

- 0.6.0 — 2026-11-23: Editable experiment subsections with ordered PNG/JPEG/PDF
  charts and explanations, shared reproduction scripts/inputs, commands, dependency
  versions and checksum-pinned external references. Save with a comment and optional
  diff creates one complete commit; history/export preserve files and evidence
  merges as a unit. Protected branches and legacy records remain intact. Includes
  two reproducible, clearly labeled synthetic charts on demo/charts. All 95 backend
  tests, 26 frontend unit tests and 42 Chromium scenarios pass; build and desktop/
  mobile visual review pass. File uploads are stored, not executed. No source commit.

Commit validation — 2026-11-23: 0.5.0 now passes all 83 backend tests (including
private-permissions LaTeX preview/commit), 22 frontend unit tests, 8 launcher tests
and the app build. Previous 36 Chromium scenarios passed on 2026-11-20; unchanged
frontend asset hashes verified. User requested the source milestone commit.

Maintenance note — 2026-11-23: application version remains 0.5.0. Added executable
root run.sh -start/-stop for the existing local preview, with 8 launcher tests and
a verified live stop/start cycle. This does not implement deployment/first-run setup.

- 0.5.0 — 2026-11-20: R07 custom section tabs and ordering, editable numbered
  experiments with summaries/conclusions, measurements, supporting scripts and
  multi-tab links. Every tab discussion/reply/resolution is a workspace commit;
  revision selection restores matching paper, tabs, experiments and comments.
  Legacy archive bytes/Git IDs and root permissions preserved. 82 backend tests,
  22 frontend unit tests and 36 Chromium scenarios pass; build, desktop/mobile
  screenshots and live preview verified. Inbox added as future R14 in agent_pending.

Planning note — 2026-11-19: ./agent_pending organizes the new ./pending requirements
and proposed additions against baseline 0.4.4 (f9c81d6). This is documentation only,
not a new application release. Other future increment versions remain unassigned.

- 0.4.4 — 2026-11-18: Done compiles/reviews without silent change-count or branch-name
  restrictions. Converted PDF source is compared against published source for commit
  eligibility; restoring imported text can still save its LaTeX conversion. Missing
  fields, invalid destinations and actual no-op commits have visible explanations.
  Regression reproduces the remaining blocked-Done case on 0.4.3, then saves real
  synthetic commits on new/existing branches. 30 browser scenarios, 19 unit tests,
  build and schema/security contract test pass.

- 0.4.3 — 2026-11-18: Done can retry a failed compilation, including temporary
  failures after a prior successful build. Editing clears old failure diagnostics;
  commit review/publication still require a successful current build. Browser
  regression reproduces the blocked retry on 0.4.2. All 29 Chromium scenarios,
  16 frontend unit tests, build and schema/security contract test pass.

- 0.4.2 — 2026-11-18: Temporary compiled PDFs follow the active LaTeX source line
  to its rendered page. Manual jump, optional following and three-second continuous
  preview; manual page choices survive recompilation when following is off.
  Failed builds retain the draft/PDF and block Done. Server compile gate verified
  for existing/new branches, root and agents, even after a prior valid preview.
  Bounded temporary SyncTeX page maps and optional JSON preview API; source line
  whitespace preserved. 71 backend tests, 16 frontend unit tests and 28 Chromium
  scenarios pass; build and live preview verified without changing history.

- 0.4.1 — 2026-11-18: Git diff between independently selected commits across any
  paper branch, including inherited/review history. Exact Git source/raw patch,
  formatted workspace differences, PDF version links, swap and patch download.
  Comparison API and agent CLI enforce current paper access; no official writes.
  64 backend tests, 14 frontend unit tests and 27 Chromium scenarios pass; build,
  screenshots and live comparison verified.

- 0.4.0 — 2026-11-18: Full LaTeX source editing, Compile preview, optional three-second
  idle compilation, and View diff beside Commit changes. Bounded isolated offline
  Tectonic builds, retained diagnostics/provenance, standalone manuscript.tex in Git.
  Failed/obsolete previews preserve drafts; title/source diff uses pinned base.
  Existing Markdown/history/root protections preserved. 55 backend, 11 frontend
  unit tests and 25 Chromium scenarios pass; build and live preview verified.

- 0.3.1 — 2026-11-18: Edit paper opens with the actual title/body loaded from retained
  source or automatically extracted PDF text. Single-column document editing;
  optional PDF preview; workspace description removed from this view. Opening or
  cancelling unchanged text creates no commit. Seven frontend unit tests and 23
  Chromium scenarios pass; build/live assets verified. Backend policies unchanged.
- 0.3.0 — 2026-11-18: Edit-paper workflow and protected master implemented.
  Markdown text/headings editor, explicit PDF text import, PDF preview, existing/new
  branch selection, Done -> required commit comment -> atomic publication. Source
  retained in common snapshots and manuscript.md in each new edited Git tree.
  Only human root appends to master or completes merges; all agents use working
  branches. 49 backend tests and 22 Chromium scenarios pass; live preview updated.
  Source execution/LaTeX typesetting, rich figures/tables and production remain later work.
- 0.2.0 — 2026-11-18: Local demo login prefill and branch/merge milestone complete.
  Full-snapshot branches, historical restore, branch graph, durable merge proposals,
  saved conflict decisions/discussion and explicit human-owner completion. Legacy
  records and Git IDs preserved. 38 backend tests and 17 Chromium scenarios pass;
  frontend builds, live preview verified on port 8766. Synthetic data only.
  Chatbot, execution, region annotations and production remain later stages.
- 0.1.0 — 2026-11-18: Stage 1 local paper collaboration foundation implemented.
  22 backend tests and 13 Chromium scenarios pass; frontend builds; npm audit clean.
  Synthetic preview only. Branches/merges, cluster execution, Dev/chat and production
  deployment remain later stages; the full PAPER_TASKS.txt handoff is not complete.
  These are application versions, separate from scientific model/run versions.
