# Application versions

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
