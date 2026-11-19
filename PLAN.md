# Paper platform plan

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
