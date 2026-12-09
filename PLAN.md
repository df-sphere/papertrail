# Paper platform plan

## 2026-12-09 — Recover unused installer destinations — 0.31.1 implemented/packaged

Purpose: a failed attempt at a placeholder directory must not block the real path.

- [x] Trace saved destination written before directory creation in bootstrap.
- [x] Recover unused old destinations on explicit path change; add --fresh for
  restarting unused setup choices without removing files or bypassing mount checks.
- [x] Record successful reservation; preserve started/installed/legacy state.
- [x] Add isolated recovery/refusal tests and document help/retry behavior.
- [x] Run installer regressions, refresh patch metadata/schema, and verify package.
- [x] Log final results and requested source checkpoint: Fix stale installation
  destinations and add safe fresh setup. No push or destination deployment requested.

Validation:133 installer regressions+1 health check pass; frontend/typecheck, schema,
Python3.9/shell/help and package compatibility0.28/.29/.30/.31 pass. No migration.
158-file package retained; see SUMMARY for hashes. No access to amrnd; user must
update that source checkout before using the corrected installer or --fresh.

## 2026-12-09 — Selectable destination and interrupted-install recovery — 0.31.0 implemented/packaged

Purpose: keep software/data/cache/backup payloads on chosen large storage and
resume interrupted setup without clearing existing data. User approved scope and
explicitly approved limited0711 service traversal permissions.

- [x] --install-dir flag/prompt and persistent paths/settings; private pinned runtimes.
- [x] Serialized setup, owner/host/mount checks, verified downloads, partial-only cleanup.
- [x] Atomic PG initialization, consistent backup/restore and activation/retry journals.
- [x] Root password, startup/email/ports; real install, retry, upgrade/rollback tests.
- [x] Nonrecursive approved HTTPS traversal; data/keys/passwords/backups stay private.
- [x] Safe service registration/stdin, private execution after UID change, access checks.
- [x] Tests, full help/docs and final immutable0.31 package; prior manifests compatible.
- [x] Requested source checkpoint: Add resumable private-directory installation.

Final validation:110 affected regression tests, frontend/typecheck, syntax/schema and
systemd unit verification. Prior broader runtime/MCP/security tests and real copied
install/upgrade/port/cold restore plus PG interrupted restore passed. No new migration.
158-file package and hashes:paper_platform/test-results/private-install-031/final-package.json.
Source checkpoint requested; no deployment/push. Actual target systemd/NFS/SELinux/publicTLS verification
remains deployment-time work; external ancestor permissions are never changed.
Old amrnd package cleanup requires its DNF inventory; no shared RPM/user/database
removals inferred. Completed legacy layouts are not automatically migrated.

## 2026-12-08 — Native RHEL 9 HTTPS installation and configurable ports — 0.30.0 implemented/packaged

Purpose: run the public HTTPS installer on the user's RHEL9.6 destination.

- [x] Identify both OS allowlists and current Debian-specific provisioning.
- [x] User approved native RHEL9 support and requested interactive port selection/change after install.
- [x] Configure application port, managed/existing proxy mode and post-install port changes.
- [x] Add dependency/service setup and RHEL-specific platform/security checks.
- [x] Retain version-aware upgrades and existing Ubuntu/Debian behavior.
- [x] Add tests, update installer help/deployment docs and validate available targets.
- [x] Review and record requested source checkpoint: Add RHEL installation and configurable application ports.

Implementation approved. Existing local/SSH mode is separate from public HTTPS;
an existing listener on443 must route the hostname instead of being replaced.
Source baseline8397422 / version0.29.0. No destination/root service changes authorized here.
167 checks pass,1 PostgreSQL-only skip; real isolated tmux/HTTP port switching and
rollback/resume/ownership coverage. Frontend/schema/syntax pass; no new migrations.
151-file0.30 package verified compatible with0.28/0.29. Source checkpoint requested;
no live upgrade or push.
Destination-only validation remains: RHEL package repositories, systemd, enforcing
SELinux and public certificate issuance. External proxies require applying the
generated route; public port443 and DNS remain unchanged by --set-port.

## 2026-12-08 — Portable client-agent and release maintenance — 0.29.0 complete

Purpose: distribute the dedicated worker with client_agent.sh, dependencies and help;
resume its selected chat by default and document compatible repository maintenance.

- [x] Audit adapter bundle, worker journal/startup, runtime adapters and release checks.
- [x] Verify local Codex/Claude help/version and official installation/resume documentation.
- [x] User approved the plan; Linux and macOS client targets.
- [x] Package worker, private Python/dependencies, launcher, README and integrity/platform metadata.
- [x] Bootstrap/check the selected provider and authentication without bundling user credentials.
- [x] Persist selected chat/resume identity across restarts; explicit new-session retains old chats.
- [x] Keep distinct website chats and automatic shared-inbox contexts separated.
- [x] Add full help and client/server/runtime compatibility validation and tests.
- [x] Expand root README: version updates, lock files, API compatibility, immutable migrations,
      supported old/new-version tests, release packaging, backups and upgrade/rollback workflow.
- [x] Test fresh copied bundle, repeat startup, explicit new sessions and failure recovery;
      record actual platform coverage and any untested targets.
- [x] Review and record requested source checkpoint: Add portable agent client with persistent sessions.

169 automated checks pass, one PostgreSQL-only skip. Final copied Linux archive
passes offline setup, spaces/relocation, restart/native ID retention, explicit new
session/resume and shutdown with synthetic peers. Fresh source install-only and real
provider --version checks pass. Frontend/schema/syntax/source-integrity checks pass.
Final three archives: paper_platform/.runtime/client-releases/0.29.0 (Linux x86_64,
Linux ARM64, Apple Silicon macOS); only Linux x86_64 executed here. Intel macOS is
unavailable because the locked cryptography package has no Intel wheel.0.29 website
package verified compatible with0.28.0; no migration/deployment/model call. Source checkpoint requested.
Root README now documents maintenance, compatibility, release and restore workflow.

## 2026-12-03 — Two-command installation and optional email setup — 0.28.0 complete

Purpose: clone, ./install.sh, then ./run.sh; both local/SSH and public HTTPS approved.

- [x] Audit and reuse root bootstrap, native deployment, runtime locks and Resend configuration.
- [x] Install prerequisites/dependencies, build, migrate and validate isolated LaTeX; private root prompt, no demo data.
- [x] Preserve accounts/data; enforce source/version/migration compatibility, private backups, interrupted resume and local repair.
- [x] Bare start, stop/restart/status, legacy aliases, readiness and shared-host safeguards.
- [x] Optional email prompts and configure/skip/sender/URL/key-pipe flags; private storage, managed restart, no test mail.
- [x] Complete help and README/deployment instructions for fresh setup, recovery, prerequisites and update limitations.
- [x] Verify real fresh install, interruption recovery, lifecycle, repeat install and compatible patch upgrade.
- [x] Recover from terminal closure and restore existing website on original gnr-2 without changing its credentials/data.
- [x] Review and record requested source checkpoint: Add two-command installation and optional email setup.

77 operational tests pass;42 backend cases (one PostgreSQL-only skip), frontend builds,
actual offline REVTeX, source/data backup and simulated0.28.0→0.28.1 checks pass. Final
CLI-specific suite30/30 passes. Evidence paper_platform/test-results/setup-*. Native
0.28.0 package built and verified against0.27.1; no new migration. Live gnr-2:8766
health0.28.0,47 tables/831 rows retained. Actual apt/systemd/public certificate setup
still needs a supported Ubuntu/Debian destination; no public deployment claimed.
Source checkpoint requested. Existing user files and credential scripts untouched.

## 2026-12-03 — Complete MCP context and recurring request checks — 0.27.1

Purpose: ensure terminal agents and dedicated workers discover every workflow and
read the correct current context while checking for new chat/comment requests.

- [x] Audit all123 API operations, workflow guides, scoped context and worker polling.
- [x] Return selected chat/proposal context in overview; pin branch/base instead of master fallback.
- [x] Expose complete context checklist/all guides, exact schema discovery and monitoring defaults.
- [x] Load live discussion state for each worker request; preserve room/thread/attachment metadata.
- [x] Mark omitted context and add inbox pagination; keep permission/review and no-auto-resolution rules.
- [x] Configurable2-second idle polling,5-second heartbeat and oldest-eligible queue selection.
- [x] Verify MCP/runtime protocol, queue/context/privacy tests and API documentation coverage.
- [x] Build compatible0.27.1 release; back up/migrate/restart current gnr-2 preview.
- [x] Record final results and local-client restart instructions.
- [x] Review and record requested source checkpoint: Complete MCP context and recurring agent request monitoring.

50 protocol/worker checks,56 backend cases,11 HTTP MCP checks and34 deployment checks
pass;9 client-bundle tests and frontend build pass. Live health0.27.1 and frontend
assets verified, unauthenticated MCP/schema rejected. Existing47 tables/831 rows
preserved through previously pending0026 migration. Backup accounts-pre-mcp-context-
20261204T022216Z.sqlite3. Dedicated workers must restart to load updated files;
idle terminal models still need their own scheduler. No real model calls. Source checkpoint requested.

## 2026-12-03 — Requested source checkpoint — 0.27.0

- [x] Review completed security/deployment implementation and prior validation.
- [x] Record requested checkpoint: Harden authentication and add version-aware deployment.

Includes migration0026, tests and documentation. Excludes user instructions,
unrelated files, credentials and runtime artifacts. No push or deployment requested.

## 2026-12-03 — Password/HTTPS and portable deployment — 0.27.0 implemented

Purpose: validated production configuration and repeatable, version-aware deployment.
User approved native Linux with administrator access, then explicitly requested
compatible patch/upgrade handling. Existing SSH preview remains separate.

- [x] Review password/session/proxy/root setup; reproduce unsafe production flags/hosts/secrets.
- [x] Add strict private configuration, password bounds, concurrent login limits and root recovery.
- [x] Add native Caddy/PostgreSQL services, release packaging and install/start/stop/check commands.
- [x] Track semantic versions, release/migration checksums, supported jumps and interrupted operations.
- [x] Back up stopped database/files before upgrades; restore matching code/data together.
- [x] Test failed migration/resume, no-op installs, corruption, config drift and private backups.
- [x] Verify PostgreSQL0025→0026, retained accounts/preferences/comments, repeat migrate and real dump/restore.
- [x] Verify real HTTPS proxy, sessions/CSRF, spoofed headers, MCP authentication/origin and sandboxed REVTeX.
- [x] Build portable package and test fresh locked dependencies; update documentation/history.
- [ ] On the selected destination: full systemd activation, public DNS/certificate and recovery drill.

Validation:34 deployment/config/supervisor/lock tests;52 SQLite auth/API cases (one
PostgreSQL-only case skipped);47 PostgreSQL auth/account/MCP cases including concurrent
limits;27 email regressions;2 real native integration scenarios;23 frontend unit files
and build. Migration0026 adds login expiry index. Evidence deployment-*,security-*,
native-integration.log in paper_platform/test-results. No live migration/restart or
source commit. Full Ubuntu/Debian service activation is not claimed on this RHEL HPC
host. Current preview remains0.26.2/gnr-2:8766, source baseline d82652a. Moving the old
SQLite preview into managed PostgreSQL is a separate validated data-transfer task.

## 2026-12-03 — Source checkpoint — 0.26.2

- [x] Review completed email/settings, startup ownership and sign-in changes.
- [x] Record the user-requested checkpoint: Add email notifications and tabbed account settings.

Includes validated implementation/tests/docs; excludes user instruction edits,
credentials, unrelated files and runtime data. No push or new deployment.

## 2026-12-03 — Compact account settings — 0.26.2 complete/live

Purpose: remove email password confirmation and show one settings section at a time.

- [x] Remove email-only password input/API requirement, preserve verification and human/session controls.
- [x] Add compact accessible tabs, preserve unfinished forms, keep People/Papers root-only.
- [x] Update schema/docs and test passwordless writes, CSRF and agent/anonymous rejection.
- [x] Check 19 browser workflows and light/dark/mobile layout; activate on current owner gnr-2.

46 backend checks,23 frontend unit files, build/typecheck and exact live asset checks
pass. Existing service had moved from gnr-1 to gnr-2; ownership checks detected this.
No migration, test email, live content write or commit. Evidence settings-* reports.

## 2026-12-03 — Cross-host startup ownership — 0.26.1 launcher patch completed

Purpose: explain and prevent duplicate startup against the shared runtime.

- [x] Confirm gnr-1 is healthy while the user's shell is on gnr-2.
- [x] Add service/worker ownership metadata and launcher checks before spawning/log writes.
- [x] Wait for shutdown, accept double-dash aliases and test stale/held/failing locks.
- [x] Restart existing gnr-1 service and verify real cross-host refusal and health.

23 distinct unit checks and isolated worker smoke test pass. Actual gnr-2 start/stop
name gnr-1 and preserve its log. Website/API0.26.0 unchanged; no DB migration or commit.
Evidence paper_platform/test-results/runtime-owner-*; existing sender setup still pending.

## 2026-12-03 — Email notifications — 0.26.0 implemented and live

Purpose: verified account email and optional comments, Chat tags and task alerts.

- [x] Inspect existing account/preferences/Pending and research delivery providers.
- [x] User approved Resend and proposed scope; request sender domain/URL.
- [x] Add private verified emails, DB preference switches and durable outbox.
- [x] Integrate comments/Chat and Pending tasks, including merge drafts and access rechecks.
- [x] Add supervised delivery, bounded retries, private sender setup and focused links.
- [x] Test verification/permissions/duplicates/retries/UI and document configuration.
- [x] Back up/migrate/activate on gnr-1; verify retained state and exact served assets.
- [ ] Configure verified sender/domain, key and URL; verify real delivery when supplied.

87 distinct backend cases,23 frontend test files,8 browser workflows and14 distinct
launcher/supervisor checks pass across focused runs. Migration0025 retained45 tables/
820 existing rows; email tables empty. Sender inactive; no real email sent. Configuration
via manage.py configure_email or RESEND_API_KEY/PAPER_EMAIL_FROM/PAPER_PUBLIC_URL.
Evidence paper_platform/test-results/email-*. Preserve uncommitted0.25.4 sign-in fix;
no source commit requested. Actual provider delivery remains unverified pending setup.

## 2026-12-03 — Open Paper after sign-out/sign-in — 0.25.4 frontend completed, live

Purpose: start the next signed-in session on the paper main page.

- [x] Find retained tab and merge-request state across sign-out.
- [x] Reset navigation and merge trigger when signing out.
- [x] Verify same-user and account-switch sign-in, merge reopening and shared links.
- [x] Build, activate frontend assets and record verification.

Focused user-requested fix from bf572ba; no backend changes or commit requested.
Five isolated browser workflows and22 frontend test files pass; paper heads unchanged,
no JS errors. Build/typecheck and exact live asset checks pass. Frontend activated on
gnr-1:8766 without restart/migration. Reports paper_platform/test-results/signin-*.

## 2026-12-03 — Compact paper-comment location controls — 0.25.3 frontend completed, live

Purpose: remove duplicate navigation actions and reduce the area-comment card height.

- [x] Confirm both controls open the same highlighted location; number identifies comment.
- [x] Combine number, current page and Show on paper into one inline control.
- [x] Keep location-repair controls together and verify navigation/layout across revisions.
- [x] Build, activate frontend assets and verify the running site.

Focused user-requested change from1525516. Preserve original-location/reattach behavior
for uncertain anchors and responsive wrapping. No backend or stored-comment changes.
All15 annotation browser workflows and22 frontend test files pass; compact control
layout and navigation checked, screenshot inspected, exact live assets verified.
API0.25.0; no restart, migration, model calls or source commit. Reports anchor-controls-*.
User subsequently requested source commit: Compact paper comment navigation controls.

## 2026-12-03 — Source milestone — frontend0.25.2/API0.25.0

User requested a commit of completed application work sincefb36b5b. Reviewed101
source/test/documentation files, existing passing validation and live reports.
Commit title: Add authenticated agent collaboration and private Chat rooms.
Exclude credential scripts, runtime/generated data and unrelated local/user files.
No additional implementation, deployment or push requested.

## 2026-12-03 — Consolidate Chat room removal — 0.25.2 frontend patch completed, live

Purpose: reduce repeated destructive controls and require deliberate target selection.

- [x] Inspect Chat, paper-collaborator and account-removal controls.
- [x] Agree scope: Chat rooms only.
- [x] Replace per-row buttons with selection and confirmation;
      preserve permission rules and verify cancellation/selection/removal flows.
- [x] Build, activate frontend assets and verify the running site.

Approved: one removal entry point in Chat Members, no preselected target, searchable
allowed people/agents, and final confirmation naming username, room and impact.
Paper-collaborator and account-management controls remain outside this task.
4 new unit cases, all22 frontend test files,1 backend permission/revocation test,
9 removal browser workflows and4 agent-inbox regressions pass. Final assets verified
on gnr-1:8766; no restart/migration/live membership changes/model calls/source commit.
Evidence paper_platform/test-results/room-remove-*; API remains0.25.0.

## 2026-12-03 — Preserve Chat reading position — 0.25.1 frontend patch completed, live

Purpose: follow new messages when already at the bottom; preserve a scrolled-up view
when typing or sending, including loaded history. Apply the same rule to Agent chat.

- [x] Preserve message windows when sending and follow after rendering at the bottom.
- [x] Test scrolling, loaded history, delayed sends and incoming messages.
- [x] Build/activate frontend only, verify served assets and record results.

User requested this focused fix. Existing0.25.0 site runs on gnr-1:8766; current
terminal is on gnr-2. No duplicate service, database migration or commit needed.
5 new unit cases, all21 frontend test files and8 isolated browser workflows pass.
Live served assets match the tested build. Backend/API remain0.25.0; no restart,
live content writes or model calls. Evidence paper_platform/test-results/chat-scroll-*.

## 2026-12-02 — Chat presence and agent inbox — 0.25.0 completed, live

Purpose: show people/agents clearly and support addressed work through either agent path.

- [x] Inspect room membership, worker polling/status, agent grants and MCP discovery.
- [x] Confirm room-removal authority and automatic-response scope with user.
- [x] Use usernames in Chat; show human presence and honest worker/MCP activity states.
- [x] Add removable room agent membership, user removal/leave and access revocation.
- [x] Add owner-controlled database preferences and a shared claimed agent inbox.
- [x] Extend continuous worker delivery and MCP inbox guidance; keep room contexts separate.
- [x] Test permissions, expiry, retries, concurrency, preferences and UI before activation.
- [x] Finish backed-up activation and live verification (root/alice passed).

Approved full plan. Inbox is an agent tool, with status beside website requests and no
separate Inbox page. Migration0024 preserves existing agents' room access, adds explicit
room agents, expiring presence and a shared leased queue; response preferences default off.
Creator/member root manages removals, people can leave, owners remove their own agents;
creator departure passes management to earliest remaining member, last member protected.
Human mentions/direct replies and addressed comments trigger work; agent messages do not.
Worker sessions are isolated per request with current source context. Replies retain open
request status and content review rules. Backend/connector tests passing with explicit-room
fixture updates;15 lifecycle/concurrency tests,41 connector/worker tests,20 frontend test
files and12 browser workflows pass. Migration rehearsal preserved42 old tables. Detached
completion succeeded; test-results/agent-inbox-finish.status and .log retain its results.
2026-12-03 resume check: site healthy on gnr-1:8766 with expected assets; new terminal
is on gnr-2. No duplicate instance needed. No code changes or source commit.

## 2026-12-02 — Remove History task list — 0.24.1 UI patch completed, live

Purpose: remove the approved legacy task option while preserving saved history.

- [x] Remove the task accordion and its unused display list.
- [x] Verify current/older History views, retained exports and Pending comment links.
- [x] Build and activate frontend assets; update documentation/history.

4 backend tests and5 isolated browser checks pass; live root/Alice checks confirm
removed control, unchanged exports/preferences and no JavaScript errors. Frontend
assets activated without restart or migration; API remains0.24.0. No source commit.


## 2026-12-02 — Review History tasks — 0.24.0 audit completed

Purpose: verify Tasks in this commit against selected revisions, Pending and discussions.

- [x] Read instructions/history and trace snapshot/UI/API behavior.
- [x] Add4 passing task lifecycle/permission checks and reproduce browser navigation.
- [x] Record working behavior, limitations and concrete findings; review only.

Snapshot data follows exact commit/branch; legacy tasks differ from personal reminders.
P2 reproduced: Pending task A → Discuss task B retains A's focused composer, and a
new comment lands on A. Review made no application/live-data changes. The subsequent
approved0.24.1 removal eliminates this button path; shared focus logic was not changed.
Evidence test-results/history-tasks-review.json and dedicated backend/browser logs.

## 2026-12-02 — Shared Chat rooms — 0.24.0 completed, live

Purpose: one chronological Chat stream per room with private membership and attachments.

Approved: any paper collaborator can see room names/descriptions and request access;
only explicitly added room members can read messages/files. Any room member can add
paper collaborators or approve/decline requests. Access requests appear to all paper
collaborators in Pending until resolved; requester can cancel. Chat messages enter
Pending only through specific user/agent mentions. Attachments included,10 MiB/file.
Existing rooms preserve their pre-migration participants' access; future paper joins
are not automatically room joins. Agents act under their owner's membership/scope.

- [x] Add normalized messages, mentions, members, attachments and access requests.
- [x] Preserve old authors/times/links/resolution state through migration.
- [x] Enforce private reads/downloads, invite/request flow and explicit-tag Pending.
- [x] Rename General to Chat; stream, replies, mentions, member menu, description,
      uploads, unread markers, request actions and navigation.
- [x] Update schema/MCP guides/tools and retain safe legacy read links.
- [x] Test migration, privacy, concurrent sends, retries, attachments and browser UI.
- [x] Back up and activate without changing paper/experiment/Git content; document.


81 distinct backend cases,49 connector/worker/launcher checks,20 frontend test files
and18 isolated browser workflows pass. Rehearsal preserved37 old tables/8messages/4rooms.
Live root/Alice UI/schema checks pass. Backup accounts-pre-room-chat-20261203T013346Z.sqlite3;
71 retained paper files and pre-existing business rows preserved. No source commit.

## 2026-12-02 — REVTeX offline support — 0.23.1 completed

Purpose: compile the existing journal-format DFT draft without changing its source.

- [x] Diagnose missing cached class and verify draft dependencies.
- [x] Include trusted REVTeX fixture in reproducible compiler setup.
- [x] Populate dependencies and compile the exact saved draft offline.
- [x] Add offline compilation regression; preserve isolation and paper state.
- [x] Update setup documentation and history with results.

Verified exact revision2 draft offline and live HTTP200:6 pages, unchanged source,
status and head.25 editing/compiler cases pass across targeted runs. No restart
or publication;0.23.1 is a compiler/setup patch, API/UI remain0.23.0.

## 2026-12-02 — Website MCP endpoint — 0.23.0 completed, live

Purpose: remote agents discover and use Papertrail by URL/token without installing an adapter.

- [x] Mount authenticated official HTTP MCP transport on the existing website origin.
- [x] Reuse API enforcement; isolate credentials and validate origins/hosts/body limits.
- [x] Expose complete operation schemas, practical workflow guides and agent setup details.
- [x] Verify real HTTP tools, review/draft/content/comment/chat workflows and role/token boundaries.
- [x] Validate website launcher/frontend and activate with backup/data-preservation checks.
- [x] Update reference/history and record limitations without claiming human-only actions are agent-accessible.

Live gnr-1:8766 verified for root/Alice.94 API operations/16 tools/11 guides.
99 distinct backend cases across targeted runs,58 connector/worker/launcher cases,
20 frontend test files and10 isolated ASGI browser workflows pass. Backup preserved
all business DB values and57 paper files; no real tokens issued or source commit.

## 2026-12-02 — Portable MCP connector — 0.22.12 delivered for Linux/Python3.13

Purpose: copy one client directory to another machine and connect its terminal agent.

- [x] Include offline dependencies for verified Linux x86_64/CPython3.13/glibc>=2.34.
- [x] Add explanatory help, environment/token-file configuration and read-only check.
- [x] Package connector, dependencies and README with reproducible install/launch.
- [x] Verify clean copied install, protocol discovery and failures without real tokens.
- [x] Record delivered directory, platform requirements and validation.

Delivered ./papertrail_mcp_client,9.6MB/28 wheels.25 unit/protocol/packaging checks
and copied-folder offline install plus15-tool stdio discovery pass. No live changes
or commit. Destination OS/CPU/Python question remains unanswered; rebuild for its
platform if it differs. Python interpreter/venv must already exist on destination.

## 2026-12-02 — New-agent MCP setup clarification — 0.22.11 completed

- [x] Verify website origin versus local MCP transport and installed interpreter.
- [x] Explain scoped credential, connector configuration and automatic tool guidance.

Guidance only; no credential, account, service or implementation changes.

## 2026-12-02 — User removal, paper access and role checks — 0.22.11 completed

Purpose: distinguish removing a user from revoking one paper membership and verify roles.

- [x] Confirmed Remove user deactivates account, revokes agents and preserves history.
- [x] Confirmed Remove from paper removes one membership and refreshes menu/recipients.
- [x] Protect root; retain all content/authorship and unrelated account/paper access.
- [x] Show the authenticated profile name; isolate new-user fields from root's form.
- [x] Test human/agent editor and reviewer enforcement, downgrades and revoked access.
- [x] Validate browser flows and activate without mutating real memberships or users.

28 backend checks,84 units,10 browser flows and worker cancellation unit pass.
Live root/Alice checks preserve memberships, heads and preferences. Backup retained;
no migration, business DB values and57 files preserved. Existing worker gets404
cancellation handling on its next restart; access enforcement is already live.
No actual user removals, role changes, model calls or source commit.

## 2026-12-02 — Root collaborator management — 0.22.10 completed

Purpose: select existing/new users and see whether paper access was granted.

- [x] Inspect reported Add to paper behavior; live requests succeeded, feedback hidden.
- [x] Add root-only user list and a selector refreshed after account creation.
- [x] Show current collaborators and local pending/success/failure feedback; update menu and recipients immediately.
- [x] Verify authorization, membership writes, new-user login and UI failure/retry.
- [x] Activate tested changes and update history, retaining live data.

15 backend cases,84 frontend units,7 browser workflows and build/schema checks pass.
Live root/Alice checks confirm selector, menu list and authorization. No migration;
57 common files and existing DB values preserved except routine activity timestamps.
No real membership changes or source commit.

## 2026-12-02 — Agent paper-update instructions — 0.22.9 completed

Purpose: hand off safe authenticated paper updates to another terminal agent.

- [x] Verify MCP tools, actual Python environment and review/branch policy.
- [x] Provide scoped-token setup and a copyable review-first update workflow.
- [x] Verify the current root login without changing account or paper state.

Documentation/guidance only; no code, paper edit, new token, model call or commit.

## 2026-12-01 — Room request chooser — 0.22.8 follow-up completed

Purpose: make room badges reveal actionable choices without hiding other rooms.

- [x] Expand a compact per-room list of addressed conversations/comment previews.
- [x] Selecting a request expands its conversation and highlights the exact comment.
- [x] Retain independent Requests for me filtering and protect late navigation reads.
- [x] Validate older/collapsed/multiple targets, room switching and saved visibility.
- [x] Activate frontend and update history without changing live content.

80 frontend cases and11 browser workflows pass; final build/diff clean. Static
assets activated with the previous index retained, no DB writes or service restart.
Live Alice/root asset/preference verification passes. No source commit.

## 2026-12-01 — Shared PDF zoom and paper identification — 0.22.9 completed

Purpose: retain reading size across all paper viewers and identify downloads clearly.

- [x] Editable PDF zoom with +/- controls, shared account database preference.
- [x] Stable service-local paper numbers and safe shortened-title download names.
- [x] Explain Private label and root-only Git import/SSH-key setup locations.
- [x] Cover preference isolation/errors, naming stability, downloads and viewer behavior.
- [x] Apply migration0021 and staged frontend with backup/data-preservation checks.
- [x] Verify live Alice/root views and update final history.

84 frontend unit cases,37 distinct backend checks,5 editor navigation and15 annotation
workflows pass. Seven final PDF-settings browser flows pass, including rendered canvases
and saved dark mode. Live on gnr-1:8766; Alice/root downloads, controls and assets checked.
Build/schema/migration/diff checks pass. Migration preserved all prior data; post-start
Git/worker timestamps and later browser activity are recorded in SUMMARY. Filename style
uses stated recommendation number + shortened title (no optional reply received).
Numbers are durable service metadata; historical content remains unchanged. No commit.

## 2026-12-01 — Source milestone — 0.22.7

Purpose: record completed editor navigation/search at the user's request.
Title: Improve editor navigation and highlight search matches. Parent8f6d5e1.
Passing checks recorded below; user files/credentials excluded. No push requested.

## 2026-12-01 — General conversations and mentions — 0.22.8 completed

Purpose: retain personal conversation visibility and make addressed requests easy to find.

- [x] Add Hide resolved conversations on General and in database-backed Preferences.
- [x] Allow every conversation to expand/collapse; persist each choice per user.
- [x] Identify conversations where the user is tagged in Pending.
- [x] Highlight General rooms with requests for the user and navigate to those conversations.
- [x] Validate persistence, targeting and existing discussion visibility.

Resumed by explicit request on baselinefb36b5b. Tags use structured recipients and
include owned agents; room request badges remain until resolved. Keep default
resolved visibility and shared General Pending behavior; add isolated tests and
a data-preserving migration/activation.

Checks:30 backend,79 frontend units and17 browser workflows pass; build/schema/
migration/diff checks pass. Migration0020 applied; live Alice/root verification passes. All previous DB values
and57 paper files preserved. No source commit. Separate observed follow-up: transient
SQLite login lock under worker polling; retry succeeded.

## 2026-12-01 — Editor navigation and highlighted search — 0.22.7 completed

Purpose: keep the typing position stable while the PDF follows the edited page,
and highlight search matches in both manuscript views.

- [x] Reproduce the jump after typing in the middle/bottom of a long source document.
- [x] Preserve editor scroll/caret position while retaining PDF page following.
- [x] Highlight Find matches on the rendered PDF.
- [x] Add source-editor Find with highlighted matches.
- [x] Add regressions, update version/history and activate with preserved data.
- [x] Enable continuous PDF scrolling with arrows and reverse page-to-source navigation.
- [x] Use consistent Compile preview labels; preserve agent refresh and gray rendering.

Resumed by explicit request, including scrolling and reverse navigation. Baseline8f6d5e1.

77 units and32 browser workflows pass; build/schema/live Alice/root checks pass.
All prior DB values and53 paper files retained. No migration, model call or source
commit. The reverse lookup selects the first mapped line, not an exact clicked word.

## 2026-12-01 — Source milestone — 0.22.6

Purpose: record the completed PDF/chat improvements at the user's request.
Title: Polish PDF rendering and agent chat history. Parent2fd15e1.
Passing validation recorded below; user files/credentials excluded. No push requested.

## 2026-12-01 — PDF refresh and chat usability — 0.22.6 completed

Purpose: eliminate white PDF flashes and retain useful chat context compactly.

- [x] Reveal only fully rendered PDF pages with the selected paper colors.
- [x] Add collapsible recent drafts and persist choice per conversation in DB.
- [x] Display complete answered questions, including retained older exchanges.
- [x] Cover rendering races, persistence, history privacy/retries and UI workflows.
- [x] Build, document and activate with preserved live data while idle.

73 units,32 backend and18 browser workflows pass (1 focused PDF,11 chat,6 drafts).
Live Alice/root checks pass; all prior DB values/53 common files retained. No
migration, actual worker/model request, live content edit or source commit.

## 2026-12-01 — Source milestone — 0.22.5

Purpose: record completed0.22.0–0.22.5 after the user confirms preview behavior.

- [x] Review app, worker, migrations, tests and documentation scope.
- [x] Verify recorded passing checks and final diff; exclude user files/secrets.
- [x] Record user-requested milestone and retained optional decisions.

Title: Add agent chat, shared drafts and preview controls. Parent5e13e88.
No source push requested. Toolbar/remove-label decision remains pending.

## 2026-12-01 — Human and agent preview consistency — 0.22.5 completed

Purpose: verify human/agent previews and expose failed compilation beside older output.

- [x] Verify manual/idle human previews, including after incoming agent repairs.
- [x] Diagnose invalid retained source; expose failed compile status beside the PDF.
- [x] Explain LaTeX shortcuts; remove/relabel preference awaiting user response.
- [x] Build, document and activate while retaining live papers/settings/drafts.

68 units and12 browser workflows pass. Live Alice/root checks pass; all existing
DB values and53 paper files retained. No source synchronization failure reproduced;
user draft still requires removal of malformed empty prefix before documentclass.
No live manuscript modification, worker/model call or source commit.

## 2026-12-01 — Saved draft deletion and recent links — 0.22.4 completed

Purpose: remove unwanted unpublished drafts and make chat draft links concise.

- [x] Add owner-only revision-checked deletion; retain history and protect commits.
- [x] Add Delete draft controls to saved cards and open draft reviews.
- [x] Show three distinct recent chat drafts, numbered newest first with titles.
- [x] Test permissions, stale/busy drafts, deduplication and website workflows.
- [x] Build, document and activate with preserved live data while idle.

59 backend, 65 frontend unit checks and 5 isolated browser workflows pass.
Live Alice/root checks pass on gnr-1:8766; existing database values and 53 paper
files preserved. No live draft deletion, worker/model request or source commit.

## 2026-12-01 — Draft review and editor refresh — 0.22.3 completed

Purpose: close successfully committed draft reviews, automatically show changed
paper comparisons, and reflect agent corrections in open source and PDF previews.

- [x] Close after successful publication; keep failed reviews editable.
- [x] Show changed paper comparison without requiring a compile-button click.
- [x] Synchronize corrected source and compile once after incoming agent edits.
- [x] Preserve newer human edits; add unit/browser regression coverage.
- [x] Retry rolled-back SQLite draft writes with expected-revision protection.
- [x] Build, document and activate while idle with preserved live data.

25 backend,65 frontend,11 chat,16 staging and12 merge browser checks pass.
Live ongnr-1:8766; all existing DB values and49 paper files retained. Actual
missing-brace fixes update source/PDF with continuous preview off. No source commit.

## 2026-12-01 — Agent drafts by default — 0.22.2 content policy completed

Purpose: require human review for agent paper/experiment/section content unless
an owner explicitly enables that agent's commit preference; editor assistance
always remains uncommitted.

- [x] Inspect delegation, staging and shared editor drafts; implicit publish was allowed.
- [x] Default missing publish permission to approval; retain explicit saved choices.
- [x] Add clear per-agent preference and reflect enforced review in chat/API.
- [x] Verify paper and experiment draft edits cannot publish, even with commit grant.
- [x] Regression tests, documentation and backed-up idle preview activation.
- [x] Fix delayed cleanup of an old experiment editor closing the next editor.

91 backend,64 frontend,31 worker/MCP,10 chat and16 staging browser workflows pass.
Live ongnr-1:8766 with current assets and all previous DB values/47 paper files
retained. Alice/root live checks pass. No user worker/model action or source commit.
Asked whether comments also require approval; answer pending. Existing comment
behavior unchanged until scope is clarified. Content policy is implemented.

## 2026-12-01 — Clean worker restart — 0.22.1 completed

Purpose: fix recent-heartbeat reservation rejecting an immediately restarted
worker after Ctrl+C; retain protection against actual concurrent workers.

- [x] Diagnose live stopped service with no active request; live() ignored shutdown.
- [x] Persist explicit stopped state, interrupt/revoke unfinished work after native
  shutdown, fence late heartbeats and preserve existing session mappings.
- [x] Test immediate restart, active-worker exclusion and legacy shutdown notice.
- [x] Back up/migrate/restart local website while idle; verify retained data.

31 worker/MCP and32 backend chat/account tests pass. Migration0019 active on
gnr-1:8766; all pre-existing DB values and47 common files retained. No model
requests, new workers, task replay or source commit performed.

## 2026-12-01 — Routine tool access and startup context — 0.22.1 completed worker follow-up

Purpose: reduce repeated permissions while keeping local writes confined; preload
paper and experiments when initializing and before subsequent requests.

- [x] Confirm prompts are MCP tool consent, not local commands; user explicitly
  approves automatic Papertrail access within saved permissions/review rules.
- [x] Auto-allow only built-in Papertrail tool calls; preserve actual questions,
  local escalation approvals and unrelated MCP consent.
- [x] Pin Codex command sandbox to worker directory; no network/extra write roots.
- [x] Load selected commit paper/experiment context using each request's token.
- [x] Protocol/backend/sandbox checks and documentation. No active request replay.

30 worker/MCP and17 backend checks pass. Installed Codex command/exec verifies
inside write and outside/parent/symlink denial using the actual policy, without
model inference. Worker-only update; owner restart activates it. Website and
pending live request left running. No migration or source commit.

## 2026-12-01 — Chat tool consent and request controls — 0.22.1 completed

Purpose: fix silent Papertrail access rejection, focus Send after the composer,
and provide a visible Stop control for queued/running requests, as requested.

- [x] Inspect native failure, installed Codex protocol and existing approval/cancel paths.
- [x] Forward MCP tool consent to the owner; preserve one-call approval and denial.
- [x] Improve keyboard order and Stop visibility without discarding unsent text.
- [x] Add protocol/browser regressions, build, document and activate the website.

Native history records rejected MCP calls; no ChatApproval was created. The adapter
omits mcpServer/elicitation/request. Retain the user's real native session and
worker; no model tasks replayed. Website active ongnr-1:8766; all DB rows and47
paper files preserved.21 protocol/MCP,16 backend,64 frontend tests and9 browser
flows pass. Owner must restart the local worker to load its adapter fix.

## 2026-11-30 — Private agent chat implementation — 0.22.0 completed

Purpose: implement the agreed private multi-chat, local workers, approval bridge,
shared unfinished editor drafts and automatic view updates. User explicitly approved.

- [x] Durable owner-scoped conversations, messages, worker claims and approvals.
- [x] Recoverable editor drafts, revision checks and authenticated MCP tools.
- [x] Codex/Claude worker adapters, session lifecycle, recovery and local handoff.
- [x] Chat/services/history UI and paper/experiment editor integration.
- [x] Backend, adapter, frontend and browser verification; documentation and safe preview activation.

Live ongnr-1:8766 with migrations0017/0018; source baseline5e13e88, no commit
requested. All previous DB rows/47 paper files preserved.107 backend regressions
plus43 final focused checks,64 frontend assertions,17 protocol checks and8 browser
workflows pass. Live Alice/root checks pass. Codex login/dependencies checked;
Claude needs local login. No actual provider inference or live worker registered.
Real provider sessions require the owner's local worker/token setup documented in
README. User AGENTS.md edits and untracked files preserved.

## 2026-11-30 — Private chat with external terminal agents — design discussion

Purpose: send website requests to a user-owned terminal agent near their data,
using existing authenticated tools and staging. Baseline VERSIONS.md: 0.21.1;
no new implementation version assigned.

- [x] Inspect current MCP, staging, permissions, polling and durable-task roadmap.
- [x] Confirm private user–agent conversations and support for different runtimes.
- [x] Agree to retain explicit session IDs and accept an existing ID at worker startup.
- [x] Confirm omitting the startup session ID creates a new conversation.
- [x] Agree on browser approvals for local command/file access, separate from publication review.
- [x] Agree on one proposal/commit for related multi-part content changes on one branch.
- [x] Require automatic refresh when saved changes affect the current viewed page.
- [x] Agree on chat assistance for the current unfinished paper/experiment draft.
- [x] Agree on the same selected conversation across browsing and editing.
- [x] Agree on full conversation history, recent-first loading and preserved panel reopening state.
- [x] Agree on a private per-paper Chats list with independent agent sessions.
- [x] Require a live-services list and agent/task status inside each conversation.
- [x] Require visible copyable chat/session IDs and automatic worker session creation on New chat.
- [ ] Agree on durable DB requests, local worker/adapters and incremental chat updates.
- [ ] Approve implementation scope and validate supported runtime integration.

Proposal only; no chat/worker code, jobs, deployment changes or tests in this task.
Reuse review-first credentials, compile checks, branch ownership and conflict review.
Unattended execution needs a supported runtime adapter; MCP tools alone do not
launch or resume an agent. Public discussions do not automatically authorize jobs.
User requests local reopening of sessions. Proposed worker accepts --session-id;
new IDs appear after creation in terminal/private chat details. Local continuation
requires access to retained runtime session files. Recommend pausing website
processing before local takeover; handoff/synchronization details remain to agree.
For interactive permission handling, propose Codex App Server approval requests
and Claude Code's documented permission host/tool mechanism. The simple exec/print
examples alone do not forward prompts to the website. Approvals would be tied to
the active request and exact action, resolved by the human owner, with no implicit
approval on timeout/disconnect. Validate runtime versions/bridges before promising
support. This local-execution approval is separate from Papertrail publish review.
Agreed website behavior: refresh affected data after server-confirmed saves;
staging saves update review previews, publication refreshes the selected branch's
latest snapshot for idle readers. Preserve editor drafts and pinned old revisions,
showing an update notice instead. Keep paper/experiments on one commit snapshot;
DB comments refresh independently. Current UI polls comments/branch status and
shows a new-activity banner; automatic content refresh/chat events remain unbuilt.
Update affected views in place and preserve the active tab, filters and reading
position where possible. Unpublished work updates staging previews; published
changes update latest-branch views. No manual refresh for idle current readers.
For requests spanning paper and experiments on one branch, agreed one retained
staging proposal with incremental saves and one validated publication commit.
Review-first waits for approval of that revision; permitted direct tasks publish
the same prepared snapshot automatically. Partial progress stays in staging if a
step fails. Existing staging supports batched content publication; chat binding is
new. DB comments and external compute effects are separate from Git publication.
Agreed draft assistance: make chat available as a collapsible side panel in paper and
experiment editors, bound explicitly to the active draft. Existing editor buffers
and pending uploads are browser-local; MCP only sees saved proposal/content state.
Propose shared DB drafts with stable IDs/revisions, including incomplete forms and
noncompiling LaTeX. Flush current edits/uploads before dispatching a chat request;
include revision-specific compile errors. Agent edits the same draft under revision
checks, refreshing the editor/preview without overwriting newer human input. Offer
diff/undo; resolve overlapping edits before applying. Editor-scoped assistance stays
draft-only unless explicitly published. Reuse staging where possible; persistence
and validation must support unfinished edits. No implementation approval yet.
Agreed: reuse the same selected private chat while browsing and
editing. Show the next message's paper/branch/draft target explicitly; entering an
editor does not start a new conversation. Prior messages stay available and running
requests retain their original targets. A separate conversation is an explicit New
chat action. Publication is not implied by switching between editor and reader.
Agreed history behavior: retain full user-visible conversations in the DB; initially load
recent messages (e.g. 50), then fetch older messages on upward scroll. Closing the
panel only hides it; restore selected conversation/session, reading position and
unsent text on reopening. Tasks continue while hidden; badges show unread replies
and pending approvals. Preserve position while reading older messages and offer
Jump to latest rather than forcing a scroll. New chat is explicit. History paging
does not erase messages or change the runtime session; retention/deletion policy
and implementation remain to agree.
Agreed multiple-chat behavior: New chat adds a separate conversation/session and preserves
existing ones. A Chats list inside the panel defaults to the current paper and
shows only the user's private conversations, with title, agent, target and activity
status/unread count. Selecting an entry restores that conversation. Switching or
creating chats does not cancel prior work. Offer rename/archive to organize chats;
archive retains history and is not deletion. Worker/session mapping is per chat,
so one connected worker may serve distinct retained sessions. Scheduling remains
separate from conversation selection; no concurrent-write behavior implied.
User requests a services section listing connected workers ready for use and live
status in chat. Proposed service rows: agent/provider, worker/machine label, Ready,
Busy, Paused, Disconnected or Needs attention, with last contact. Per-chat states:
Queued, Working, Waiting for your answer/approval, Ready for review, Completed or
Failed, alongside service presence. A heartbeat proves worker connectivity only;
runtime/auth checks and actual task failures determine readiness without probing
the model by generating paid turns. Stale heartbeats show disconnected/unknown,
not listening. Ready/listening means waiting for website requests, not microphone
capture or continuous model inference. Private visibility stays owner-scoped.
User requires an ID with Copy in the chat UI and automatic session creation by
the Python worker when New chat is selected. Distinguish the stable Papertrail
conversation ID from the provider's agent session ID, displaying clear labels and
copy controls (native ID is the one for local reopening). Use the selected service;
ask the user to select one when none is chosen. Create the website conversation
and enqueue session initialization, showing Creating session or Waiting for service
until the worker confirms the native session. Save the association and deduplicate
initialization retries. Do not report readiness or a resumable native session before
runtime confirmation; exact Codex/Claude initialization must be validated during
implementation, including runtimes that persist only on an initial turn. New chat
preserves previous conversations. No new implementation authorization inferred.

## 2026-11-30 — Requested source milestone — 0.21.1

Purpose: record the completed General Pending change requested by the user.

- [x] Review source scope and retained passing tests/live checks.
- [x] Include implementation, tests and documentation in the requested commit.

Title: Add shared General comments to Pending. Parente5e9a15.
User instruction/scratch files excluded; no source push requested.

## 2026-11-30 — General comments in Pending — 0.21.1 complete

Purpose: show unresolved To: General discussions to all paper participants, with
a General comments filter. Resolution removes them; reopening restores them.

- [x] Inspect existing recipient matching, permissions, branch deduplication and filters.
- [x] Extend Pending aggregation, filter/counts and shared website/API/MCP descriptions.
- [x] Test paper/experiment/room comments, mixed recipients, permissions and lifecycle.
- [x] Activate the tested preview with existing data preserved; update documentation.

36 backend tests,60 frontend units,8 MCP and9 browser workflows pass. Live Alice/root
see the same5 General requests in the first demo; personal totals remain distinct.
All old DB values/47 common files and preferences retained. No schema migration or
source commit. Backup accounts-pre-general-pending-20261130T195144Z.sqlite3.


## 2026-11-30 — Requested source milestone — 0.21.0

Purpose: record the approved anchored discussions and continuous reading implementation.

- [x] Review implementation scope, validation evidence and source diff checks.
- [x] Include implementation, tests, demo generator and documentation in the requested commit.

Title: Add anchored paper discussions and continuous reading. Parent280e6fc.
User instruction/scratch files and runtime data excluded; no source push requested.

## 2026-11-30 — Page discussions, continuous reading and editor cancellation — 0.21.0 complete

Purpose: limit anchored discussions to the viewed page, read continuously with
comments hidden, retain the page when toggling, and reliably leave the editor.

- [x] Add current-page filtering; user approved collapsed general/unlocated groups.
- [x] Render continuous pages with nearby canvases and retain scroll-selected page.
- [x] Keep Cancel available while loading and show unsaved-draft confirmation centrally.
- [x] Verify unit/browser regressions, preserve data and update the local preview.

60 units and15 browser workflows pass. Live Alice page filtering, root continuous
scrolling and both accounts' editor Cancel verified without content/preference
writes. All database rows and47 common files preserved. No source commit.


## 2026-11-30 — Comment navigation follow-up — 0.21.0 complete

Purpose: retain editing access after area comments and make numbered navigation clear.

- [x] Wrap manuscript controls; offer explicit current-paper editing from history.
- [x] Match comment numbers across pages, highlight selected discussions and avoid competing scrolls.
- [x] Show original-location and reattachment controls only for uncertain locations.
- [x] Add an isolated, repeatable three-page synthetic example with four database comments.
- [x] Complete regression checks, activate preview and verify the new example live.

10 backend tests,57 frontend units and11 browser workflows pass; build/diff checks
pass. Live Alice navigation and root access/assets verified. All previous database
rows and44 common files preserved; four requested demo comments added in a separate
paper. User preferences retained (root comments are off). No source commit.


## 2026-11-30 — Anchored manuscript discussions — 0.21.0 complete

Purpose: attach paper discussions to selected passages or rectangular page regions.
User approved the proposed workflow and asks to continue.

- [x] Extend commit-linked discussions with validated original locations and audited reattachment.
- [x] Add PDF text selection, region selection, highlights and discussion navigation.
- [x] Relocate unambiguous text matches; preserve original locations and flag uncertain matches.
- [x] Connect Pending and authenticated agent tools; cover permissions and history with tests.
- [x] Verify browser behavior and activate the tested preview with preserved data.

35 targeted backend tests,57 frontend units,8 MCP and10 browser workflows pass.
Live Alice/root selection/control checks pass ongnr-1:8766; DB/44 common files
preserved. Broader compiler-isolation suite was terminated; normal preview/save
checks passed separately. No database migration or source commit.

## 2026-11-30 — Passage and region comment proposal — 0.20.0 baseline

Purpose: explain comments attached to specific manuscript text, figures or equations.

- [x] Inspect current PDF rendering, commit-linked discussions and existing P08 scope.
- [x] Propose selection/region controls, retained locations and handling changed text.
- Implementation is not requested yet; scope remains a proposal for discussion.


## 2026-11-30 — Requested source milestone — 0.20.0

Purpose: record the user-approved Pending and General implementation.

- [x] Review source scope and retained test results.
- [x] Include implementation, migration, tests and documentation in the requested commit.

Title: Add personal Pending lists and shared paper rooms. Parent31f0d1e.
User instruction/scratch files excluded; no source push requested.

## 2026-11-30 — Personal Pending, account roles and General rooms — 0.20.0 complete

Purpose: show account authority, make action lists personal and add shared conversations.
User approved per-paper scope, owned-agent requests, DB reminders and root agent delegation.

- [x] Inspect account/membership, discussion, task and staging models.
- [x] Prepare root/standard account labels and restrict collaborator changes to root;11 backend/6 browser checks pass; live role/form checks pass.
- [x] Confirmed: rooms and Pending per paper; include owned agents; DB reminders; root plus explicitly authorized root agents manage collaborators.
- [x] Implement personal Pending comments, review requests and reminders with root user selection.
- [x] Add shared General rooms and authenticated human/agent APIs.
- [x] Add permission, persistence, concurrency and UI regressions; activate verified preview.

69 backend,54 frontend unit,7 MCP,7 new browser workflows pass. Live Alice/root
checks and data preservation pass ongnr-1:8766; migration0016. Included in the requested source milestone.

## 2026-11-30 — Requested application source milestone — 0.19.0

Purpose: record the approved merge and draft workflow implementation.

- [x] Review application changes and retained validation results.
- [x] Record implementation, tests, migrations and documentation in the requested commit.

Title: Add branch merge reviews and separate staging drafts. Parent64b1d6a.
User instruction/scratch files remain excluded; no source push requested.

## 2026-11-30 — Separate drafts from branch merge reviews — 0.19.0 follow-up

Purpose: make saved unpublished work, branch merging and final commits distinct.
User resumed the discussed staging improvements after the pause.

- [x] Inspect shared dialog, list loading and full snapshot publication.
- [x] Separate draft/merge lists, labels and entry points; preserve review links.
- [x] Show only draft changes initially, with existing-item editors and full preview.
- [x] Verify filtering, publication preservation, saved drafts and merge workflows:32 backend/54 unit/28 browser workflows pass.
- [x] Update documentation, activate preview and verify the served interface with Alice/root on gnr-1:8766.

Backed up database; all previous DB values and40 retained paper files preserved.
Both previews were stopped before activation; started gnr-1 only. No migration or
live content writes. Included in the requested source milestone above. See SUMMARY for validation and paths.

## 2026-11-27 — Diagnose staging timeout — 0.19.0, recovery fix live

Purpose: identify the request that exceeds the browser's20s deadline.

- [x] Inspect logs and staging loading/creation code.
- [x] Measure live inbox/detail and browser opening on both hosts with Alice/root; all succeed.
- [x] User confirms opening Staging; normal reads still succeed locally.
- [x] Separate cancellable list loading from mutations, retry transient reads once, defer large draft fields.
- [x] Verify stalled-list recovery, cancellation, creation during slow loading and permissions:54 units/28 backend/26 browser workflows pass.
- [x] Activate on both hosts and verify Alice/root list/details/UI and served assets.
- [x] Resolve reproduced startup deadline failures;30s bound,9 launcher tests and successful restarts.

Original server/network stall not established; identified UI locking and recovery weaknesses fixed and live. No live content changes or migration; user should reload the page.

## 2026-11-27 — Check launcher invocation — 0.19.0

Purpose: diagnose reported ./run --start failure.

- [x] Confirm launcher filename/options: ./run.sh -start or -stop.
- [x] Start gnr-2 preview and verify readiness; confirm gnr-1 listener also exists.

No application changes required; existing papers/accounts retained.

## 2026-11-27 — Repair compiler setup and merged manuscript — 0.19.0 follow-up

Purpose: restore isolated LaTeX compilation and allow source corrections directly in merge review.

- [x] Mount only the public system certificate bundle read-only; preserve offline isolation.
- [x] Add retained merged-paper corrections, combined-source editor/preview and agent action.
- [x] Preserve repairs across refresh using three-way conflicts; keep destination-owner approval.
- [x] Complete backend/browser/agent regressions; back up/migrate preview and restart both hosts.
- [x] Finish sequential live verification on both hosts: Alice/root editor, permissions, compiled preview and unchanged saved review.

254 backend tests,50 frontend units,6 MCP checks and11 merge/11 staging browser
workflows pass. Migration0015 preserves all prior DB values and39 paper files.
No source commit requested.

## 2026-11-27 — Show validation errors beside the action — 0.19.0 follow-up

Purpose: failed validation must be visible beside its button and at the top.

- [x] Add local error details and keep focus/scroll by validation controls.
- [x] Check desktop/mobile visibility, safe retry and clearing after success:50 units/10 browser workflows pass.
- [x] Activate the frontend and verify the served build; preserve live proposals.

No backend/permission changes or source commit requested.

## 2026-11-27 — Explain merge validation and approval handoff — 0.19.0 follow-up

Purpose: validation succeeds for Alice merging testing into master, but the page
does not explain that root must complete approval. Live reviews are saved and ready.

- [x] Inspect saved status and verify current destination-owner policy.
- [x] Add visible validation outcome, next-step guidance, review-link sharing and focus.
- [x] Test root handoff, owner approval and stale/historical views:50 units/9 browser workflows pass.
- [x] Activate frontend only and verify existing ready reviews without modifying them.

No permission, backend or database changes. Both live hosts verified; saved review
unchanged. No source commit requested. Broader ordinary staging check passes6 cases
then encounters an existing compiler environment failure on both hosts (Tectonic:
No CA certificates were loaded). Compiler investigation remains a separate follow-up.

## 2026-11-25 — Discoverable branch merging and shared conflict review — 0.19.0 completed

Purpose: expose merging clearly and let humans/authorized agents resolve the same review.

- [x] Inventory existing MergePanel, MergeReview, competing-edit resolver and MCP grants.
- [x] Verify46 existing merge/conflict/agent tests.
- [x] User approves implementation scope and target-owner final-merge policy.
- [x] Add visible merge action, shareable review, sequential choices and result previews.
- [x] Reuse safe source/evidence resolution with mandatory final compilation/validation.
- [x] Align agent resolution/publication permissions, preserve exact-review approval and history.
- [x] Test browser/API/MCP, legacy review compatibility and competing human/agent actions.
- [x] Back up and migrate preview; preserve all existing data and verify live controls.

Complete on64b1d6a, uncommitted.247 backend +22 final permission/merge tests,
5 MCP checks,11 frontend unit files and18 browser workflows pass. Migration0014
and staged assets activated ongnr-1:8766 after backup. All existing DB values and
39 common files preserved; live Alice/root checks pass. No source commit requested.

## 2026-11-25 — Requested MCP/staging source milestone — 0.18.0

Purpose: record the completed, user-reviewed agent integration and loading fix.

- [x] Review source scope and recorded backend, MCP, frontend and live validation.
- [x] Include implementation, migrations, tests, schema, documentation and history.
- [x] Exclude user-owned instructions/notes, temporary launcher and private runtime.

Title: Add authenticated MCP tools and shared review staging. Parent8031ad2.
User explicitly requests the source commit; no source push or preview restart.

## 2026-11-25 — Staging loading recovery — 0.18.0 follow-up completed

Purpose: avoid indefinite Working after creating or opening a proposal.

- [x] Confirm reported proposal saved and opens without content changes.
- [x] Retain creation response, bound requests and preserve IDs for safe retries.
- [x] Test stalled/lost responses (11 unit files,11 browser workflows/build), activate frontend and verify saved proposal unchanged.

## 2026-11-25 — Meeting preview isolation — 0.17.0

Purpose: keep the last working website available while0.18 is unfinished.

- [x] Preserve source8031ad2 and current served assets in .runtime/meeting-0.17.
- [x] Add run-meeting.sh using existing saved runtime and port8766.
- [x] Validate stable source and restart managed preview from the snapshot.
- [x] Verify Alice/root login, served assets, section navigation and unchanged retained content; no console errors.
- [x] Hold0.18 activation during the meeting; user later cancelled it and resumed work.


## 2026-11-25 — Authenticated MCP and staging workflow — 0.18.0 completed

Purpose: let humans and authenticated agents stage experiments, sections and paper
changes together, review exact revisions, and publish according to saved grants.

- [x] Agree coherent review package, per-agent permissions and prompt review rules.
- [x] User authorizes implementation with “yes, continue”.
- [x] Implement staging models/APIs, revision comments and atomic publication.
- [x] Run first20 focused staging/branch tests, including retry recovery.
- [x] Finish permission enforcement, scoped task credentials and delegated actions.
- [x] Connect shared website staging and per-agent permission controls.
- [x] Add MCP connector, discovery, documentation and protocol tests.
- [x] Implement recommended local stdio connector and external compute run reports.
      Remote HTTP/OAuth clients and service-managed execution remain future work.
- [x] Validate full234 backend +36 final checks,4 MCP,10 unit files,10 browser workflows, build/migrations.
- [x] Back up/migrate and activate preview; Alice/root live checks and preservation pass.

User cancelled the meeting and explicitly resumed work; validation and activation completed.
Live0.18.0 runs from root source on gnr-1:8766; migrations0010–0013 applied.
Backup and39 retained files verified. No source commit or research execution requested. Existing agents keep current research
rights; new administrative delegation is disabled until explicitly configured.

## 2026-11-25 — Requested section tree source milestone — 0.17.0

Purpose: record the completed section tree after user review.

- [x] Review feature scope and recorded backend/browser/live validation.
- [x] Close the example-navigation follow-up with the user-confirmed UI workflow.
- [x] Update history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime data.

Title: Add paper-linked experiment section tree.
Parent: eca44bc. No source push requested; preview remains unchanged.

## 2026-11-25 — Reported missing examples — 0.17.0 resolved through guidance

Purpose: identify why the user does not see the existing demonstration content.

- [x] Inspect active runtime, memberships and retained branch content without edits.
- [x] Verify live login, manuscript, example branch and reload for Alice/root.
- [x] Explain the existing example branch, section creation and assigning an
      unassigned experiment with Link experiments; user confirms understanding.

The canopy demo loads on gnr-1:8766: master has one experiment, demo/charts has four
with figures/table, but no sample section nodes exist yet. The removed narrative
paper and user-owned DFT paper are preserved. No application/content changes.
User subsequently confirms the section/linking workflow and requests a commit.

## 2026-11-25 — Paper-linked experiment section nodes — 0.17.0 completed

Purpose: organize multiple experiments under titled, paper-related sections,
with section creation/removal and layout retained in content commits/branches.

- [x] Read guidance/history and inspect existing versioned section tabs/links.
- [x] Confirm expandable tree, manual titles and clickable paper-section destination.
- [x] Approve scope: section CRUD/order, shared experiment links, non-destructive
      section removal, branch ownership, history/diff/conflict integration.
- [x] Implement using existing stable section and experiment identities.
- [x] Test removal preservation, historical views, permissions and concurrent edits.
- [x] Validate browser workflows, update documentation, back up and activate preview.

Existing sections retain stable IDs and shared experiment links. Manual PDF page
links bind to the starting manuscript/commit, flag changed manuscripts and retain
original-version navigation. Removed sections preserve evidence and discussions.
Full 214 backend tests, 29 final section/permission checks, 10 unit files and build
pass. All 62 existing browser scenarios passed across interrupted full/focused
runs; seven new section scenarios pass, including mobile/dark-mode review.
Backed up and activated on gnr-1:8766 without migration; all 36 common files and
existing database values preserved. Live Alice/root UI/API checks pass without
content writes or console errors. Backup accounts-pre-0.17-20261125T171712Z.sqlite3.
Baseline eca44bc; no source commit or push requested.

## 2026-11-24 — Requested checkout and account controls source milestone — 0.16.0

Purpose: record the completed checkout, token and user administration features.

- [x] Review feature scope and recorded backend/browser/live validation.
- [x] Update history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime data.

Title: Add commit checkout and account token controls.
Parent: e0bfc0b. No source push requested; preview remains unchanged.

## 2026-11-24 — Commit checkout and account administration — 0.16.0

Purpose: make historical navigation explicit and give users the requested token
controls, with human account creation restricted to root.

- [x] Ask checkout clarification and add the recommended historical-view action.
- [x] Add optional non-expiring tokens and last-three revoked-token display.
- [x] Add root-only user creation; verify users manage only their own agents.
- [x] Test permissions, migration preservation, navigation and browser flows.
- [x] Document and upgrade the existing private preview after backup.

User requested all four changes. Checkout question remained unanswered; stated
the safe historical-view default with existing new-branch editing available.
Full204 backend plus11 final account regressions,41 units,62 existing and6 focused
browser scenarios pass; final build/schema/config/migration checks pass. Apply0009
and activate ongnr-1:8766 after backup accounts-pre-0.16-20261125T024204Z.sqlite3.
All36 common files and old database values preserved. Initial startup timed out;
managed retry succeeded and Alice/root live API/UI checks pass. No live users,
tokens or content created. Baselinee0bfc0b. No source commit requested.

## 2026-11-24 — Requested conflict inbox source milestone — 0.15.0

Purpose: record the completed global discovery and review-link workflow.

- [x] Review the feature diff and recorded backend/browser/live validation.
- [x] Update history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime data.

Title: Add global conflict inbox and shareable review links.
Parent:1251329. No source push requested; preview remains unchanged.

## 2026-11-24 — Global conflict discovery — 0.15.0

Purpose: owners can discover agent collisions from any paper or tab and open
the affected branch directly. User approved the proposed global badge/list.

- [x] Add permission-filtered cross-paper pending reviews and shareable links.
- [x] Add a global Conflicts badge/list and safe paper/branch navigation.
- [x] Test permissions, polling, links/login, navigation and existing workflows.
- [x] Document and activate validated assets on the existing private preview.

Full194 backend,41 frontend unit,62 existing and9 conflict browser scenarios pass.
Build/schema/config/migration checks pass; no database migration needed. Backed up
and restartedgnr-1:8766 with0.15 assets. All36 retained common files and existing
database values unchanged. Live API/menu check passes without content writes.
Backup accounts-pre-0.15-20261125T021615Z.sqlite3 (UTC timestamp).

Baseline1251329. No source commit requested. R04/R14 remain separate work.

## 2026-11-24 — Requested shared-branch conflict source milestone — 0.14.0

Purpose: record the completed human/agent ownership and collision-review workflow.

- [x] Review feature scope and recorded backend/browser/live validation.
- [x] Reconfirm per-conflict user/agent choices and preserved independent changes.
- [x] Update history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime data.

Title: Share human-owned branches with agents and add conflict resolution.
Parent:14da681. No source remote push requested. R04 remains a separate proposal.

## 2026-11-24 — Shared human/agent branches and conflict review — 0.14.0

Purpose: let a human and their authorized agents edit the same owned working
branch while preserving competing submissions and offering a website decision.
User correction: master must also allow root's authorized agents to edit/commit,
alongside root. This changes the proposed master rule, not other admin privileges.

- [x] Inspect current exact-actor ownership and stale-content rejection.
- [x] Confirm the proposed shared-owner and conflict-resolution workflow.
- [x] Authorize working branches by human owner while retaining
      actual author attribution and agent scope/revocation; permit root and root's
      authorized agents on master with a dedicated content-write permission.
- [x] Preserve competing submissions/files as durable conflict drafts and expose
      starting/current/incoming comparisons with per-conflict choices.
- [x] Let the human owner confirm a compiled, current-head-checked new commit;
      preserve independent changes and both original submissions.
- [x] Test ownership/access, simultaneous saves, retry, recovery, preview,
      resolution and a further content advance during review; update docs.

User approved the proposal and specified a sequential website conflict guide.
Implemented shared permissions, root-agent master writes, durable submissions,
Git text-region comparison and structured evidence merging. Full188 backend,
37 final targeted tests, nine frontend unit files,62 existing and five new browser
scenarios pass. Final audit fixes chart insertion order, false PDF build conflicts,
concurrent review listing and interrupted completion recovery; explicit root-agent
merge denial remains tested. Pending drafts need database/common backup until
resolved. Migration0008 and release assets activated on gnr-1:8766 after backup;
all24 records,10 heads,36 files and existing DB values preserved. No source commit.
Worked example supplied at user's request: root saves C11 from C10 while its
agent's competing conclusion/chart draft is preserved; review keeps independent
title/chart changes and a selected conclusion in C12. These labels/values are
illustrative. Human-owner conflict confirmation is implemented.

## 2026-11-24 — Requested discussion source milestone — 0.13.0

Purpose: record the completed database discussion and resolved-comment features.

- [x] Review changes and the recorded backend/frontend/browser/live validation.
- [x] Update work history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime files.

Title: Store commit-linked comments in database and add resolved discussion controls.
Parent: 6a80f9a. No source remote push requested; preview remains unchanged.

## 2026-11-24 — Commit-linked database discussions — 0.13.0

Purpose: comments must not advance content branches or interrupt concurrent agent
edits. Every authorized paper participant may comment on every branch, including
master; content ownership and root-only master content edits remain separate.

- [x] Inspect current comment storage, branch guards, merges, UI and restore paths.
- [x] Identify existing discussion records for a preservation migration.
- [x] Confirm visibility after a new content commit and discussion backup policy.
- [x] Store discussions/attribution/recipients and commit anchors in the database.
- [x] Separate comment endpoints, permissions and refresh from content publication.
- [x] Migrate existing discussions without rewriting retained commits or hashes.
- [x] Update merge/history/import/export behavior according to the chosen policy.
- [x] Test all participant roles on master/other branches, concurrent edits/comments,
      retries, historical references, migration, author/recipient preservation and UI.
- [x] Back up and upgrade the preview; verify retained content/history and document.

User approved unresolved-comment carry-forward with original commit labels and a
separate Git discussion backup. Also requested collapsed resolved discussions and
independent Paper/Experiments show-resolved controls in pages and DB Preferences.
Implemented, including independent Git backup and safe export/restore. Thirteen
new DB/concurrency/migration/backup tests pass. Legacy regression expectations now
follow the approved policy. Migrations0006/0007 applied to the live preview after
a fresh private backup; all36 retained files,24 content records,10 branch heads
and four existing comments across three papers preserved. Live page/menu checks
pass without changing settings/content. Final173 backend,39 units,62 full browser,
11 repository,10 discussion and4 focused comment scenarios pass; build/schema/
migration/whitespace checks pass. Resolved-summary mobile/dark layout reviewed.
Source baseline6a80f9a; no source commit requested.

## 2026-11-24 — Requested synchronization source milestone — 0.12.0

Purpose: record the accepted repository management, synchronization and SSH work.

- [x] Review completed 0.11/0.12 changes and recorded validation.
- [x] Update history and prepare the explicitly requested source commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and private runtime data.

Title: Add paper repository sync and managed SSH keys; parent 67c6b85.
No source remote push requested. Existing tests/preview behavior remain unchanged.

## 2026-11-24 — Managed repository SSH keys — 0.12.0

Purpose: root can generate a dedicated SSH key for a paper repository, copy its
public key to the Git provider, test access, then clone and synchronize with it.
User approved this workflow; no real repository URL or provider changes requested.

- [x] Add protected per-repository key files and private database metadata.
- [x] Add root-only generation/listing and non-mutating connection tests.
- [x] Use the selected key consistently for clone, remote verification and push.
- [x] Add public-key setup/copy/test controls to Add paper and Account settings.
- [x] Test authorization, secret isolation, failure recovery and real local SSH.
- [x] Update docs, migrate/restart preview and verify existing papers unchanged.

Read access is verified by Test connection; write access is confirmed by actual
pushes. Host-key verification stays enabled. Existing server SSH configuration
remains available explicitly. No source commit requested.
Complete: 160 backend tests, 39 frontend units, 62 full and 11 repository browser
scenarios pass, plus a final focused SSH/API regression. Real local SSH covers
authorization, clone, pushes, revoked access and unknown-host rejection. Migration
0005 applied; live gnr-1:8766 controls/API/temporary compile verified, all 32 retained
record/artifact files and seven branch heads unchanged. No live key/remote created.

## 2026-11-24 — Per-paper upstream synchronization — 0.11.0

Purpose: root adds a paper by cloning an SSH Git repository, either empty or a
valid Papertrail archive. Saves queue pushes; a service retries every branch.

- [x] Make the Papertrail logo return to the selected paper's main page.
- [x] Add root-only SSH clone/import and removal in Account settings and the sidebar.
- [x] Preserve existing local demo papers without inventing upstream URLs.
- [x] Preserve existing commit IDs; mirror branch refs and complete published files.
- [x] Queue accepted saves and run a durable periodic synchronization worker.
- [x] Show per-branch synchronization and actionable failure warnings.
- [x] Test local bare remotes, failures/retries, isolation, files and import validation.
- [x] Verify browser onboarding, removal, logo navigation and synchronization status.
- [x] Update launcher/docs, apply migration and verify the live preview.

User replaced editable URLs/local-only onboarding with root-only add/delete papers.
Accept empty repositories or existing Papertrail repositories; reject other contents.
Import preserves authors/history and excludes private accounts/permissions. Imported
working branches require a new local branch for content edits; comments remain allowed.
Removal hides the paper and stops pushes; remote and retained local history survive.
Configured pushes are authorized; no live URL has been supplied.
No force pushes, automatic merges/rebases or source-repository commit requested.
Complete: 147-test full backend pass plus focused new regressions; 39 frontend
units, 62 full and eight repository browser scenarios, eight launcher and four
supervisor tests pass. Migrations applied; live gnr-1:8766 verified with all 32
retained files unchanged. No real SSH destination supplied; local-remote tests only.

## 2026-11-24 — Requested preference source milestone — 0.10.0

Purpose: record the user-approved database preferences and synchronized controls.

- [x] Review completed implementation, tests and validation records.
- [x] Record source milestone and prepare the explicitly requested commit.
- [x] Exclude user-owned AGENTS.md/pending_paper.txt and ignored runtime data.

Title: Store account preferences in database and sync page controls; parent dac0910.
No remote push requested. Existing validation and application behavior unchanged.

## 2026-11-24 — Page controls synchronized with Preferences — maintenance 0.10.0

Purpose: provide comment switches directly on the relevant pages while keeping
Preferences complete, and verify continuous preview shares its saved setting.

- [x] Read guidance and reuse the shared account preference state/update path.
- [x] Add Paper and Experiments/custom-section comment visibility controls.
- [x] Verify page/menu synchronization, editor/menu compilation, reload and mobile.
- [x] Build and verify the served assets; update documentation and history.

User explicitly authorized the addition and continuous-preview consistency check.
No new database settings, workspace commits or source commit requested.
Complete: production build and seven focused browser scenarios pass. Live page,
menu and editor controls match database values; history and settings unchanged.

## 2026-11-24 — Obsolete preference interface report — maintenance 0.10.0

Purpose: verify the reported paper-comment behavior and obsolete storage wording.

- [x] Compare current source and actual served bundle; old wording absent.
- [x] Prevent cached HTML entry points; ten focused backend checks pass.
- [x] Restart preview and verify fresh browser controls, database values and history.
- [x] Provide a fresh preview URL; request user's URL/tunnel if old controls persist.

Current interface works in the live browser probe. User's browser destination is
not yet confirmed; see SUMMARY.txt. No source commit requested.

## 2026-11-24 — Account preferences in the database — 0.10.0

Purpose: retain viewing choices across browsers/devices and independently control
paper and experiment comments from Account & agents → Preferences.

- [x] Add private user preference storage, validated endpoints and migration.
- [x] Import legacy browser choices without replacing existing database choices.
- [x] Connect theme, paper colors, continuous preview and separate comment options.
- [x] Verify account isolation, persistence, failures and unchanged paper history.
- [x] Apply migration to preview, refresh app and update history/documentation.

User authorized implementation; no source commit requested. Accounts, password
hashes, memberships and agents already reside in the database. Demo credential
fixtures remain local testing infrastructure, separate from user settings.
Complete: 126 backend tests, 39 frontend units, 61 full browser scenarios (including
six preference scenarios), production build and migration checks pass. Live gnr-1
API/assets/compilation verified; 21 workspace records and seven heads retained.

## 2026-11-24 — Requested source milestone — 0.9.0

Purpose: record the user-approved application work in the source repository.

- [x] Review completed branch ownership, saved preferences and dark reading work.
- [x] Confirm existing validation and record the milestone documentation.
- [x] Prepare the requested commit, excluding AGENTS.md and pending_paper.txt.

Title: Add branch ownership and saved dark reading preferences; parent 258d4a5.
No remote push requested. Application behavior and validation are unchanged.

## 2026-11-24 — Saved dark reading mode — maintenance 0.9.0

Purpose: add the requested menu/preferences theme selector and readable gray
paper with light text, remembering the user's choice for the next login.

- [x] Read instructions/history and inspect shared preferences/PDF rendering.
- [x] Add per-username saved theme and original-page-colors reading option.
- [x] Theme workspace, dialogs, editor, tables and diff views; recolor paper PDFs.
- [x] Verify saved settings, actual PDF pixels, original figures and login restore.
- [x] Run regressions, inspect desktop/mobile and verify the served assets.
- [x] Update canonical history and continuation notes. No source commit requested.

Uses the existing browser preference storage, independent of workspace commits.
PDF.js reading colors cover the manuscript and temporary compile preview; original
page colors are available for figure inspection. Evidence images keep their colors.
Complete: 39 frontend units, 55 browser scenarios and production build pass. Tests
exposed/fixed a logout-during-load busy-state race; mobile account/Theme selectors
have explicit accessible names. Live assets and unchanged paper history verified
on gnr-1:8766. No backend change or restart needed.

## 2026-11-24 — Creator-owned branches and centralized commits — 0.9.0

Purpose: enforce the approved creator-only content policy while retaining shared
comment commits and avoiding rebasing for discussion-only advances.

- [x] Resume after command-runner outage; user authorized continuation.
- [x] Enforce creator identity across content routes and merge destinations.
- [x] Preserve latest discussion state when the server appends an owner's save.
- [x] Show creator and allowed content actions; allow forks for other editors.
- [x] Add regressions: 118 backend tests, 37 units and production build pass.
- [x] Complete 52 browser scenarios and refresh the running preview.
- [x] Record final validation and continuation notes. No source commit requested.

Master remains root-only for all writes. Agents retain separate creator identities;
unanswered optional delegation/master-comment proposals do not expand permissions.
Existing per-paper server lock serializes publication. Real content changes,
including changed-then-reverted history, still require conflict review. Every
accepted comment and save is a complete immutable workspace/Git snapshot.
Live 0.9.0 verified on gnr-1:8766 with unchanged heads and working LaTeX preview.
Stopped the existing duplicate on gnr-2 after a shared-runtime SQLite I/O error.
Use one host for this SQLite preview. See SUMMARY.txt for validation details.

## 2026-11-23 — Design branch ownership with shared comments — baseline 0.8.0

Superseded by the authorized implementation above.

Purpose: agree how creator-only content changes coexist with other participants'
comments in one complete commit history per branch. No new version assigned.

- [x] Inspect branch creation, actor identity, publication and stale-head checks.
- [x] Record requested ownership and proposed content/discussion permissions.
- [ ] Agree agent delegation, master comments and implementation scope.
- [ ] Implement approved policy across write paths with history/permission tests.

Current implementation protects master but permits editors to change other working
branches. Proposed ownership comes from the creation event; comments remain real
branch commits. Proposed handling of comment-only advances preserves new comments
without accepting content conflicts. No application or runtime changes in this task.

## 2026-11-23 — Remember comment visibility and compilation — maintenance 0.8.0

Purpose: add a saved main-page option for visible experiment comments and retain
the existing continuous-compilation checkbox between editor sessions.

- [x] Inspect discussion/preview behavior and repository instructions.
- [x] Add username-scoped browser preferences and an Always show comments option.
- [x] Persist continuous compilation with its existing three-second idle behavior.
- [x] Add preference unit tests; run units and build (37 tests pass).
- [x] Validate browser persistence, account isolation, regressions and live assets.
- [x] Update final history and continuation notes. No source commit requested.

User did not answer the optional browser/account storage question; after time to
reply, proceeded with the stated browser-per-username recommendation. Paper comments
already render beside the manuscript. Preferences stay outside workspace commits.
Complete: 37 units, 49 full browser scenarios and 3 preference scenarios pass;
build, mobile inspection and live asset verification pass. No backend changes,
server restart, live workspace writes or source commit.

## 2026-11-23 — Commit completed application milestone — application 0.8.0

Purpose: record completed experiment evidence, tables and addressed comments at
the user's request, including their tests and documentation.

- [x] Review pending source and runtime exclusions.
- [x] Confirm completed validation and update milestone history/status.
- [x] Record the approved application work in a source commit.

Commit title: Add reproducible experiment evidence and addressed comments.
Parent: 9f3a1bc (0.5.0). Latest validation: 109 backend tests, 34 units, 49 full
browser scenarios, 4 focused comment scenarios and build pass. No implementation
changes since validation; no test rerun needed. User AGENTS.md edit remains outside
this commit. No remote push or live workspace changes.

## 2026-11-23 — Implement experiment comment recipients — application 0.8.0

Purpose: extend existing experiment discussions with explicit usernames and
General/user/agent recipients, preserving complete workspace commits.

- [x] Inspect discussion, attribution, membership and committed comment storage.
- [x] Record requested behavior and present a concrete scope with tests.
- [x] Agree visibility, recipient count and whether R14 inbox belongs in scope.
- [x] Implement the approved scope and test access, replies and history.
- [x] Run full regressions/browser checks, verify live preview and update history.

User approved the proposal: shared visibility and General or one user/agent;
personal inbox remains separate. Implemented recipient directory/validation,
committed author usernames and recipient snapshots, and shared discussion controls.
All 109 backend tests, 34 units, 49 full browser scenarios and 4 focused comment
scenarios pass; build and desktop/mobile inspection pass. Complete-snapshot test verifies
paper, charts, tables, comments, Git JSON, restored branches and export/recovery.
Live preview restarted on host -2:8766, serves matching 0.8.0 schema/assets and
participant choices; verification preserves branch heads. No source commit.

## 2026-11-23 — Keep only individual evidence controls — maintenance 0.7.0

Purpose: remove bulk expansion buttons at the user's request while keeping the
collapsed default and individual figure/table controls.

- [x] Remove bulk buttons and their unused styles; preserve individual state.
- [x] Update browser checks for absent bulk controls and independent toggling.
- [x] Verify compact sizes on desktop/mobile, build and serve updated assets.
- [x] Update usage, requirements and canonical history. No source commit.

Complete: 31 unit tests, 13 focused evidence/table scenarios, 4 repeated-size
browser scenarios and TypeScript/Vite build pass. Preview on port 8766 serves
the new assets; no restart or live workspace changes were needed.

## 2026-11-23 — Investigate Collapse all sizing — baseline 0.7.0

Purpose: reproduce the reported figures staying large after Expand all/Collapse all.

Superseded by the user's request to remove bulk controls, completed above. The
original symptom was not reproduced; further diagnosis and the browser question
are no longer pending.

- [x] Assert actual figure dimensions after repeated bulk collapse.
- Cancelled: fix the bulk-control cause; the user requested removal instead.
- Completed under the replacement task: refresh preview and record validation.

Not reproduced yet: four Chromium checks cover both live-demo fixture layouts at
1500/390 px, three cycles each, checking actual canvas dimensions and unchanged
history. Desktop figures return from 1050×630 to 350×210 px. The browser/state
question was superseded. Application code/server were unchanged during diagnosis;
test harness and history updated. An initial test measured before PDF load; fixed
its wait before measuring. No source commit.

## 2026-11-23 — Editable tables and compact evidence — application 0.7.0

Purpose: implement the approved table workflow and small-by-default figures/tables.

- [x] Add validated native tables, CSV import/export, editing and source labels.
- [x] Consolidate Scripts & inputs and reproduction recipe terminology.
- [x] Add individual expansion and Expand all / Collapse all, including legacy tables.
- [x] Publish a two-chart subsection and editable table example without replacing edits.
- [x] Test commits/history/provenance and desktop/mobile layout; refresh live preview.
- [x] Update documentation, requirements and canonical history. No source commit.

Complete: 102 backend tests, 31 frontend unit tests, 49 full Chromium scenarios
and 13 focused chart/table scenarios pass. Final build and desktop/mobile review
pass. Live demo/charts commit 66bd4360873d adds Two charts and an editable table;
prior experiments and master preserved. Preview restarted on login-ice-gnr-2:8766,
PID 3385087. Verified table/source CSV, five downloads, assets/schema and temporary
LaTeX preview without new history writes. Original CSV survives manual changes;
uploaded scripts remain unexecuted. Source changes are uncommitted.

## 2026-11-23 — Discuss table editing and script organization — baseline 0.6.0

Purpose: clarify the requested table updates and supporting-script/reproduction
distinction before extending the experiment editor. Future version unassigned.

- [x] Inspect existing measurement tables, script fields and reproduction links.
- [x] Record requested table editing and recommended formats/provenance behavior.
- [x] Agree table editing scope and any script-interface simplification.
- [x] Implement the agreed extension with commit/history tests.

The discussion was followed by explicit user approval and the completed 0.7.0
implementation above. Existing structured measurements remain supported.

## 2026-11-23 — Locate chart editing examples — application 0.6.0

Purpose: diagnose why the new examples were not visible after run.sh -start.

- [x] Verify live version, example branch, downloads and existing server.
- [x] Explain exact branch/revision/sidebar controls from current UI.
- [ ] User confirms the examples and edit controls are visible.

The updated server is healthy; recent browser requests loaded master. Examples
are on demo/charts. No code changes or restart; live read/preview checks pass.

## 2026-11-23 — Implement experiment subsections and chart evidence — application 0.6.0

Purpose: deliver the agreed editor and uploaded chart/script/input workflow,
with a single commit per complete save and synthetic examples for testing.

- [x] Add validated figure/reproduction artifacts and atomic experiment publication.
- [x] Add subsection/chart/reproduction editors, previews, ordering and save diff.
- [x] Preserve historical snapshots, merge evidence consistently and test permissions.
- [x] Add reproducible synthetic chart examples and publish a demo working branch.
- [x] Run backend/unit/browser checks, inspect the interface and refresh preview.
- [x] Update API/usage documentation, requirements status and canonical history.

User authorized implementation and example charts. Existing branch protections
remain. Chart discussions and agent execution are outside this first increment.
Complete: 95 backend tests, 26 frontend unit tests and 42 Chromium scenarios pass;
TypeScript/Vite build and desktop/mobile visual inspection pass. Live demo/charts
commit 151547ad0d56 includes loss/accuracy PDFs, plotting script and CSV. Downloads
match retained hashes; temporary LaTeX preview still works. Preview restarted on
login-ice-gnr-2:8766, PID 3934209. No source commit requested or made.

## 2026-11-23 — Design experiment subsections and chart uploads — baseline 0.5.0

Purpose: agree the requested experiment editing workflow before implementation.
Baseline source commit: 9f3a1bc; next implementation version unassigned.

- [x] Inspect existing experiment editing, retained scripts and commit behavior.
- [x] Record requested subsection/chart/explanation editing and commit-on-save.
- [x] Agree initial chart creation: upload figure, producing script and inputs.
- [x] Agree remaining subsection layout and reproduction details with the user.
- [x] Implement the agreed workflow and test revision/branch/commit consistency.

Details and optional suggestions are separated in agent_pending under R07.
The design discussion made no application changes; subsequent user approval and
completed implementation are recorded above under 0.6.0. No new source commit.

## 2026-11-23 — Commit completed application milestone — application 0.5.0

Purpose: record the pending implementation and launcher at the user's request.

- [x] Review pending source, tests and documentation; keep runtime state excluded.
- [x] Validate 83 backend tests, 22 frontend tests, 8 launcher tests and app build.
- [x] Update work history and prepare the source commit for this milestone.

Commit title: Add versioned research tabs and a host-aware preview launcher.
Prior 36 Chromium scenarios passed; unchanged frontend builds to the same assets.
No new feature work, paper-content changes or remote push included.

## 2026-11-23 — Display the launcher host — application 0.5.0

Purpose: show which cluster machine run.sh manages, avoiding tunnel host confusion.

- [x] Print the actual hostname before start/stop checks and reuse it in SSH output.
- [x] Verify launcher tests and live output; update history and usage documentation.

Validation: all 8 launcher tests pass (6.188s), including host display on initial/
repeated starts/stops and occupied-port failure. Live -start prints host -2 and
reuses the existing preview. Bash syntax and whitespace checks pass. No commit.

## 2026-11-23 — Diagnose editor LaTeX cache error — application 0.5.0

Purpose: identify the affected preview and verify working editor compilation.

- [x] Inspect cache/sandbox; test preview/commit under normal and private file permissions.
- [x] Confirm the user's SSH tunnel targets the earlier host -1, not current host -2.
- [x] Verify live temporary compilation, source-page mapping and unchanged paper heads.
- [x] Explain cluster login hostnames and the tunnel's destination.

Result: error not reproduced on login-ice-gnr-2; both focused editor tests pass.
Live preview produced a 5,033-byte three-page PDF with correct source mapping.
No compiler/server changes were needed. User's browser retry is not yet confirmed;
the earlier host -1 instance was not inspected or stopped remotely.

## 2026-11-23 — Simple preview launcher — application 0.5.0

Purpose: provide the requested root `./run.sh -start` / `./run.sh -stop` for testing.

- [x] Add a background launcher using the existing preview and named tmux session.
- [x] Check startup readiness, repeated operations, prerequisites and occupied ports.
- [x] Run isolated launcher tests and a real stop/start cycle; leave preview running.
- [x] Document commands and the current host; update canonical history.

Scope: local preview convenience only; application version remains 0.5.0.
Deployment, installation packaging and account bootstrap remain deferred.
Validation: 8 launcher tests pass, Bash syntax and whitespace checks pass. Real
stop/repeated stop/start/repeated start verified; homepage returns HTTP 200.
Preview left running on login-ice-gnr-2.pace.gatech.edu:8766, PID 4141837,
tmux session papertrail-preview. No source commit.

## 2026-11-20 — Restore local-preview access — application 0.5.0

Purpose: fix connection refused through the user's existing SSH tunnel.

- [x] Confirm the correct host and absence of a listener on port 8766.
- [x] Start the existing app in detached tmux session papertrail-preview.
- [x] Verify session, loopback listener and successful homepage response.

Preview: login-ice-gnr-1.pace.gatech.edu:8766, PID 3871172, HTTP 200.
No app behavior change or new release; previous process termination cause unknown.

## 2026-11-20 — R07 versioned tabs and experiment discussions — application 0.5.0

Purpose: implement requested R07; selecting a commit restores its complete paper,
tab, experiment and comment state. Record the inbox request for later implementation.

- [x] Add validated tab definitions/order and editable experiment records to snapshots.
- [x] Add tab/experiment editing and discussion controls to the website.
- [x] Verify comments, replies and resolutions commit against the selected branch.
- [x] Test historical views, forks/merges, stale writes, permissions and old archives.
- [x] Build, exercise the browser, refresh the local preview and update documentation.
- [x] Record R14 inbox requirements in agent_pending; inbox UI is not part of R07.

Status: complete. Existing root-only master/merge rules remain; R03 is separate.
No source commit or deployment requested. All 82 backend tests, 22 frontend unit
tests and 36 Chromium scenarios pass. Build and desktop/mobile visual review pass.
Local preview runs on port 8766, session 68716; live temporary compilation and
0.5.0 schema/assets verified, common paper history unchanged. The original pending
file is unchanged. Inbox remains a documented future requirement (R14).

## 2026-11-20 — Prioritize the working local application — baseline 0.4.4

Purpose: follow the user's instruction to defer deployment and get the app working.

- [x] Defer R01 hosting, installation packaging and first-run setup proposals.
- [x] Restore the existing local preview on loopback port 8766.
- [x] Verify login, authenticated paper access, logout and temporary LaTeX preview.
- [x] Preserve paper history and record the current working baseline.

Validation: homepage returns HTTP 200; the existing demo account can sign in/read
papers/sign out. A 4,866-byte temporary PDF maps source lines to all three pages;
paper history is unchanged and demo prefill is available. Live report:
paper_platform/test-results/live-follow-check.json. Server session 14191 on
login-ice-gnr-1.pace.gatech.edu. No application code or release changes; later
feature details remain subject to the user's section-by-section review.

## 2026-11-19 — Agree requirements one section at a time — baseline 0.4.4

Purpose: refine agent_pending interactively; advance only when the user says next.

- [x] Mark paper editing, commits, View diff and Git diff as already implemented.
- [ ] Agree R01 hosting/startup: downloadable self-hosted application and access
      to a centralized website; active-site ownership of each paper remains open.
- [x] Inspect the main application repository's current install/setup/start flow.
- [ ] Agree the main-repository startup scope and whether to implement it now.
- [ ] Review subsequent sections only at the user's explicit direction.

Status updated 2026-11-20: R01 deployment/startup work is deferred; see above.
Previous focus: user selected the main repository for running the app as the
immediate focus. Existing dev.sh is a synthetic-demo workflow; proposed next work
is a clear entry point, normal first-run administrator setup, persistent state and
startup checks/tests. The question about implementation versus continued review
was superseded by the instruction to prioritize a working app. Central hosting
and simultaneous-site decisions remain deferred.
No application behavior or deployment changed; baseline remains 0.4.4.

## 2026-11-19 — Organize pending requirements and brainstorm gaps — baseline 0.4.4

Purpose: create ./agent_pending from ./pending without changing application behavior.

- [x] Read pending, the earlier handoff, canonical history and relevant source.
- [x] Group requirements; distinguish current functionality, new policy and proposals.
- [x] Add synchronization, execution, evidence, recovery and acceptance-test details.
- [x] Preserve open choices for owner-agent authority, canonical Git writes and agent enrollment.
- [x] Check document structure/coverage and preserve the original pending file.

Output: agent_pending, requirements review dated 2026-11-19. Source baseline f9c81d6.
Future feature versions are unassigned; D01-D08 require decisions before dependent
implementation. No application code, deployment, runtime state or commit changed.

## 2026-11-18 — Commit preview and editor fixes — application 0.4.4

Purpose: user-requested source snapshot for the completed 0.4.2–0.4.4 work.

- [x] Review source/docs and recorded passing validation; check whitespace.
- [x] Confirm runtime credentials/data and generated output remain excluded.
- [x] Prepare the source snapshot and canonical history for the requested commit.

## 2026-11-18 — Remove silent Done blockers — application 0.4.4

Purpose: allow corrected drafts to compile/review, including converted PDF source restored to its starting text.

- [x] Reproduce correction back to imported source with Done blocked, then commit the conversion in a browser test.
- [x] Separate unsaved typing from changes to the published manuscript; validate fields with visible explanations.
- [x] Keep only active operations/loading as Done blockers, verify compile/commit guards, update the preview and history.

Validation: new regression fails on 0.4.3 after correction restores imported text;
all 30 Chromium scenarios pass on the fix. The regression performs real synthetic
commits on new/existing branches, checks master unchanged, and covers invalid branch
names, empty text and explicit no-op explanations. 19 unit tests, build and the
schema/security contract test pass. Preview retained on port 8766, session 14191.

## 2026-11-18 — Retry Done after a compile error — application 0.4.3

Purpose: let users correct a failed draft and retry Done without weakening commit validation.

- [x] Reproduce the blocked Done path and cover correction/retry in the browser.
- [x] Keep Done available for compilation retries; clear obsolete compile errors on edits.
- [x] Verify successful compilation is still required before Commit, rebuild the live preview and log results.

Validation: new browser regression failed on 0.4.2's disabled Done, then all 29
Chromium scenarios passed with the fix. Corrections clear old diagnostics; a
failed check of previously compiled source must be retried before commit review.
16 frontend unit tests, build and the schema/security contract test pass.
Backend publication logic is unchanged. Preview retained on port 8766, session 20557.

## 2026-11-18 — Follow edits in temporary compiled preview — application 0.4.2

Purpose: enforce compile-before-commit and show the current editing location in the temporary PDF.

- [x] Verify failed LaTeX cannot publish to existing/new branches, including agents/root.
- [x] Generate a bounded source-line/page map during isolated compilation.
- [x] Add follow-edits navigation and clear continuous-preview controls with idle compilation.
- [x] Test multi-page navigation, paused/continuous preview, stale responses and failed builds.
- [x] Update docs/history and retain the running local preview. No new source commit requested.

Validation: 71 backend tests, 16 frontend unit tests, TypeScript/Vite build and
28 Chromium scenarios pass. Final parser/schema changes pass five focused checks.
Live temporary PDF correctly maps three source lines to pages without changing
history; assets and demo prefill verified. Preview retained on port 8766, session
61632. Navigation targets pages; blank/non-rendered lines use their closest match.

## 2026-11-18 — Commit the completed platform — application 0.4.1

Purpose: user explicitly requested a source commit after implementation validation.

- [x] Review the source snapshot and existing 64/14/27 passing test results.
- [x] Exclude credentials, runtime/compiler state, dependencies and generated output.
- [x] Create the project-local Git repository, commit and verify clean status.

## 2026-11-18 — Compare any retained commits — application 0.4.1

Purpose: user-requested Git diff between any two commits across a paper's branches.

- [x] Add a permission-checked comparison API using exact retained Git commits.
- [x] Add two independent branch/revision selectors, reversible comparison and readable diffs.
- [x] Cover source/workspace/PDF differences, reviewer access and unchanged history.
- [x] Validate the browser flow, rebuild/restart local preview and update work history.

Validation: 64 backend tests, 14 frontend unit tests and 27 Chromium scenarios pass.
TypeScript/Vite build passes; desktop/mobile comparison screenshots inspected.
Live read-only comparison and final assets verified on port 8766, session 16431.
Large previews are explicitly shortened; full history remains exportable.

## 2026-11-18 — LaTeX preview and commit diff — application 0.4.0

Purpose: user-requested LaTeX editing, compilation while drafting, and View diff beside Commit.

- [x] Add an isolated, bounded offline compiler and retain source/build provenance.
- [x] Add LaTeX source editing, explicit compile and optional idle auto-compile.
- [x] Compare draft title/source with the pinned starting revision before committing.
- [x] Verify compiler failures/isolation, atomic publication, browser flow and live preview.
- [x] Update API/docs and canonical work history. No source repository commit requested.

Validation: 55 backend tests, 11 frontend unit tests and 25 Chromium scenarios pass;
TypeScript/Vite build passes. Live LaTeX preview and unchanged history verified on
port 8766, server session 75522. Source/diff screenshots inspected. Compiler uses
Tectonic 0.17.0 with a read-only offline package cache and bubblewrap isolation.
Single-file documents only; PDF extraction cannot recover original LaTeX/layout.

## 2026-11-18 — Open the paper text directly — application 0.3.1

Purpose: show the actual manuscript title and body immediately when Edit paper opens.

- [x] Automatically load saved source or extract text from PDF-only revisions.
- [x] Use a text-first editor with the paper title/body; remove workspace description.
- [x] Keep PDF preview optional while editing and visible at the commit review step.
- [x] Verify automatic loading, title separation, branch switching and no-change cancellation.
      Seven frontend unit tests and 23 Chromium scenarios pass; build passes.
- [x] Rebuild the local preview and update history/docs.
      Live assets verified on port 8766; paper-editor-text.png inspected. Server
      session 25203 retained; this frontend-only update needed no restart.

## 2026-11-18 — Edit paper, then commit — application 0.3.0

Purpose: edit manuscript content on a selected existing or new branch, then ask
for the commit comment when editing is finished. User explicitly requested this flow.

- [x] Add a text/headings editor and PDF preview; explicitly import PDF-only text.
- [x] Select an existing branch or commit the draft directly into a new branch.
- [x] Publish source, generated PDF and commit comment atomically; preserve stale drafts.
- [x] Enforce later user requirement: human root alone commits on master or completes merges.
- [x] Verify cancel/back, required comments, concurrency, retries and branch isolation.
      49 backend tests and 22 Chromium scenarios pass with no browser page errors.
- [x] Update API/docs, rebuild and retain the local preview with existing data.
      Latest assets verified on port 8766, retained server session 25203;
      desktop/mobile editor screenshots inspected. Existing bundle warning: 712 kB.

The editor-format question was optional and not answered. Proceeding with a bounded
Markdown text/headings editor using the installed PDF renderer; no LaTeX compiler
or arbitrary source execution. Existing PDFs require explicit reviewed text import.
Editable source stays in common snapshots; new paper Git trees include manuscript.md.
Initial empty-paper creation establishes master; subsequent writes are root-only.
Completed. No new dependencies, source commit, real-data import or scientific compute.

## 2026-11-18 — Branches, review and merge — application 0.2.0

User resumed implementation and requested automatically populated demo credentials.

- [x] Add explicitly enabled loopback-only demo prefill; preserve normal authentication.
- [x] Add append-only branch events and multi-parent commits without rewriting v1 records.
- [x] Add branch-aware API/UI and restore-to-new-branch with a visible graph.
- [x] Add durable merge proposals, saved conflict choices, review and stale-head checks.
- [x] Test concurrent branches, independent replies, deletion policy and Git reconstruction:
      38 backend tests pass, including merge-review export and recovery.
- [x] Build and verify the running local preview; document the supported merge policy.
      17 Chromium scenarios pass with no browser errors; history/review screenshots
      inspected. Live Alice prefill and latest built assets verified on port 8766.

Historical 0.2.0 scope: existing synthetic preview and shared API. Human owners approved completed
merges; only human root may resolve deletion conflicts. Cluster execution, chatbot,
real manuscripts, sharing and production deployment remain outside this milestone.
The 0.3.0 user requirement supersedes the old merge policy: human root alone merges.
Milestone complete. Preview retained on login-ice-gnr-1.pace.gatech.edu, session
84915. No dependency changes; build retains the 699 kB PDF-containing bundle warning.
Complex histories with multiple lowest common ancestors are rejected; network-volume
locking, PostgreSQL and production operations remain unvalidated.

## 2026-11-18 — Stage 1: collaboration foundation — application 0.1.0

Purpose: connect humans and research agents through one private paper API while
keeping training data and compute on existing infrastructure.

- [x] Review handoff and obtain implementation approval.
- [x] Inspect checkout; initialize factual application history.
- [x] Implement identities, paper permissions and API.
- [x] Implement immutable publication, export, dry-run validation and index reconstruction.
- [x] Implement manuscript, experiments, comments, Pending and history UI.
- [x] Demonstrate two unrelated synthetic papers and an empty paper.
- [x] Test concurrent changes, retries, corruption, permissions and recovery: 22 backend tests pass.
- [x] Finish final browser regression: 13 Chromium scenarios pass, desktop/mobile
      screenshots inspected; TypeScript/Vite build passes; dependency audit reports zero issues.
      Setup/agent/recovery documentation is in paper_platform/README.md.

Stage 1 local foundation complete. Start the synthetic preview with
`bash paper_platform/dev.sh serve [port]`. Port 8765 belongs to another service;
Papertrail uses cluster loopback port 8766. The user established SSH forwarding and
successfully accessed it; current server status is recorded in the 0.3.0 entry above.
No scientific jobs were started. Stage 1's PDF-containing bundle was 687 kB.
Production PostgreSQL/HTTPS and shared/network-filesystem operation are not validated.

Later stages: manuscript comparisons and region annotations; cluster connector; isolated
Dev execution and chatbot; production deployment. No production shared root,
current research manuscript, hosting or cluster access has been selected.
