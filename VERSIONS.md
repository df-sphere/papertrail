# Application versions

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
