From the repository root, run `./install.sh` then `./run.sh`. Setup offers local/SSH
or HTTPS, prompts for the application port and website root password, and creates no
sample data. Public HTTPS supports Ubuntu 24.04, Debian 12/13 and RHEL 9; choose a
managed Caddy or an existing proxy. Change the saved port with `./run.sh --set-port 8770`.
Startup offers optional Resend settings; Enter skips, `--configure-email` opens the
dialog explicitly, and `--skip-email` starts without prompting. Both scripts have
complete `--help`. See [DEPLOYMENT.md](DEPLOYMENT.md) for requirements, upgrades and
backups, and [SECURITY.md](SECURITY.md) for the password, HTTPS and proxy model.

# Papertrail — paper collaboration, 0.30.0

### Complete MCP context and monitoring (0.27.1)

Agents start with `papertrail_overview`. It returns identity/grants, discovery links,
monitoring instructions and the ordinary agent's inbox. For a website request it
returns the exact chat context and reads its selected branch/commit, including the
retained proposal when present. A task credential gets its own proposal and base.
Missing/revoked context never falls back to another paper or to `master`.

`papertrail_help(topic="context")` is the full reading checklist. Use
`papertrail_help(topic="all")` for every workflow guide, and
`papertrail_api_schema(catalog=true)` for every API operation. Select a path/method
for exact inputs and nested definitions; call `papertrail_api_schema()` without
filters for the full contract. Human-only operations remain protected.

The context checklist distinguishes committed paper/experiment state, separate live
DB discussions, unpublished proposals, current editor buffers, room messages/files,
Pending, permissions, conflicts, approvals, compilation and reproduction evidence.
A summary or file reference is not the full content. Agents must follow pagination
and omitted-history notices, fetch relevant file bytes, and report any unread context.

Terminal agents should check `papertrail_inbox` at startup, approximately every
**60 seconds while actively working**, between tasks, before publishing and before
finishing. They should also check relevant room/discussion updates using message
cursors and stable IDs. These instructions cannot wake an idle model; unattended
monitoring needs the dedicated worker or a scheduler in the agent application.

The dedicated `agent_worker.py` client checks private chat plus enabled room/comment
requests every **2 seconds when idle**. `--poll-interval 5` changes that interval to
five seconds (allowed range: 1–60). The client sends a heartbeat every five seconds
while running, handles one request at a time, and selects the oldest eligible request
across both queues. It never interrupts a running task to start another.

Each worker request reloads the pinned paper/experiments and their separate discussion
state. Shared requests include room description, reply targets and attachment metadata,
or the discussion's target/anchor. Bounded history supplies a read path and omission
flags; oversized prompts identify what was left out. Inbox lists paginate using
`next_offset`; changes between pages require deduplication by request ID.

Room/comment auto-reply preferences still default off; current membership, grants,
review-first publication and duplicate-reply protections still apply. Polling and
replying do not resolve a human request. Restart running local workers after updating
their files; previously copied clients need their own update. Remote MCP instructions
come from the website after its backend is restarted.

Version 0.19 adds **Merge branches** beside the branch selector. Humans and agents
share a saved Staging review, resolve conflicts one at a time, preview the combined
results and publish with the destination owner’s approval. Authenticated agent tools
and unpublished paper/experiment staging remain available.

Signing out clears the current tab and earlier merge-opening requests. Signing back
in starts on the paper main page. Saved drafts and merge reviews remain available;
an explicitly opened review link still takes you to that review after login.

### Starting from different login hosts

`./run.sh -start` and `./run.sh -stop` (also `--start`/`--stop`) manage processes on
the host where the command runs. A shared directory does not share running processes
between login hosts. The launcher checks the shared runtime lock first and names the
active host if another host owns it; it preserves the active service and its log.
Run the command on that named host. To relocate, stop on the old host and wait for
shutdown before starting on the new host, then update your SSH tunnel destination.
A stale unlocked lock file is harmless; do not delete lock files to bypass ownership.

### Account settings (0.26.2)

Compact tabs show one section at a time: Appearance, Email, Agents and Profile.
Root also has People and Papers for administration. Switching tabs preserves
unfinished forms while the dialog remains open. Arrow keys, Home and End navigate
the tabs. Appearance and notification preferences save to the account database.
Profile/password changes retain their existing current-password confirmation.

### Email notifications (0.26.2)

**Account & agents → Email** stores each user's receiving address,
verification and preferences in the account database. Email is off by default.
After verifying an address, enable the master switch and choose addressed comments,
Chat mentions, reviews/merges/tasks, and optional General paper/experiment comments.
Owned-agent requests notify the human owner. Self-authored human messages do not send
self-alerts. Room membership and paper access are checked again before delivery.
Changing/removing an address invalidates old queued mail; disabling a category cancels
its unsent queued notifications. Emails contain a brief notice and an authenticated
link, with no comment bodies or attachments. Pending links highlight the requested
item; saved review links open the review. Resolved requests do not generate new mail.

An administrator configures one **Resend** sender for the installation. Verify a
sending domain in Resend, create a sending API key, and run on the server:

```bash
cd paper_platform
.venv/bin/python manage.py configure_email \
  --from 'Papertrail <notifications@your-domain.org>' \
  --url 'http://127.0.0.1:8766'
```

The command prompts privately for the key, sends no email, and atomically writes
`.runtime/preview/email-sender.json` with owner-only permissions (0600). It is ignored
by Git. This configuration survives launcher/tmux restarts. Replace the example
sender with an address on your verified domain. For hosted installations use the
actual HTTPS website URL; local HTTP is accepted only for a loopback preview.
With SSH forwarding, recipients need their own tunnel open to follow notification
links. After configuration, restart on the **same host currently running Papertrail**:

```bash
cd ..
./run.sh -stop
./run.sh -start
```

`RESEND_API_KEY`, `PAPER_EMAIL_FROM` and `PAPER_PUBLIC_URL` environment variables
also work and override file values. With an existing tmux server, shell environment
changes may not propagate to a new session; the setup command avoids that ambiguity.
`PAPER_EMAIL_CONFIG` optionally selects another private sender file. Never put the
key in chat, command arguments, source control or a client-side build.

Signed-in users save their address without entering their password, then enter the emailed
six-digit code. Codes expire after 30 minutes, permit five guesses, and are limited
to five sends per hour with a 60-second resend cooldown. If Resend is not configured,
users can still save their address/preferences; verification waits for configuration.
Email address changes and verification are strictly human-only, including for agents
with account-management permission. Public collaborator/MCP identity lists omit emails.

The launcher supervises a separate `send_notifications` worker alongside the website
and Git worker. It runs without a browser or agent connection, reconciles newly
requested tasks every 30 seconds, and sends from a durable database queue. Operators
using another process manager must run `.venv/bin/python manage.py send_notifications`
as a separate process; `--once` processes one bounded batch. Only one worker may own
a shared runtime. Network calls never block a comment or task save. Unique event keys,
leased claims, frozen requests and Resend idempotency keys protect retries. An uncertain
request is not replayed after 23 hours because the provider retains keys for 24 hours.
Permanent failures and uncertain deliveries are retained for inspection; status in
Account shows the most recent delivery error. A sent record means Resend accepted it,
not confirmed inbox delivery; this version does not receive delivery webhooks.

Keep the account database and private sender configuration in operational backups.
Email settings and outbox records are not part of paper Git history/exports. Validation
uses synthetic addresses and mocked provider responses; browser tests run without a
sending worker. See `frontend/email-browser.mjs` and `workspace/test_email_notifications.py`.

### PDF zoom and paper names

Every PDF viewer has an editable percentage and **− / +** controls (25–300%).
Press Enter or leave the percentage field to save; buttons change it by ten
percentage points. **Account & agents → Preferences → PDF zoom** uses the same
account setting. It is stored in the database across browsers and logins, and is
shared by paper, editor, draft, merge-review and comparison previews. **Git diff →
Preview PDFs** opens both PDFs with these controls; Open From/To PDF uses the saved
zoom as the initial setting in the browser's own PDF viewer. Browser-native changes
there are not saved back to Papertrail.

Each paper has a stable service-local number, displayed in the paper selector and
main viewer. Downloads use `paper_<number>_<short-title>.pdf`, with a safe title of
at most 64 characters; an empty title falls back to `paper_<number>.pdf`. The number
survives title changes, disposable-index rebuilds and removal/reimport in this
installation. Back up the account database to retain number assignments. Existing
paper commits and artifact bytes/names are not rewritten.

The **Private** header means the workspace requires sign-in and paper membership;
it does not report Git repository visibility. Root accounts see **Add paper** in
the sidebar and repository/SSH-key controls under **Account & agents → Papers**.
Other accounts can manage their own agents, but cannot add papers or generate
repository keys. See **Paper repositories and synchronization** below.

### Agents and staging

Open **Staging** in the top toolbar for **Saved drafts**. Give a **New draft** a
title and branch; save changes and reopen it with **Open draft** whenever needed.
**My drafts** filters drafts owned by or created by your account; turn it off to
see drafts on papers you can access. Each draft belongs to one paper, branch and
starting commit. Humans and their authorized agents can edit the same draft.
Other paper participants can view it and comment on a retained revision.
The human owner can use **Delete draft** on a saved-draft card or inside an open
review. Confirming removes an unpublished draft from saved lists and chat links;
its database history is retained and paper commits are unchanged. Deletion checks
the current revision and waits for any agent request using that draft to finish
or be stopped. Committed drafts and merge reviews cannot be deleted this way.

New drafts start with an empty **Changes in this draft** view. Existing content
is preserved in the underlying workspace. Use **Add experiment**, **Edit existing
experiment**, **Add section**, **Edit existing section**, or **Edit staged paper**.
Only changed experiments and sections appear by default, with added/updated/removed/
restored labels. **Full workspace preview** includes unchanged content for context.
Saving creates a draft revision; **Approve and commit** creates the branch commit.
After a successful draft commit, the review window closes and the paper opens at
the destination branch. Failed validation or publication keeps the draft open.
When the paper has changed, its source diff opens automatically and the current
and proposed PDFs render without clicking **Compile proposed paper**. Compilation
errors appear beside the comparison; its source diff remains available for repair.
Unchanged papers are omitted from the default changes view.

**Merge branches**, beside the branch selector, opens a separate view with source
and destination choices and **Saved merge reviews**. **Start merge review** compares
committed branch content; unpublished drafts are excluded. **Open merge review**
resumes a saved comparison. Resolve conflicts, validate, then **Approve and merge**.
Drafts and merge reviews retain the same authenticated review URLs and agent APIs.
List endpoints accept `kind=content` or `kind=merge`; omitting it retains the combined
API listing. Filtering occurs before the list limit and preserves access controls.

The review page shows proposed experiment charts/tables and reproduction files,
section assignments, a source/workspace diff, compiled paper previews, reported
experiment runs and revision history. Use **Edit staged paper**, **Add experiment**
or **Add section** to change the package. Saving creates a database draft revision;
it does not change the content branch. Invalid LaTeX can be saved as a draft, but
**Validate for review** and **Approve and commit** require successful compilation.
A PDF without saved source needs its LaTeX source pasted into the staging editor.

In a branch merge review, use **Edit merged paper** beside **Validate for review**
to fix the complete combined manuscript, including LaTeX errors outside conflict
regions. Resolve branch conflicts first, then edit, **Compile preview**, and
**Save merged paper**. Saving retains a review revision without changing either
branch; validate again before final approval. Refreshing an advanced branch keeps
these corrections and asks you to resolve any conflict with the updated paper.
Agents use `papertrail_task_action(action="edit_paper", details={"document":
{"title": "...", "format": "latex", "body": "..."}})` with the current review
revision and conflicts permission. Read the combined `state.manuscript.source`
first. Required human review and destination ownership still apply.

The isolated LaTeX compiler uses the host's public certificate bundle mounted
read-only with `SSL_CERT_FILE`. This supports compiler initialization even in
cached-only mode; compilation remains offline with no general host-file access.

Opening Staging loads the draft list separately from creation and saving. You
can close the dialog or create a draft while that list loads. List/detail reads
retry a transient failure once, with a 20-second limit per attempt; closing or
switching views cancels the old read. If both attempts fail, **Retry loading**
reloads the list without changing saved work. An unavailable list is not shown as
an empty list. The list query fetches proposal metadata without large draft payloads.

Creating a proposal opens the saved draft immediately. Creation requests time out
after 20 seconds if the connection stalls and are not automatically repeated.
Retrying creation in the same form uses the original request identifier, so a lost
response does not duplicate a saved proposal. After reloading the page, check the
staging list for the saved proposal before creating another.

The human branch owner approves the exact proposal revision and current target
head. Root approves master proposals. An edit invalidates readiness; an advanced
branch requires **Refresh comparison**, conflict choices and another review.
Approval creates one commit containing the paper, experiments, sections and files,
then uses the ordinary push/retry/status workflow. Staging review comments stay in
the database, with their revision references. Published branch discussions also
remain in the database, as before.

Unassigned experiments are committed experiments without an active section link.
Staging is unpublished work. An experiment already assigned in a proposal publishes
directly into its section; no intermediate Unassigned step is required. Section
page links bind to the proposal's starting manuscript, preserving the existing
version-specific link rule. A link to newly written paper pages can be added after
publication; section titles and experiment assignments can be staged together now.

Under **Account & agents → Your agents → Permissions**, **Allow this agent to
commit without human approval** is off by default. Paper, experiment and section
changes go into a draft for human approval. Only the human owner can enable this
database-backed preference for an agent; previously saved explicit grants are retained.
Other capabilities offer **Disabled**, **Requires approval**, or **Allowed**.
Administration, deletion and conflict decisions start disabled.
Your current paper memberships and branch rights bound every grant. Content and
publication marked Requires approval use staging. Administrative, branch and
published-comment actions return a link under **Agent approvals**, where the human
owner reviews an exact request; the agent retries that request once after approval.
Passwords, tokens and file bytes are redacted from approval records. Failed or
uncertain administrative execution is not automatically repeated.

A prompt requesting **review first** starts a restricted task even when the agent
normally may publish. The connector uses a task credential that can edit only that
proposal; it cannot publish, edit another branch or approve its own work. Task
credentials expire within seven days and are also revoked by expiration/revocation
of their parent agent token. A direct task can finish and commit only if its saved
permissions allow it. Agents cannot change their own grants. Delegated child agents
remain bounded by their parent's permissions, scope, expiration and revocation.

### Connect a terminal agent through MCP

MCP means **Model Context Protocol**, the interface through which an agent discovers
and calls tools. The website now serves authenticated **Streamable HTTP** at `/mcp`
(and `/mcp/`) using the [official Python SDK](https://github.com/modelcontextprotocol/python-sdk).
Use the MCP URL shown under **Account & agents → Connect an agent by URL**:

```text
URL: http://127.0.0.1:8766/mcp
Transport: Streamable HTTP
Header: Authorization: Bearer <your scoped agent token>
```

Configure that URL and secret header in the agent's MCP client. No Papertrail client
package or local `mcp_server.py` is needed for this connection. The client must support
configuring a Bearer header; this release does not implement OAuth registration/login.
The URL alone does not authorize access. Keep tokens in the client's secret configuration,
not in URLs or tool arguments. An SSH tunnel may provide the loopback URL; published
origins require HTTPS. The remote service reads credentials from each HTTP request,
not from `PAPER_API_TOKEN` in the website process environment.

Start with `papertrail_overview`, then `papertrail_help`. Empty help lists 11 topic
guides: start, papers, staging, experiments, editor, comments, general, chat, merges,
accounts and errors. `papertrail_api_schema(catalog=true)` lists all 94 API operations;
select its exact `path` template and `method` for inputs, parameters and all referenced
schemas. `search` filters the catalog. Ordinary HTTP clients can discover the same
information at authenticated `/api/schema/?mcp=1`, `?topic=`, `?catalog=1`, or retrieve
the complete OpenAPI contract without query parameters. MCP resources expose
`papertrail://workflow`, `papertrail://api/catalog` and `papertrail://guide/{topic}`.

Every tool goes through the real website API middleware, token scope, roles,
capabilities and approval checks. Paper/experiment/section changes use unpublished
staging by default. Explicitly allowed publication still checks branch ownership,
revision, head and compilation. Attached editor assistance always stays uncommitted.
Comments remain database records, so participants can comment on any accessible
branch, including master. Private chat and human-only approval controls stay private
and human-only; publishing API metadata does not grant authority to use every route.

HTTP is stateless: retain proposal IDs, revisions and stable mutation IDs between
calls. No caller token or implicit active proposal is retained across requests. For
review-only executors, supply the restricted task credential rather than the ordinary
account token. Review-first proposals cannot self-publish. Remote MCP supplies tools;
it does not run a model or fetch website chat jobs. `agent_worker.py` remains the
separate worker for website chat and locally executed work.

`./run.sh -start` starts the ASGI application (Asynchronous Server Gateway Interface)
with Uvicorn and the existing upstream-sync worker. For separately managed deployments,
run `.venv/bin/python -m uvicorn config.asgi:application --host 127.0.0.1 --port 8766`
and manage `sync_upstream` independently. Configure `PAPER_HOSTS`, HTTPS and trusted
proxy handling for the deployment. `/mcp` validates Host and exact Origin when supplied,
rejects query-string credentials, and rechecks credentials on every request. Only trust
forwarded headers from your actual reverse proxy. Plain Django `runserver` serves the
website/API but returns an actionable503 for `/mcp`. Install the updated service
`requirements.lock.txt` before restarting an older installation.

The transport follows the [MCP HTTP transport specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).
The full API test checks that every implemented route/method is in the published catalog.
Uploads are bounded at16 MiB encoded JSON; returned API payloads at32 MiB. Use direct
authenticated artifact downloads for larger files. Uploaded scripts are never executed.

#### Optional local stdio adapter

The older local adapter is still available for clients that launch standard-input/output
(stdio) servers. The previously generated `papertrail_mcp_client/` directory is the
0.22.12 portable distribution; it is optional and is not the remote endpoint or chat worker.

The connector (0.22.12) includes `--help`, `--version`, `--url`, `--token-file`
and a read-only `--check`. It reads `PAPER_API_URL` and `PAPER_API_TOKEN` directly;
command-line URL/token-file options take precedence. No chat worker is needed for
a terminal agent using MCP. `--help` works before installing dependencies.

For a copyable directory with offline dependencies, build on a matching machine:

```bash
paper_platform/.runtime/mcp-venv/bin/python paper_platform/build_mcp_client.py \
  --output ./papertrail_mcp_client
```

The builder uses pinned dependencies and includes their wheels, hashes, connector,
installer and README. It refuses to overwrite an existing distribution and copies
no credentials or website data. Copy the entire resulting directory with `scp`,
then run its `setup.py` using the Python version recorded in `bundle.json`.
Python/venv must already be installed; dependency installation uses no network.
See `build_mcp_client.py --help` for wheelhouse, Python and platform options.
Native wheels must match the destination; validate the copied environment before
configuring an agent. The generated distribution is excluded from source control.

Install its optional dependencies separately from the service environment:

```bash
python3 -m venv paper_platform/.mcp-venv
paper_platform/.mcp-venv/bin/pip install -r paper_platform/requirements-mcp.txt
```

Create an agent token on the website, then configure your MCP client to launch the
following command with these environment variables (adapt the client-specific
configuration format and use absolute paths):

```json
{
  "mcpServers": {
    "papertrail": {
      "command": "/path/to/paper_rnd/paper_platform/.mcp-venv/bin/python",
      "args": ["/path/to/paper_rnd/paper_platform/mcp_server.py"],
      "env": {
        "PAPER_API_URL": "http://127.0.0.1:8766",
        "PAPER_API_TOKEN": "<your scoped agent token>"
      }
    }
  }
}
```

Keep the token in your client's secret/environment configuration, outside source
control. Run the connector where the agent runs. `127.0.0.1:8766` can be the local
service or an SSH tunnel to it; non-loopback URLs require HTTPS. The API client
rejects redirects and arbitrary destination URLs. Tokens never appear in tool
arguments or the connector's standard output. A child token explicitly created
through an authorized credential-management operation is returned once to its
requesting caller, following the existing token-issuance workflow.

Available tools:

- `papertrail_overview`: identity, effective permissions, paper access and workflow.
- `papertrail_api_schema`: searchable operation catalog, selected input schemas, or full API contract.
- `papertrail_help`: detailed workflows for every website area.
- `papertrail_chat_context`, `papertrail_editor_draft`: request context and uncommitted editor assistance.
- `papertrail_annotate`: paper text/area comments and explicit reattachment.
- `papertrail_pending`, `papertrail_rooms`, `papertrail_room_write`, `papertrail_reminder`: discussion and personal action workflows.
- `papertrail_request`: any documented API operation, with normal server permissions.
- `papertrail_start_task`: a new proposal and authenticated website review link.
- `papertrail_start_merge`: compare pinned source/destination heads in a shared merge review.
- `papertrail_resume_task`: resume a retained task, or release a completed task context.
- `papertrail_stage`: batch paper, experiment, section and task changes into a draft.
- `papertrail_task_action`: report runs, submit, refresh, resolve or publish when allowed.

Use a stable UUID `request_id` for each mutation and retain it across retries of
that exact request. Do not assume a timeout means the operation failed; inspect
its proposal/branch/action status. After mandatory review, the human publishes on
the website and the agent checks the resulting commit. A local stdio connection with an active
review task remains restricted until that task is published or closed. Independent
parallel tasks can use separate connector processes. The owner’s general agent
token remains an account-level credential; do not give it to a review-only executor
when only a task credential is needed.

### Running experiments near the data

The MCP connection supplies Papertrail access, not CPUs or data access. Run training
through the agent's existing terminal, cluster or scheduler tools where the TB-scale
data lives. Report real job IDs, status, commands, environment, parameters, locations
and results using the proposal's `run` action. No experiment scripts are executed
by the service. Upload selected figures/tables, their scripts and small reproduction
inputs; reference large inputs by location and checksum. Failed/incomplete runs
remain visible. Server-managed job submission and remote OAuth clients are separate
future work, not enabled by this release.

Back up both the account database and the common file store. Git content branches
do not contain unpublished proposals, their comments, grants or approval records.
Existing content records and discussion history are preserved by migrations 0010–0013.
Tests may set `PAPER_LATEX_ROOT` to a separate compiler installation/lock directory;
the default remains `.runtime/latex`. Compiler assets are mounted read-only.

### Experiment sections

On a branch you own (or master as root), use **Experiments → Add section**
to create a manually titled section
such as “3. Results.” Expand a section to see its experiments; click a child to
open and focus that experiment. **All experiments** always includes every retained
active experiment, and **Unassigned experiments** includes those without an active
section. Existing section tabs retain their identities and appear in the tree.

Within a section, **Add experiment** starts a new experiment linked to it.
**Link experiments** selects existing experiments; one experiment can support
several sections without copies of its charts, tables or scripts. **Edit section**
changes its title/description, and arrows change its order. Every saved change
creates a content commit on the selected branch, with author and comment, ordinary
push status, ownership rules, history comparisons and collision review. Root and
root's scoped agents may change master; other branch owners and their scoped
agents may organize their own branches. Reviewers may comment on all branches.

To connect a section to the manuscript, enable **Link to a page in the paper**
and enter the PDF page containing the section (counting PDF pages from 1, not
printed page labels). The form checks the actual PDF page count. The service binds
this page to the starting manuscript fingerprint and commit; agents submit only
`paper_link: {"page": 2}` in a `tab` command. Omit the field to preserve a link,
or use `null` to clear it. The server validates integer range 1–10000 and the
retained manuscript; API clients should check their chosen page exists.
**Go to paper section** opens that page in the selected snapshot. If the manuscript
changes, the link is marked for review and **View linked paper version** opens its
original commit/page. **Use current paper** in the section editor updates the
binding after checking its destination. Titles and section numbering remain manual.

**Remove section** removes its navigation entry, with a commit comment. Its
experiments, evidence and discussions survive; older associations remain recorded
but do not count as active grouping. Newly unassigned experiments remain in All
experiments. **Removed sections** on that page opens retained section discussions.
Historical checkout restores the section tree and links of that exact commit.
Removal versus rename/link edits uses the existing review workflow; a paper link
is resolved as one unit so its page cannot silently acquire a different PDF.

Section commands use the existing changes endpoint: `tab`, `tab_order` (all active
section IDs), `tab_remove` (section ID) and `tab_experiments` (section ID plus
`experiment_ids`). Limits are 40 active and 400 retained sections. No database
migration or rewriting of old records is needed. Run
`bash paper_platform/dev.sh browser-sections` for the isolated tree/navigation,
page link, removal, history and mobile/dark-mode checks.

Version 0.16 adds selected-commit checkout, optional non-expiring agent tokens,
recent revocation history and root-only human account creation.
Version 0.15 added global conflict discovery and shareable review links to the
shared human/agent branches and sequential conflict review workflow.
Version 0.13 moved discussions to the account database, anchored to the content
commit being reviewed. Any paper participant can comment on any branch, including
master, without advancing its content head. Open discussions carry forward to
descendant revisions until resolved. Resolved discussions are hidden by default;
enable **Show resolved comments** on Paper or Experiments to see compact cards,
then expand individual discussions. Both settings are also in Preferences and
follow the account across logins.

Upgrade an existing installation with the service stopped and its database backed
up, then run these commands before restarting:

```bash
paper_platform/.venv/bin/python paper_platform/manage.py migrate
paper_platform/.venv/bin/python paper_platform/manage.py migrate_discussions
```

The second command is safe to repeat. It imports existing comment/reply/status
history without rewriting retained paper records or Git IDs. Comments use a
separate `papertrail/discussions` Git backup branch when an upstream is configured;
paper/experiment branches retain their content history. A failed backup leaves
the database save intact, displays a warning and is retried by the service. Keep
database backups: comments since the last successful Git backup exist only locally.

Validation for 0.17: 214 backend tests, 29 final section/permission checks,
10 frontend unit files, 62 existing browser scenarios and seven new section-tree
scenarios pass. The long browser run was interrupted after 58 passing checks;
the focused preference runner completed the remaining coverage. No database
migration is required. The build passes with the existing bundle-size warning.

Local foundation and branch/merge milestone of `../PAPER_TASKS.txt`: a private
paper workspace with a shared human/agent API, complete immutable snapshots,
a separate Git history, and a review interface.
The included papers and measurements are synthetic. This is a local prototype;
the full handoff is not implemented and no research manuscript has been imported.

## Run the preview

Requires Python 3.13, Node 22.13+, Git, curl and tmux (a background terminal
session manager). For the existing setup, run from the parent `paper_rnd` directory:

```bash
./run.sh -start
./run.sh -stop
```

`-start` runs the preview in the background on **http://127.0.0.1:8766**, checks
that it responds, and prints the SSH forwarding command for the current host.
It allows about 30 seconds for startup before cleaning up a new unready session.
Both `-start` and `-stop` begin with `Host: <actual hostname>` so the selected
cluster machine is explicit. Use that same host for the SSH tunnel.
Repeated starts reuse the running `papertrail-preview` session. `-stop` stops
that session on this host and preserves papers, accounts and credentials;
repeated stops are safe. An occupied port without that session produces an error
and leaves the other service alone. Startup does not install, build or seed data.
Run this SQLite preview on one host at a time. If changing login hosts, stop the
old host's preview before starting another against the shared runtime directory.

For a fresh checkout, prepare the demo once before starting:

```bash
bash paper_platform/dev.sh install
bash paper_platform/dev.sh latex-setup
bash paper_platform/dev.sh check
bash paper_platform/dev.sh setup
./run.sh -start
```

On a remote host, forward port 8766 through SSH, then open the forwarded port on
your computer. The server listens only on loopback. Run the launcher on the same
server host for both start and stop; it does not manage other cluster hosts.

View launcher logs from `paper_rnd` with:

```bash
tail -f paper_platform/.runtime/launcher/preview.log
```

The log is replaced on each new start and kept after stopping. For a foreground
server instead, use `bash paper_platform/dev.sh serve 8766` and stop it with Ctrl-C.
The lower-level `dev.sh serve` defaults to port 8765 if no port is supplied.

`127.0.0.1` refers to the machine running your browser. If this application runs
on a cluster, opening the URL on your computer requires port forwarding first.
For VS Code Remote SSH, use **Ports → Forward a Port** on the connection to the
actual server host. For a regular SSH connection, run this on your own computer,
replacing `USER@EXACT_SERVER_HOST` with that same host and account:

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8766:127.0.0.1:8766 USER@EXACT_SERVER_HOST
```

Keep that terminal open, then browse `http://127.0.0.1:8766`. The server must be
running on port 8766 for this example; `./run.sh -start` uses that port.
For `dev.sh serve`, an explicit port overrides `PAPER_PORT`.
If the default port is occupied, use another port instead of stopping an unknown
service. The SSH destination must be the host running the application, which can
differ from the host selected by a load-balanced login address.

The application must remain running on that host while the tunnel is open. If SSH
reports `connect failed: Connection refused` when you load the page, check whether
the app still listens on the forwarded port. Run `./run.sh -start` on that host to
check or start the preview, and inspect the log if startup fails. The background
session survives closing the SSH connection used to start it; the forwarding
connection on your computer must remain open while browsing.

Launcher regression tests use isolated mock processes and do not touch a running
preview: `python3 paper_platform/test_launcher.py -v` from `paper_rnd`.

## Paper repositories and synchronization

Sign in as **root** and use **Add paper** in the sidebar or
**Account & agents → Papers**. Supply an SSH Git URL such as
`git@github.com:team/paper.git`. Each paper uses its own repository.

For a private repository, use the built-in SSH setup:

1. Enter the repository's SSH URL and click **Generate repository key**.
2. Click **Copy public key** and authorize it for this repository at your Git
   provider. On GitHub, use the repository's **Settings → Deploy keys → Add deploy
   key** and enable **Allow write access**. See [GitHub's deploy-key instructions](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys).
3. Click **Test connection**. This performs a read-only Git query; it creates no
   paper and changes no remote references. A successful test verifies read access.
   The first actual push verifies write permission and reports any rejection.
4. Click **Clone and add paper**. The selected key is recorded for this paper and
   reused by the worker for remote checks and pushes, even with the browser closed.

Reopening the form or retrying generation for the same URL reuses its key.
**Account & agents → Papers → SSH repository keys** lists public keys and lets
root copy them or retest access later. Changing the URL or authentication choice
requires another connection test. Root can generate/list/test keys. Root's agents
can use these operations only with an explicit repositories grant or approval.

Private Ed25519 keys stay under `private/ssh_keys/<key UUID>/identity`, outside
paper repositories. Key directories have permission 0700 and private files 0600.
The database stores public metadata and repository/key associations, never private
key bytes. The API/browser never receives private key bytes or storage paths.
Keys have no passphrase so the background worker can operate unattended; protect
the service account and back up these key files with the private database. Removing
a paper retains its key for restoration. Rotation/deleting keys is not implemented.

Managed keys use only the selected identity, without an SSH agent or fallback to
personal keys. **SSH host verification remains required.** If Test connection reports
an unknown/changed host, the server administrator must verify that Git host's SSH
fingerprint independently and update the service account's `known_hosts` file.
Papertrail never automatically trusts a host or disables its verification.
`PAPER_SSH_KNOWN_HOSTS` optionally selects an administrator-managed known-hosts file.

Select **Use existing server SSH configuration** if the service already has Git
access through configured keys, host aliases, proxy settings or an SSH agent.
Managed keys use direct hostnames and ignore SSH config to prevent other identities
being offered. Neither mode opens interactive password/passphrase prompts. The web
root login and a browser port-forwarding tunnel do not supply Git authentication.

- An **empty repository** starts a paper with the supplied title (or Untitled
  paper). Use Edit paper to write the manuscript, then add experiments/comments.
- An **existing Papertrail repository** restores its title, all branches, complete
  history, experiments, comments, charts, tables and supporting files. Import
  verifies retained hashes, artifacts, Git commit identities and branch heads.
- Other nonempty repositories are rejected with a format error. Ordinary LaTeX
  repositories are not automatically converted. Import does not execute scripts,
  check out files or import passwords, memberships or agent credentials.

Root receives local ownership on import and invites collaborators through the
existing membership controls. Authors in imported history remain unchanged.
Working branches imported from another installation are available for reading,
comments and forks; create a new local branch to edit their content. This prevents
coincident user IDs from granting another installation's branch permissions.
Root can continue master. Removing and readding a paper on the same installation
retains its existing local permissions; conflicting local history is never replaced.

**Remove paper** in Account & agents hides the paper from all participants and
stops its synchronization. Confirmation explains that the upstream repository
and retained local history remain intact. No remote branch or repository is deleted.
The existing demonstration papers remain local because no upstream was supplied.

Every accepted content or discussion save queues a push without making its local save depend
on network availability. The worker checks the queue every second and checks all
configured paper branches every **60 seconds**, including when no browser is open.
The page refreshes **Branch synchronization** every three seconds. Expand it to see
every branch's status and last check. Failed pushes show a warning, retain local
commits and database comments and retry automatically. **Comment backup** reports
the separate discussion backup status. A fresh remote verification is required to report
Synchronized. Conflicting remote history is reported, never force-pushed or rebased.
Inbound remote editing/merging is not implemented; use one active service per paper.

Content branches retain their original Git IDs and contain `workspace.json` and
manuscript source. The reserved **papertrail/archive** branch contains `paper.json`
(schema 1 and paper UUID), every canonical `commits/<sequence>-<hash>.json` record,
and all actual `artifacts/<sha256>` bytes. The service updates content refs and this
complete archive together with an atomic Git push. The upstream must support atomic
pushes. The `papertrail` branch namespace is reserved; branch names must be valid
Git refs and cannot conflict as paths (for example, `draft` and `draft/results`).
The bare name `review` is also reserved so that merge proposals can create
`review/<identifier>` branches.

`./run.sh -start` and `dev.sh serve` now supervise both the web process and the
worker; failure of either stops the pair. A plain `manage.py runserver` does not
start the worker or HTTP MCP endpoint. For separate service management, run `manage.py sync_upstream`;
`manage.py sync_upstream --once` checks all configured papers once. Settings:
`PAPER_SYNC_INTERVAL` (seconds, default 60, minimum 5), `PAPER_GIT_TIMEOUT`
(seconds per Git operation, default 15). Clone requests have a 120-second timeout;
imports allow 12 MB per retained file and 512 MB total. The debug-only
`PAPER_ALLOW_LOCAL_GIT_REMOTES=1` switch is for isolated local-repository tests.

To update an existing installation, stop the preview, apply migrations, build,
and restart (from the application repository root):

```bash
./run.sh -stop
paper_platform/.venv/bin/python paper_platform/manage.py migrate --noinput
paper_platform/.venv/bin/python paper_platform/manage.py migrate_discussions
bash paper_platform/dev.sh build
./run.sh -start
```

Focused browser coverage: `bash paper_platform/dev.sh browser-repositories`.
Worker/web lifecycle tests: `python3 paper_platform/test_serve.py`.
Tests use temporary repositories and never push demo or research papers.
SSH integration/browser tests require OpenSSH's `ssh`, `ssh-keygen` and `sshd`.
Their isolated loopback server uses temporary keys and permits Git commands only
for its test repository; it never changes the service account's SSH configuration.
0.12.0 validation: 160 backend tests, 39 frontend units, 62 full and 11 repository
browser scenarios pass, plus a final SSH/API regression. Real SSH checks cover
authorization, clone, pushes, revoked access and unknown-host rejection. The
unchanged launcher/supervisor retains its 12 passing 0.11.0 checks. Migration and
live UI/API/temporary compilation checks pass; all retained demo files and heads
are unchanged. No real Git-provider destination was supplied for a live push test.

The local fixture credentials are in
`.runtime/preview/demo-access.json` inside `paper_platform`, readable only by the
owner. The human usernames are `alice`, `professor`, and `root`, each with a
random password. That file also contains two demo agent tokens. Do not share or
commit it. Repeating `setup` retains the existing fixture and credentials.
The browser test uses a separate temporary runtime and leaves the preview alone.

For quick testing, `serve` enables Alice's login prefill. Refresh the login page
and click **Sign in**; the normal password and CSRF checks still apply. Prefill
requires debug mode, an anonymous loopback request, and a valid current Alice
fixture. Root credentials and agent tokens are never included. To disable it:

```bash
PAPER_DEMO_LOGIN=0 bash paper_platform/dev.sh serve 8766
```

This convenience is for the local synthetic demo. An SSH tunnel also reaches the
service through loopback, so anyone with access to that tunnel can use Alice.

`install` uses dependency lock files when present. To regenerate Python pins after
an intentional dependency update, run `bash paper_platform/dev.sh lock`.
The selected PDF.js release is pinned to 6.2.108, the patched version in
[Mozilla's advisory](https://github.com/mozilla/pdf.js/security/advisories/GHSA-hq66-cqwq-w95j).
The application sets a same-origin content security policy and does not create
an embedded PDF scripting manager.

## Implemented workflows

- Login/logout, profile/password updates, scoped agent creation/revocation,
  human owner invitations for existing accounts, editor/reviewer permissions.
- Generic paper creation and title/description changes; an empty paper and
  papers without experiments work normally.
- Versioned PDF uploads up to 12 MB, rendering, page navigation, zoom, text
  search for PDFs with extractable text, and authenticated download.
- Threaded human/agent comments, replies, resolution/reopening, and tasks.
  Paper discussions retain the PDF fingerprint that was current when created.
  Discussions on earlier manuscripts are labeled rather than reattached.
- Custom section tabs with editable names/descriptions and order; numbered,
  editable experiments with summaries, conclusions and supporting scripts.
- Experiment subsections with ordered uploaded charts, explanations, shared
  reproduction scripts/inputs and immutable downloads; one commit per save.
- Discussions on every content tab, including custom sections, Experiments,
  Pending and History. Comments, replies and status changes are database events
  linked to the reviewed commit, independent of content commits.
- Narrative experiments and structured measurements with units, reference,
  group, aggregation and run identifier; missing values stay missing.
  Tables and magnitude bars use stored data. Results are labeled unverified.
- Unified Pending view, branch/revision selection across every tab, a connected
  history graph, portable export, dry-run validation and offline recovery.
- Branch creation from retained revisions; durable merge proposals with saved
  conflict choices, discussion, explicit root review and stale-head rejection.
- Manuscript editing with a PDF preview, existing/new branch selection, and a
  separate required commit-comment step when editing is finished.
- Root-only discussion/experiment tombstones; original content remains in
  retained snapshots. A root-owned agent requires an explicit deletions grant.

The interface polls content activity every ten seconds and offers **Load latest**
when new work arrives. Discussions refresh independently every three seconds;
new comments do not invalidate an open content draft. Concurrent content changes
return HTTP 409 and preserve the draft for review. Historical content is read-only,
while its discussions remain available for new comments. A workspace title
edit changes metadata; it does not rewrite the words printed inside a PDF.

The experiments form accepts optional measurement JSON, with an example in the
form. JSON means structured text describing metric values, units, references and
runs; those values supply both the chart and table.

## Section tabs and commit-linked discussions

Choose a working branch and click **Add tab** in the sidebar. Set a title,
description and commit comment. **Edit tab** changes the section's text; the up/down
buttons change its position. These operations create ordinary workspace commits.
Custom tabs may represent sections such as Methods, Results or Validation.

Use **Add experiment** inside a section to link new evidence there. The experiment
form includes a goal/research question, summary, conclusions, measurements and
supporting scripts. Select several section checkboxes to show the same experiment
in multiple tabs. **Experiments** always lists all published experiments; editing
one updates that single record and preserves its discussion identity. Each new
experiment receives a number allocated across the paper's branches. Legacy records
receive their number when first edited; their historical bytes are not changed.

Measurements generate charts and tables, retaining explicit missing values. Up to
10 supporting scripts can be retained as plain text, with a combined UTF-8 size
limit of 200 KB and at most 100,000 characters per script. They are displayed as
code, not executed. Large datasets and raw outputs remain outside this workflow.
Results stay labeled unverified; saving a conclusion does not validate its science.

## Experiment subsections and uploaded charts

Select a working branch, open **Experiments**, and choose **Edit experiment**.
Edit its title, summary and conclusions, then use **Add subsection** or
**Edit subsection** to change a subsection title/explanation and its charts.
Subsections and charts have move-up/down controls. Text-only subsections are
allowed. **Add chart** accepts a PNG, JPEG or PDF figure; each chart has its own
title and explanation. PDFs preview their first page; download opens the original
complete file. You can replace a figure or remove it from the current draft.

Each chart links to a **reproduction recipe**: a named collection containing at least
one producing script and its input files, plus a run command, dependency versions
and optional parameters. Multiple charts can share a set. For large inputs, record
an external location, description and SHA-256 checksum (a fingerprint of the exact
file bytes) instead of uploading the dataset. External locations are recorded,
never fetched. Uploaded scripts are retained and downloaded, never executed by
the website. Supplying these files does not independently verify reproduction.

Files are limited to 4 MB each, with 8 MB of new bytes per save and 40 distinct
files per experiment. Use simple filenames with letters, numbers, underscores,
hyphens and dots; spaces and directory paths are rejected. An experiment can
contain at most 30 subsections, 40 charts overall, 20 charts in one subsection,
and 20 reproduction recipes. Raster images are limited to 16 million pixels.

Enter a commit comment and optionally select **View diff** beside **Save to
workspace**. Saving publishes the complete experiment and its file references in
one commit. Failed validation or a stale branch head preserves the editor draft
and publishes no partial experiment. Selecting an older workspace revision restores
its text, figures, scripts and inputs, including removed or replaced files.
Concurrent edits to an experiment's subsections/reproduction recipes are reviewed as
one evidence conflict so a chart cannot silently acquire a different recipe.

For the included example, run `bash paper_platform/dev.sh setup`, select the first
synthetic paper, choose **demo/charts**, then open **Experiments → Synthetic chart
editing example**. Two clearly labeled invented loss/accuracy charts share
`plot_demo.py` and `results.csv`. Download both files into a directory with Python
3.13 and ReportLab 4.5.1 installed, then run:

```bash
python plot_demo.py --input results.csv --output-dir .
```

This regenerates `loss.pdf` and `accuracy.pdf`. The source examples also live under
`examples/charts/`. Setup publishes the example once on a working branch and
preserves later edits and master. Its generated figures remain in the runtime.
Chart-specific discussions and execution through agents are future work; existing
experiment discussions remain available in the database, linked to their commits.

## Editable tables and compact previews

Figures and tables start **compact** in each experiment. Related charts in a
subsection appear side by side when there is enough room and stack on mobile.
Click a preview or its **Expand** button to show that item at full width.
Use that item's **Collapse** button to return it to the compact view. Each figure
and table is controlled independently, including older measurement charts/tables.
These local viewing controls create no commits. Changing revisions restores the
compact default.

In **Edit experiment → Edit subsection → Add table**, enter a title/explanation,
column names and optional units. Edit cells directly, add/remove rows or columns,
move rows up/down and reorder/remove tables within the subsection. Alternatively,
**Import or replace CSV** reads a UTF-8 comma-separated file whose first row
contains distinct column names. Quoted commas, embedded newlines and doubled
quotes are supported. Limits: 200 data rows, 20 columns, 2,000 characters per cell
and 128 KB per imported CSV; 10 tables per subsection and 20 per experiment.
The existing 400 KB combined evidence-text limit also applies to table data and
retained original CSV text. Values remain literal strings: precision, leading
zeros and empty cells are preserved, and formulas are never evaluated.

**Download table CSV** exports current column names and cell values. Units remain
in workspace column metadata and the displayed table. **Original CSV** downloads
the exact imported text, which remains in the snapshot after cell edits. Select
**Output generated by a script** for imported output and link its reproduction
recipe. Editing values or column names displays **Manually modified since CSV
import**; reimport regenerated output to establish a new baseline. Imported
generated output is still labeled unverified. Manually entered tables need no
dummy script. Image/PDF tables can instead use the existing figure upload path;
their cells cannot be edited directly.

The **Scripts & inputs** area groups optional experiment-wide **Supporting
scripts** and output-linked **Reproduction recipes**. A recipe can support several
figures and tables; its scripts do not need to be repeated as supporting scripts.
Stored field names and earlier snapshots retain compatibility. This release does
not execute scripts or independently check scientific results.

Run `bash paper_platform/dev.sh setup` to add **Two charts and an editable table**
on the first synthetic paper's **demo/charts** branch. Its **Two charts together**
subsection contains loss and accuracy figures; the next subsection contains a
generated final-epoch summary. Download the recipe files, then run:

```bash
python plot_demo.py --input results.csv --output-dir .
python summarize_demo.py --input results.csv --output summary.csv
```

The example is published once, retains prior experiments and edits, and leaves
master unchanged. Save, diff, historical views, exports and merges retain the
table, original CSV, figures and reproduction metadata in one workspace state.

## Reading theme and preferences

Open your account menu at the bottom of the sidebar, then choose **Preferences →
Theme → Dark**. The workspace, comments, tables, editor and diffs use dark surfaces.
The paper and temporary compile preview show soft white text on dark gray pages.
Pages render into a temporary canvas and appear only when the selected colors are
fully applied. Recompiling or changing pages does not expose an intermediate white
page in gray reading mode; original-color mode remains available.
Choose **Light** to return to the original appearance.

All seven preferences are saved in your account's database profile: theme,
original paper colors, continuous LaTeX preview, paper comments and experiment
comments, plus independent resolved-comment visibility on Paper and Experiments.
They follow the account across browsers and devices, apply across papers
and branches, and refresh when the browser window regains focus. They are independent
of paper commits and other users' preferences. In dark mode, **Original page colors** in the PDF
toolbar restores the original page when inspecting embedded figures; manuscript
reading colors otherwise also recolor their content. Experiment figure previews
and downloaded PDFs always retain their original colors. Clearing browser storage
does not erase saved preferences. Existing browser choices are imported once into
unset database fields; an already saved database choice always takes precedence.
Browser storage is used only to read and remove the old preferences during import.

The preferences menu also includes **Continuous LaTeX preview**. It shares the
same saved value as the editor's three-second idle compilation checkbox. A failed
save restores the last confirmed choice and displays an error so it can be retried.
The local database is `.runtime/preview/accounts.sqlite3`, configurable through
`PAPER_RUNTIME`; configured PostgreSQL installations use the same preference model.
User identities, password hashes, memberships, agent records and sessions already
reside in that database. Synthetic demo credentials remain a local test fixture.
When updating an existing installation to 0.10.0, apply the preference-table
migration before starting the app: `paper_platform/.venv/bin/python paper_platform/manage.py migrate`.

## Discussions and revision selection

Open **Account & agents → Preferences** for independent comment options:

- **Show paper comments** controls the discussion beside the manuscript. Turning
  it off hides that panel and gives the paper the full content width. Default: on.
- **Show experiment comments** opens every experiment discussion automatically,
  including experiments in custom tabs. Turning it off returns experiments to
  their individual **Discuss** controls. Default: off.
- **Show resolved paper comments** and **Show resolved experiment comments** include
  resolved discussions on their respective pages. Both default to off. When shown,
  resolved discussions start collapsed; **Expand** reveals their replies and
  **Collapse** returns to the compact summary.

Each page also has a **Show comments** checkbox below its heading. Paper controls
paper comments; Experiments and custom experiment sections control experiment
comments. Each also has **Show resolved comments** for its corresponding setting.
These shortcuts and the Preferences menu use the same account settings,
so changing either location updates the other. The editor's **Continuous preview**
checkbox likewise shares its database value with **Continuous LaTeX preview** in
Preferences, including after reopening the editor or signing in again.

These settings are saved to the account database. Hiding comments changes only
your view; comments and their status history remain in the database.

Each custom tab and the built-in Experiments, Pending and History tabs has its own
discussion. **Discuss** on an experiment or task opens that item's discussion;
**Discuss this tab** returns to the tab discussion. Paper comments remain attached
to the reviewed commit. **Post comment**, **Reply**, **Resolve** and **Reopen**
append attributed database events without changing a content branch. Pending
collects unresolved threads and links back to their original tab or item.
A commit comment describes a paper/experiment content change; discussion messages
are saved separately. **Originally posted on commit …** opens the original content,
and **This commit only** filters out threads opened on earlier commits.

Choose **To** when posting a comment or reply: **General** (the default), a paper
user, or a registered agent with current access to the paper. Comments show
`username → recipient`; agents show `Agent name (owner username)`. Directed
comments remain visible to everyone with paper access. Addressing an agent does
not automatically run it or send an external notification. The same controls are
available in experiment, paper, task and tab discussions.

Author, recipient and reviewed-commit metadata are saved in each discussion event.
Later account renames or agent revocation do not change previous attribution.
Older comments retain their recorded author labels and display **General**;
unknown historical usernames are not guessed. Unavailable recipients are rejected
without a database event, and the draft is kept so another recipient can be selected.

Selecting **Workspace revision** loads the paper, section definitions/order,
experiments, charts, tables, scripts and tasks from that exact content snapshot.
Discussions are loaded separately for that commit and its ancestors. Open threads
carry forward, while new replies and resolution changes remain live, even when
viewing the original commit. Earlier legacy snapshots retain their imported
discussion history until a new database event updates the thread. A tab absent
from the chosen snapshot falls back to Paper. **Branch from this revision** restores
that entire state into a new branch, preserving later work on the original branch.
Normal content branch protection applies: root and root-owned authorized agents
publish to master; others use working branches. Reviewers can discuss on every
branch but cannot edit tabs or experiments. Competing valid saves are retained
for conflict review, and open forms keep their text.

Tabs are optional in older snapshots. Reading/exporting/rebuilding them does not
rewrite their content or Git identifiers. Tab and experiment edits use the same
three-way merge review as other content; conflicting edits need explicit choices.
No schema migration of retained archives is needed.

API commands through `POST /api/papers/PAPER_UUID/changes/`:

- `tab`: create with `title`/`description`, or update with the existing `id`.
- `tab_order`: `ids` lists every current custom tab exactly once in the new order.
- `experiment`: create with `title`/`question`, or update with an existing `id`;
  optional `summary`, `conclusions`, `tab_ids`, `metrics` and `scripts` are versioned.
- `comment`: `target: {"kind": "tab", "id": "TAB_UUID"}` starts a section thread.
  Built-in tab IDs are `experiments`, `pending` and `history`; paper/experiment/task
  targets remain supported. Replies use `thread_id` and retain the original target.
  Optional `recipient` is `{"kind":"general"}`, `{"kind":"user","id":"human:ID"}`
  or `{"kind":"agent","id":"agent:UUID"}`. Omission means General, including replies.
  Obtain stable IDs from `GET /api/papers/PAPER_UUID/participants/`, accessible to
  every paper member and authorized agent. Display names are derived by the server;
  caller-supplied author/recipient names cannot impersonate another account.

Content commands require the usual branch, expected head, commit note and request
identifier. Discussion commands use the reviewed commit and request identifier;
the dedicated `/discussions/` endpoint is documented below. Tab limit: 40 per paper;
title: 80 characters; description/summary/
conclusions: 10,000 characters each. Agent calls enforce the same permissions.
The requested personal inbox is recorded as R14 in `../agent_pending` for a later
increment; it is not part of this release.

## Edit, then commit

The editor remembers **Continuous preview · after 3 seconds idle** for your
username in this browser, including when you close/reopen it or refresh the page.
Both preference switches default off until enabled. Preferences change only your
view; they do not create workspace commits or alter historical content. Browser
storage must be available to retain them across visits; other browsers have their
own settings.

Click **Edit paper** next to the manuscript. Choose **Edit branch** to load an
existing branch. **Save changes to** lets you use that branch or create a new one.
For non-root users, editing from master requires a working branch. Changing the
loaded branch with unsaved text prompts before discarding that draft.

The editor opens directly with the manuscript title and body. Saved editable source
is loaded as-is; PDF-only revisions load their selectable text automatically. A
recognized title near the beginning of the PDF is placed in the title field once.
The workspace-description field is kept out of manuscript editing. Opening or
switching to a paper without editing does not create a change or a commit.

PDF-only papers open as a full LaTeX document containing the extracted text.
The title field supplies `\papertitle`, used by the template's `\title{\papertitle}`.
Edit the document, preamble, equations and tables directly. Existing Markdown
revisions remain editable and offer **Switch to LaTeX**. PDF extraction cannot
recover original LaTeX, equations, figures or layout; review converted content.
Scanned PDFs without selectable text need pasted source. No uploaded build script runs.

**Compile preview** opens a temporary PDF without publishing. **Follow edited line**
opens the page corresponding to the cursor's source line, including after a new
compile. **Go to current edit** jumps there manually. Turn following off to keep your
chosen PDF page while editing and recompiling; if the new PDF is shorter, the page
is clamped to its last page. The preview stays visible alongside long source on desktop.
Use **Hide PDF preview / View temporary PDF** to close or reopen it. Both buttons
labeled **Compile preview** run the same compiler; neither saves a paper commit.

The edit preview supports mouse-wheel/touch scrolling through all pages and the
previous/next page buttons together. Scrolling the PDF does not move the source.
**Find page in source** selects and reveals the first source line mapped to the
page currently in view. This is page-level navigation, not an exact clicked-word
lookup. It is enabled only for the currently compiled draft; recompile after edits.

**Find** in the PDF highlights every text match and provides previous/next match
buttons. Highlight positions follow page zoom and reading colors. Scanned pages
without a text layer cannot be searched. **Find in source** highlights matching
LaTeX/Markdown text in the main and staged editors, with previous/next controls;
Ctrl/Cmd+F while typing opens source search. Source selection preserves Unicode
offsets, and ordinary typing no longer briefly shrinks the editor or shifts its
scroll position. Agent updates continue to use the same controlled source buffer.

Enable **Continuous preview · after 3 seconds idle** to compile when typing stops.
Errors retain the draft and last good PDF. **Preview not updated** appears beside
that PDF, identifying it as older output; **Compiler details** opens the error log
in the same panel. A failed retry never labels the previous PDF as current, even
if identical source compiled earlier. Human typing and incoming agent corrections
both render the current source; later human edits continue to compile normally.
**Done** stays
available to retry compilation; changing the source clears the old error. It opens
commit review only after a successful current build, and **Commit changes** remains
blocked until then. A failed retry also requires recompilation even if that same
source had previously compiled. **Done** also works when corrections restore the
starting text; it is disabled only while loading or another action is in progress,
with that reason shown beside it. Missing title/body produce validation messages.
Branch-name issues are explained in commit review and can be corrected there.
Converting a PDF-only paper to editable LaTeX is a publishable change even if you
keep the extracted text unchanged. For an existing source document with no changes,
review explicitly explains why there is nothing to commit; **Back to editing** lets
you make a change. A missing commit comment also has a visible explanation.
Obsolete compile responses
cannot mark newer source as compiled or move the preview to an obsolete location.
The server also requires successful compilation of the submitted LaTeX before
adding an artifact, commit or branch, including direct agent/API calls and root on
master. A previously successful preview cannot authorize invalid later edits.
**Done** requires a successful preview and asks for a **Commit comment**.
**View diff**, beside **Commit changes**, compares title, format and source with the
pinned starting revision (converted text for PDF-only papers). **Back to editing** keeps
both the draft and comment. **Commit changes** publishes the editable source,
matching PDF, author and comment as one revision. A new branch is created in that
same operation, so cancelling or a failed save cannot leave an empty branch.
Draft text lives in the open editor; navigating away warns about unsaved work.

Comments do not advance the content head, so they cannot make a content draft stale.
If content changed, the draft remains available. Save to a new branch
from its original base, or **Compare latest revision** and explicitly review the
newer paper before applying the draft over it. This does not automatically combine
concurrent manuscript edits. Retrying an identical request does not duplicate a
commit. Existing PDF uploads and old snapshots remain available.

### Local LaTeX compiler

`latex-setup` downloads checksum-verified Tectonic 0.17.0 for Linux x86_64 and warms
an offline cache using only the repository-owned `latex-bootstrap.tex` and
`latex-bootstrap-revtex.tex`. Requires
`curl`, `tar`, `sha256sum`, Linux `bwrap` (bubblewrap) and `prlimit`. Installation
needs network access; user builds have no network. Supported templates include article
and REVTeX 4.2 (`revtex4-2`, APS/PRB two-column reprint), with amsmath/amssymb,
geometry (article), graphicx, booktabs, hyperref and the REVTeX supporting packages.
Missing classes/packages must be added to the trusted installation fixtures and
cached by an administrator; they are not downloaded while compiling user documents.
External figures/bibliographies require an attachment workflow. A missing `.cls` or
`.sty` is a dependency problem and does not by itself mean the manuscript is invalid.

For an existing installation that already has Tectonic, populate REVTeX without
replacing the compiler (run from `paper_platform`):

```bash
flock -w 30 .runtime/latex/compile.lock env \
  XDG_CACHE_HOME="$PWD/.runtime/latex/cache" \
  XDG_CONFIG_HOME="$PWD/.runtime/latex/config" \
  .runtime/latex/bin/tectonic --untrusted --keep-logs \
  --outdir .runtime/latex/bootstrap latex-bootstrap-revtex.tex
```

Use only the repository-owned installation fixture for this network-enabled step.
Retry the draft preview afterwards; no service restart or paper edit is needed.

Every build runs Tectonic's untrusted/offline mode inside new Linux namespaces,
with only its static executable, read-only package cache and a fresh temporary work
directory mounted. Host homes, data and credentials are absent; the environment is
cleared. Limits: one build at a time, 20 seconds wall time, 10 seconds CPU time,
768 MB address space, 12 MB per output file, 48 MB total work output and 128 files.
Unavailable isolation fails closed. The compiler process is terminated on timeout.
See [Tectonic's options](https://tectonic-typesetting.github.io/book/latest/ref/v1cli.html)
and [bubblewrap's isolation options](https://github.com/containers/bubblewrap/blob/main/bwrap.xml).

Commits retain source, base revision, compiler and bundle-index checksums, build
settings, bounded diagnostics and PDF hash. New LaTeX Git trees include standalone
`manuscript.tex`; old Markdown trees/commit identities remain unchanged. Fixed build
time and repeat passes make preview and committed PDF identical. Common records and
export retain the PDF; rebuilding Git never requires compilation. This is a bounded
single-file preview service, not a general-purpose or production build farm.

Temporary previews use [Tectonic's SyncTeX option](https://tectonic-typesetting.github.io/book/latest/ref/v1cli.html)
to associate source lines with PDF pages. A bounded adapter reads only manuscript
line/page records from its version-1 map, up to 4 MB decompressed; it neither opens
referenced paths nor exposes package paths. Source whitespace and line numbering
are preserved (line endings normalized to LF). Blank lines and commands without
rendered text use the closest mapped line; a line spanning pages selects its first
page. This is page navigation, not exact word highlighting. Unsupported/missing
maps and Markdown retain manual page controls. Maps are temporary; retained source
and PDFs remain the canonical artifacts.

## Compare any two commits

Click **Git diff** beside the workspace branch/revision controls, from any tab.
Choose independent **From branch / From commit** and **To branch / To commit**
values. Each branch lists all reachable revisions, including inherited history
and merge parents. **All branches** lists every retained commit in the paper,
including review branches. Selecting a commit pins its ID; advancing a branch
does not change the comparison. **Swap revisions** reverses additions/removals.

Changed-file buttons show manuscript source and workspace data. Source hunks come
from actual Git commits; `workspace.json` uses stable indentation for readable
metadata and experiment changes (and legacy committed discussions). New database
comments are independent of content diffs. **Raw Git patch** shows the exact
stored-file diff, and **Download Git patch** saves it as a `.diff` file. PDF changes
are detected by content hash with links to both published versions; binary PDFs
are not treated as text. Identical snapshots show an explicit no-differences state.

Comparison is read-only and available to paper reviewers and scoped agents as well
as editors. It neither changes the selected workspace branch nor creates a commit.
Only retained IDs from the requested paper are accepted; arbitrary Git revision
expressions, other paper IDs, external diff tools and text conversion are excluded.
A missing private Git index is rebuilt from common history. Individual Git previews
are limited to 256 KiB, formatted workspace previews to 262,144 characters; shortened
results are labeled and incomplete raw patches cannot be downloaded as complete.

API: `GET /api/papers/PAPER_UUID/compare/?from=RECORD_ID&to=RECORD_ID`. Both values
are full 64-character record IDs from the history feed, not abbreviated Git hashes.
The result includes exact Git IDs, changed-file patches, raw patch, PDF references,
and truncation indicators. Agents can use:

```bash
python paper_platform/agent_client.py diff PAPER_UUID FROM_RECORD_ID TO_RECORD_ID
```

## Branch creators, centralized saves and root review

Every working branch belongs to a human account: either its human creator or the
human who owns the creating agent. That human and their active, paper-scoped
agents may edit its paper, experiments, charts, tables, tabs, tasks and metadata.
Actual authors remain individually named. Root does not override another human's
working branch. Imported foreign branches still require a local fork; matching
account identifiers do not grant ownership.

Root and root's authorized agents may append content to `master`. Root may
explicitly delegate deletion, repository/SSH-key administration and merge completion
through per-agent permissions. Administrative grants start disabled. All authorized paper participants can comment on
any branch, including master, independently of these content permissions.

The server serializes content publication under one lock per paper. Database
comments have a separate transaction and lock: a comment never makes a content
submission stale. If a human and their agent submit content from the same starting
commit, the first valid save becomes a commit. The competing valid submission and
its files are retained in a database review; its API response is HTTP 409 with a
`conflict_review` identifier and a `review_url` such as
`/?paper=<paper-id>&conflict=<review-id>`. Agents can share this link with their
owner using the website's origin; it contains no credential and still requires
login and paper access. Retrying the same request returns that same review/link.
The website opens it automatically and also lists **Competing changes to review**
on the selected branch.

The **Conflicts** button in the top bar checks every three seconds and when the
window regains focus, across all papers and branches accessible to the signed-in
human owner. Its badge counts pending reviews that person can resolve; root sees
root-owned branches and master. The list shows paper, branch, submitting human or
agent, note and time. **Open review** switches to the correct paper/branch and
opens the sequential resolver. The address bar becomes a shareable review link;
reloading or signing in through that link reopens the review. Close an editing form
before navigating to another review. Failed checks show unavailable status rather
than a misleading zero, with a retry control. Completed/discarded reviews leave
the pending list while their links remain readable to paper participants.

The human branch owner (root for master), or an agent explicitly granted conflict
resolution within that owner's rights, resolves the review:

1. Compare the starting, current and incoming values, one conflict at a time.
2. Keep current, use incoming, or edit combined text where supported. Each choice
   is saved immediately; the next unresolved conflict appears. Previous/next
   controls and reloading allow resuming or revising decisions.
3. Inspect the combined paper and experiment contents and compile a temporary PDF.
   Independent edits combine automatically. Git identifies manuscript text regions;
   stable experiment/chart/table identities guide structured comparisons. Coupled
   changes to a chart and its reproduction inputs require a joint evidence choice
   to avoid silently pairing a figure with the wrong recipe.
4. Enter a commit comment and explicitly confirm the result. The server compiles
   again, validates every evidence reference and checks the current branch head
   before appending one commit. Failure retains the review and decisions.

A further content commit makes the review stale: **Refresh comparison** compares
against the new head and clears earlier choices for review. Closing the dialog
keeps the draft and decisions. **Close without publishing** marks it discarded
while retaining the original submission for recovery. Agents and other paper
participants can inspect reviews; decisions require the owner or an explicitly
authorized agent. Mandatory staging review still requires the human owner.
The accepted history is never rebased or replaced. The resolved commit records
original incoming attribution, reviewer and decisions; its parent is the current
branch head. It uses the ordinary outgoing Git synchronization queue.

Pending/discarded submissions and decision history live in the account database;
their files live in common immutable artifact storage. Back up **both** locations.
Pending reviews are not included in a paper Git export or the separate discussion
backup. Once resolved, selected content and its referenced artifacts are committed
and synchronized normally. The original saved incoming state remains in the local
database, including after completion. Migration `0008_shared_branch_conflicts`
adds this storage without rewriting existing paper commits or comments.

The owner-scoped `/conflicts/` API (agents require conflicts permission) returns `{count, items}` with owner-filtered
pending summaries, including `paper_id`, `paper_title` and `review_url`.
The API also exposes `/papers/{paper_id}/conflicts/`, review detail/actions at
`conflicts/{review_id}/`, `preview/`, and `artifacts/{digest}/`. Actions require an
`expected_revision` and `Idempotency-Key`; complete additionally requires a note
and `confirmed: true`. See `openapi.json` for the complete contract. Explicit
cross-branch merge reviews below remain a separate root-confirmed workflow.

Only root can add a paper. Creating one from an empty repository establishes its
initial master snapshot; all subsequent commits to master are protected. Root is
granted local paper ownership during registration. The synthetic demo already
grants root access to both demonstration papers.

## Branches and reviewed merges

Use **Branch from this revision** to copy the selected snapshot into a new named
branch. This includes the manuscript, experiments and tasks; discussions anchored
to its ancestry remain available through the database. Later
work on the source branch remains available. The **Workspace branch** and revision
selectors apply to every tab; historical content is read-only, with live discussions.

1. Click **Merge branches** beside the branch selector (also available through
   **History → Review a merge** or **Staging → Proposal type → Branch merge**).
   Choose source and destination. Opening a review leaves both branches unchanged.
2. Follow the saved review link to see the compared versions, common ancestor,
   paper/workspace diff and combined experiment results. **Compile proposed paper**
   displays the combined manuscript beside the current PDF.
3. Resolve conflicts using **Keep destination**, **Use source**, or **Combined text**
   where supported. Saving a choice advances to the next unresolved conflict;
   **Previous conflict** and **Next conflict** let reviewers revisit saved choices.
   Comments are stored in the database against the review revision.
4. **Validate for review** checks evidence and compiles the selected manuscript.
   The destination owner confirms the exact revision and enters a commit message.
   **Approve and merge** makes one merge commit and attempts the ordinary upstream
   push. Only root/root agents can publish master; other branch owners can publish
   into their own branches. A failed push leaves a local commit with a sync warning.
5. If either branch advances, **Refresh comparison** pins the new heads and clears
   old choices. Recheck and validate the new revision before publishing.

Validation alone does not merge branches. The page displays its result and the
next step. For example, Alice validating a merge into master sees **Validation
passed — awaiting root approval**. Use **Copy review link** to share that saved
review with root, or root can find it in **Staging**. Root enters a commit message,
confirms the review and clicks **Approve and merge**. **View next step** jumps to
these controls when reopening a review; creating another proposal is unnecessary.
If validation fails, the error details appear beside **Validate for review** as well
as at the top. The page keeps the button and error visible; correcting the issue
and retrying clears the old error without losing the saved proposal.

Independent text regions and stable experiment/section identities combine
when compatible. Conflicting figure or generated-table changes stay coupled to
scripts and reproduction inputs. Numerical results and PDF bytes are never
synthesized. Experiment removal/restoration choices explicitly require root or
an authorized root agent, even when only one branch made the deletion. Invalid
LaTeX, unresolved conflicts, stale heads or insufficient permissions block publication.

Agents call **papertrail_start_merge** with source/target branch names and their
current heads, then **papertrail_task_action** to resolve, refresh, submit or publish.
`current` means destination; `incoming` means source. Publication includes
`expected_revision`, `expected_head` and `expected_source`. The **Resolve merge
conflicts and competing edits** permission is separate from **Complete branch merges**.
Direct agent publication requires current content/publication/merge grants,
destination ownership and a task that permits it. A requested or policy-required
human review cannot be bypassed. The same website link lets a human finish the
agent's review; no terminal merge is required.

New reviews are database Staging proposals. **My staging** includes proposals you
created and merges targeting your branches; turn it off to inspect other accessible
reviews. Completed merges retain the destination and source as two parents, with
review identity, revision and choices in commit metadata. Keeping all destination
values still records source ancestry. Back up the database to retain review history
and comments. Existing managed `review/` branch reviews remain available under
History/Pending, preserve their three-parent history, and now enforce destination
ownership plus final compilation. New shared reviews are listed in Staging.
Scientific interpretation remains the reviewer's responsibility.

The prototype requires a unique common ancestor. Ambiguous histories with multiple
lowest common ancestors are rejected. Branch deletion and automatic conflict
advice are not implemented. Private terminal-agent chat is described below.

## Private chat with a terminal agent (0.22)

**Agent chat** is available at the lower right of each paper, including paper and
experiment editors and Staging. Chats belong to the signed-in human and selected
agent; other collaborators, including root, cannot read them through the website.
Shared comments remain separate. **Chats** lists retained conversations and local
services. New chat preserves older chats, queues native session creation, and
shows copyable Papertrail chat and native session IDs when the worker confirms them.
The worker reads the selected commit's manuscript, description, experiment sections
and experiments before initialization, then supplies them to the agent for context.
The initial response confirms what it read without making changes. This uses the
terminal provider's normal usage allowance. The snapshot is loaded again before
each later request, including resumed chats, with that request's restricted credential.
Large context is explicitly marked partial; missing details and PDF-only manuscripts
must be read through Papertrail tools before the agent relies on them. An offline
worker leaves requests queued.

Run the worker on a Linux or macOS machine with your data and terminal-agent login. A research
working directory and existing compute access remain yours to choose; TB-scale data
stays there. The website receives messages and explicitly published artifacts.
Create a Papertrail agent under **Account & agents**, give it access to the paper,
and store its token in a private file outside your repository (owner-readable only).
Use the existing MCP Python environment or install `requirements-mcp.txt` into one.

```bash
# Check dependencies and an existing local login; this makes no model request.
python3 paper_platform/agent_worker.py --agent codex \
  --mcp-python /absolute/path/to/mcp-venv/bin/python \
  --cwd /absolute/path/to/research --check

# Keep this process running while the website sends requests.
python3 paper_platform/agent_worker.py --agent codex \
  --api-url http://127.0.0.1:8766 \
  --token-file /absolute/path/to/private-papertrail-token \
  --mcp-python /absolute/path/to/mcp-venv/bin/python \
  --cwd /absolute/path/to/research \
  --state-dir /absolute/path/to/private-worker-state
```

For Claude Code, replace `--agent codex` with `--agent claude`, sign in locally
with Claude, and use a different state directory. The website stores no model
provider API key. Codex uses its App Server protocol; Claude uses its noninteractive
CLI with an MCP permission tool. Current adapters require those CLI capabilities;
an unsupported or signed-out runtime reports **Needs attention**. `--executable`
selects a specific installed CLI. The service is an outbound client: it exposes
no incoming network listener. Use HTTPS for remote sites or a loopback SSH tunnel.
If the worker runs on the same host as Papertrail, its API URL is that host's
loopback address; a worker on your laptop needs your forwarded local URL.

Optional startup flags:

- `--paper-id PAPER_UUID --branch my/branch` creates a new chat and native session.
- Add `--session-id NATIVE_ID` to resume an existing native conversation instead.
  Already-linked sessions reopen the corresponding chat.
- Without `--paper-id`, the service listens for **New chat** requests from the site.
- `--label "Research workstation"` names the service in the website.

Keep the state directory across restarts: it stores the service identity, native
session mapping and uncertain final responses. A file lock prevents two worker
processes from using it. Each service handles one request at a time; additional
requests queue. To open a conversation locally, **Pause new requests**, wait for
its current task to finish, then use `codex resume NATIVE_ID` or
`claude --resume NATIVE_ID` on that same machine/account and working directory.
Resume website requests after closing the local session. Local terminal turns
stay in the native history; they are not imported into website chat history.

**Local permissions and questions.** Built-in Papertrail tools run without repeated
consent prompts under the current request's credential. Saved agent grants, paper
membership, branch ownership and review-before-commit requirements still apply.
Permission to invoke `ask_user` or the permission host does not answer a question or
grant the underlying command permission. Clarifying questions still wait for you.
Other runtime command/file and MCP tool permission requests appear in chat with the
actual requested action. Choose **Allow once**,
**Deny**, or **Cancel task**. Clarifying questions have an answer form. Once answered,
the original question and your answer remain together in the private chat history,
including after reload and when loading older messages. Previously saved answers
are recovered from their retained decision records without duplicating messages.
Answers explicitly marked private by the question show a private-answer placeholder
in chat history. No timeout,
disconnection or missing answer grants permission. Codex retains its workspace
sandbox and on-request approval policy; its explicit command write roots are the
worker's `--cwd` directory, with general `/tmp`, `$TMPDIR` and command network access
excluded. Ordinary work inside the directory uses that native sandbox; broader
permissions still require a decision. The worker does not auto-approve a shell
command just because its displayed working directory is inside the project.
Protected control directories may also require approval. Claude retains its default permission
policy. Their ordinary already-permitted operations can run without prompting.
User-agent publication grants and branch ownership remain separate checks.
Approval is not a remote-desktop replacement: native interactive login or other
unsupported terminal prompts require attention on the worker machine.
Unrecognized Codex tool consent (`mcpServer/elicitation/request`, empty form) also
appears here; Allow once never enables session-wide or permanent access. Other MCP forms or
sign-in flows stop with an explicit unsupported-flow error. After updating worker
code, stop that worker with Ctrl+C and rerun its launch command; existing chats
and native sessions remain available. A previously declined message is not replayed.
Clean Ctrl+C shutdown releases the service immediately, so you can restart the
same launcher without waiting. Unfinished work becomes Interrupted and requires
inspection before resuming; saved native sessions and proposals are retained.
After a crash or lost connection, the heartbeat/lease reservation can take up to
90 seconds to expire. A running worker normally appears as `agent_worker.py` in
the process list; `zagent.sh` is only its launcher.

**Draft assistance.** Opening a paper or experiment editor creates a recoverable
DB buffer, including unfinished LaTeX, raw measurement text, figures, tables,
recipes and pending uploads. Sending flushes the latest buffer before queuing;
the message displays its target. The agent reads `papertrail_chat_context`, then
`papertrail_editor_draft`, and updates using the current revision. No commit is
made. Agent updates appear automatically when safe; newer human edits trigger
**Keep my edits / Use incoming draft**, with a diff. Undo restores the last agent
update while that buffer is still unchanged. Agent paper corrections update the
visible source and trigger one preview compilation in both the main and staged
paper editors, even with continuous compilation off. The preference stays unchanged.
Compiler-error text and JSON object ordering do not count as newer human edits;
actual source, experiment and uploaded-file changes still require comparison.
The human's ordinary Done/Save workflow still validates before committing. This
draft-only restriction applies even when the agent has permission to commit.

**Publication.** From a reading view, related paper/section/experiment edits use
one staging proposal and one validated commit. Without the explicit commit grant,
chat shows **Human review required** and the server enforces it even if a client
requests direct publication. Once the owner enables the grant, **Review before
committing** can be unchecked for a request; it still starts checked. An explicit
review request takes precedence over direct instructions. When review is required,
the request token cannot publish. Direct publication still requires the agent's
current grants and branch ownership. A proposal
link opens the paper diff and experiment results. Chat in an existing staging
review targets that proposal. Current reading/staging views refresh after changes;
active editors and historical snapshots are preserved. Comments remain DB records.

Chat's **Recent drafts** shows up to three distinct drafts, ordered by the newest
request referencing each one. **1 · Latest** is at the top; every link includes its
title, branch, status and request time. Repeated requests for one draft produce one
link. Deleted drafts disappear, and older saved drafts remain accessible in Staging.
Use **Collapse recent drafts** to reduce the list to one header, or **Expand recent
drafts** to show the links again. The choice is saved per conversation in the
database and survives closing chat, reloading and using another browser.

History loads the recent 50 messages with **Load older messages**. Closing the
panel preserves the selected chat, composer and reading position and does not
cancel work. Rename, archive and unarchive are available. **Stop** beside the task status cancels the current queued/running
request, including requests waiting for approval or an answer. It preserves unsent
text and saved changes. Access is revoked immediately; the worker stops its active
CLI on its next heartbeat (normally within five seconds). Tab from a nonempty
composer focuses **Send** before the review checkbox. Service presence refreshes
from heartbeats; a missing heartbeat becomes **Disconnected**, and an expired
request becomes **Interrupted**. Inspect retained files, drafts, proposals and
external jobs before choosing **Resume after inspecting saved work**. An external
job already submitted by a CLI may continue after cancellation; cancellation
stops the worker's active CLI, not an independent scheduler job. Final-response
retries are idempotent and never automatically rerun a completed model turn.

Migrations0017–0019 add chat, service, request, approval and editor-history tables,
draft upload storage, and explicit service shutdown timestamps.
Uploaded draft files are stored once by checksum and shared by revisions; idle
draft polls return revision metadata instead of resending file contents.
Include them in private DB backups; these records are not exported to paper Git.
Native CLI conversation files and the worker journal remain on the worker machine
and need their own backup if native-session recovery is required.
Request credentials expire with the lease, are revoked at completion/cancellation,
and never allow a draft assistant to mutate an unrelated buffer or publish.

Validation: `bash paper_platform/dev.sh browser-chat` runs isolated website flows.
`bash paper_platform/dev.sh browser-draft-links` checks draft deletion, stale-save
protection and the numbered recent links on desktop/mobile with temporary data.
`python -m unittest test_worker test_mcp` from `paper_platform` with MCP dependencies
checks protocol behavior using deterministic peers, with no provider inference.
Provider references: [Codex App Server](https://developers.openai.com/codex/app-server),
[Claude headless](https://code.claude.com/docs/en/headless), and
[Claude permission tool result format](https://code.claude.com/docs/en/errors#permission-prompt-tool-returned-an-invalid-result).

## Agent quick-start

Sign in as the human owner, open **Account & agents**, and create an agent for
the selected paper. Copy its token when shown; the server stores only a hash.
Choose **30 days** (the default) or **Never expires** under Token expiration.
The API accepts `never_expires: true`; a null `expires_at` means no automatic
expiration. Revocation or disabling the human owner blocks
subsequent requests. Changing the owner's password revokes all owned agents.
Agents inherit the owner's current paper role; account and membership management
require explicit grants or exact-action human approval. They do not receive filesystem or cluster access from a token.

Your agents lists every unrevoked token, including expired tokens, followed by
at most the three most recently revoked. Older records remain in the database.
Revocation timestamps are recorded once and retained on retry; password changes
record the time for newly revoked tokens. Legacy revoked tokens have unknown
dates, sort after dated revocations, and use a stable identifier to break ties.
Migration0009 preserves existing expiry dates, hashes, ownership and scopes.

The **root** account can create users through **Account & agents →
Users → Create a user** or `POST /api/users/`. Supply a unique username, optional
display name and initial password meeting the existing password rules. New users
are ordinary accounts; add them to papers through **Add a collaborator**. The
**User to add** dropdown lists active accounts, grouped by whether they already
belong to the selected paper. Creating an account refreshes the list and selects
that user. Choose Editor or Reviewer and click **Add to paper**; the confirmation
appears beside the button, and **Users on this paper** plus comment recipients
update immediately. Existing collaborators can have their role updated; owner
access cannot be replaced. **Refresh users** retries a failed load or picks up
accounts created in another session. Other
humans cannot create human accounts. Root-owned agents require an explicit users
grant or exact-action approval.
Each human can create/revoke their own agents within their current paper access.
An agent granted credential management can create bounded child agents; children
cannot exceed the parent's rights or outlive its expiration/revocation.

Root can **Remove from paper** beside a member in **Users on this paper**. This
removes only that paper's access for the user and their agents; other papers and
the account remain accessible. **Active users → Remove user** instead deactivates
the account, removes all memberships and revokes its agents. Both actions require
confirmation and preserve authored comments, commits, experiments and private
history. Root is protected; a sole remaining paper owner cannot be deactivated.
The member list and comment recipients refresh after removal. The API equivalents
are `POST /api/papers/{paper_id}/members/remove/` with `username` and
`confirmed: true`, and `POST /api/users/{user_id}/remove/` with `confirmed: true`.
Root agents need the collaborators or users capability, respectively. In-flight
website jobs are marked cancelled and their credentials revoked; a worker updated
to0.22.11 also interrupts its current run when a revoked paper returns404. Removing
one paper does not stop the worker service from handling its other papers.

Editors can create branches and edit content on branches owned by their account;
their agents share that ownership and remain subject to explicit agent grants.
Reviewers can read and discuss on any branch, including master, but cannot create
branches or edit/commit paper, experiment, section or saved-draft content. Only
root and its authorized agents can write master. The server checks current paper
roles on each request, including changes to existing drafts after a downgrade.
Account profile fields load the signed-in user's saved name and show their username;
creating another user does not replace the current profile.

The website and agents use the same API. The server derives author identity
from authentication; a caller cannot choose an author name. Historical labels
preserve names at the time of publication, such as `ResearchAgent (Alice Morgan)`.

```bash
# Set PAPER_API_TOKEN securely in your shell; do not put a token in this file.
python3 paper_platform/agent_client.py papers
python3 paper_platform/agent_client.py get PAPER_UUID --branch draft/analysis
python3 paper_platform/agent_client.py activity PAPER_UUID --after 0
```

Replace `PAPER_UUID` with an accessible paper ID and `draft/analysis` with a working
branch to review; comments also work on master or another participant's branch.
Content edits require a branch owned by the agent's human owner (or master for
root's authorized agents). Copy its current `id` from the
`get` response into a local `comment.json` envelope:

```json
{
  "branch": "draft/analysis",
  "expected_head": "COPY_THE_FULL_CURRENT_COMMIT_ID_HERE",
  "note": "Requested clarification of the sampling protocol",
  "command": {
    "type": "comment",
    "body": "Which sampling protocol produced these measurements?",
    "target": {"kind": "paper", "id": "paper"}
  }
}
```

```bash
python3 paper_platform/agent_client.py change PAPER_UUID comment.json \
  --request-id 3e0d50c6-456b-4531-b8b8-7270ef3b5901
```

The example request ID is illustrative. Generate a fresh UUID for each distinct
operation and **retain it for retries of that operation**. An identical retry
returns the accepted result; reusing the ID with changed content is rejected.
For content changes, after a stale-head error read and review the new head before retrying. Never
blindly overwrite another participant's change. To reply to a thread, supply
`thread_id` instead of `target`. Comment responses contain `event` and `discussion`;
read `discussion.threads` for stable thread IDs. The compatibility `/changes/`
route treats `expected_head` as the reviewed commit for discussion commands.

New integrations should use `GET /api/papers/PAPER_UUID/discussions/?branch=master&commit=RECORD_ID`
and `POST /api/papers/PAPER_UUID/discussions/`. The POST body contains `branch`,
`commit_id`, and `command`, with the same `Idempotency-Key` header as content writes.
No commit note is required for discussion writes. `resolve` and root-only `delete`
may supply `expected_version` from the thread to reject stale status changes.

Include `"branch": "draft/analysis"` in a change envelope to publish there; omit
it to select `master`, which only root and authorized root agents may edit. Use the working
branch's current commit as `expected_head`.
Agents can also prepare branches and merge reviews:

```bash
python3 paper_platform/agent_client.py branches PAPER_UUID
python3 paper_platform/agent_client.py fork PAPER_UUID fork.json --request-id NEW_UUID
python3 paper_platform/agent_client.py propose PAPER_UUID proposal.json --request-id NEW_UUID
python3 paper_platform/agent_client.py merges PAPER_UUID
python3 paper_platform/agent_client.py review PAPER_UUID PROPOSAL_UUID
python3 paper_platform/agent_client.py review-change PAPER_UUID PROPOSAL_UUID decision.json --request-id NEW_UUID
```

`fork.json` contains `name`, `from_branch`, `base_commit`, `expected_head` (the
source branch head) and `note`. `proposal.json` contains `source_branch`,
`target_branch`, `source_head`, `target_head` and `note`. A `decision.json` envelope
contains `action`, `expected_review`, `note` and `payload`; actions are `resolve`,
`comment`, `refresh` and `cancel`. For example, a resolve payload contains
`conflict_id`, `choice` (`target`, `source`, or `custom`), `reason`, and `value`
for custom text. Copy current IDs from the API responses and generate a separate
UUID for each operation. Agents cannot submit the human-only `complete` action.

To edit manuscript text through the same publication path as the website:

```bash
python3 paper_platform/agent_client.py edit PAPER_UUID edit.json --request-id NEW_UUID
```

The envelope contains `branch`, `expected_head`, `document`, `description` and
`note`; optionally supply `new_branch` to create a new branch from that base.
`document` has `format: "latex"` (or `"markdown"`), `title` and `body`. Maximum sizes are 240
characters for the title, 100,000 characters/2,000 newlines for body text and 1,000
characters for the commit comment. A no-op save is rejected. The preview endpoint
`POST /api/papers/PAPER_UUID/edit/preview/` accepts `branch`, `expected_head` and
`document`, returning PDF bytes without publishing a revision. Optionally send
`"include_source_map": true` to receive JSON with `pdf_base64`, `pdf_sha256` and
`source_map: [{"line": 7, "page": 2}, ...]`. Lines refer to the submitted body,
starting at 1; PDF pages start at 1. An unavailable map is an empty array.

Use `PAPER_API_URL` or `--url` for the service address. The client accepts HTTP
only for loopback; use HTTPS for remote access. Its token is read from the
environment and is never printed. Export writes refuse to overwrite a file:

```bash
python3 paper_platform/agent_client.py export PAPER_UUID paper-backup.json
```

The authenticated `/api/schema/` endpoint and [openapi.json](openapi.json) describe
the implemented API. Regenerate the static file with `bash paper_platform/dev.sh schema`.
Human session writes require the CSRF token from `/api/session/` in the
`X-CSRFToken` header. Bearer-authenticated agent writes use the same content and
permission checks. Activity responses contain at most 100 commits; follow
`next`, and retain the last received sequence when reconnecting.

Upload an experiment with `POST /api/papers/PAPER_UUID/experiments/`. The JSON
envelope contains `branch`, `expected_head`, `note`, `experiment`, and `uploads`.
Use a UUID in the `Idempotency-Key` header for safe retries. Each upload has `sha256` and
`content_base64`; the experiment's `evidence` links subsections/charts to these
file hashes and reproduction recipes. The OpenAPI schemas describe every field.
Existing retained files can be reused without uploading their bytes again.
This endpoint enforces the same branch and actor permissions as other writes;
ordinary users and agents use working branches. Authenticated artifact URLs accept
`name` and `download=1`; scripts and inputs always download as attachments.

## Storage and recovery

Default runtime layout:

```text
.runtime/preview/
  accounts.sqlite3                 accounts, preferences, discussions, grants, indexes
  demo-access.json                 local fixture credentials only
  common/papers/<paper UUID>/
    artifacts/<SHA-256>            immutable manuscript, figure, script/input bytes
    commits/<sequence>-<hash>.json complete state, author, note, parents, Git ID
  private/<paper UUID>.lock        publication lock
  private/<paper UUID>.git/        rebuildable bare Git objects
  private/ssh_keys/<key UUID>/     durable service SSH key pair; never published
```

SHA-256 is a content fingerprint used to detect changed bytes. Each accepted
content record contains the full paper/experiment state and its parents.
Discussion events and their backup queue are saved in one database transaction.
Content publication writes and syncs a
complete temporary file, atomically links it under a new immutable name, and
syncs the directory before acknowledging it. A per-paper filesystem lock
serializes writers; expected-head comparison prevents lost changes. Git commits
contain `workspace.json` and their parent Git commits. These commits are confined
to the runtime, not the scientific source repository.

Experiment snapshots and Git `workspace.json` retain file hashes, names and
reproduction metadata. File bytes live in the common artifact directory and are
included in portable export and the upstream papertrail/archive branch. Existing
content-branch trees remain unchanged, preserving their original commit IDs.

Edited revisions also include `manuscript.md` in their Git tree. The canonical
common snapshots retain source text, its fingerprint, renderer identifier and
generated PDF reference together in `manuscript`; a private Git repository can be
rebuilt entirely from the common area. The renderer uses installed DejaVu Serif
fonts when available, otherwise standard PDF fonts. A build failure leaves the
published paper unchanged. No user/agent writable shared Git checkout is exposed.

Legacy schema-1 master records remain byte-for-byte intact. New schema-2 records
add branch creation/advance events and a `parents` array, while retaining `parent`
as the first parent for compatibility. Branch heads are reconstructed from ordered
immutable events; no shared mutable Git references are required. Managed review
records retain proposal inputs and decisions alongside draft state; their
discussion is stored independently in the database.
The database's paper-list metadata follows `master`.

Only the service should have write access to this runtime. Agent API credentials
provide no raw writable mount. The service never replaces an accepted record;
it rejects conflicting bytes under an existing name. Files are owner-readable
and not writable after publication. This is application-enforced append-only
storage, not protection against a privileged OS administrator. Hashes detect
corruption; they are not author signatures. Backups remain necessary.

The `Paper` database table and content Git objects are disposable indexes. Paper
memberships are deliberately separate security state and survive index rebuilds.
PaperUpstream is durable private database state: repository registration, removal,
imported-branch ownership boundaries, SSH key association, pending pushes and last synchronization results.
It must be backed up with the account database; it is not a disposable index.
RepositorySSHKey stores public key metadata and connection-test results. Its private
files under `private/ssh_keys/` are also durable and cannot be rebuilt from a paper.
DiscussionLog and DiscussionEvent are durable database state. They retain authors,
recipients, exact commit anchors and reply/resolution/deletion history. Exports
include a separate `discussions` object, and configured upstreams receive the
validated `papertrail/discussions` backup. Restore refuses conflicting histories;
an older backup cannot silently replace newer local comments. Back up the database
alongside the common archive and private SSH keys.
If an index is lost, with the server stopped:

```bash
cd paper_platform
.venv/bin/python manage.py rebuild_index
```

For recovery from an administrator-trusted backup, first validate it:

```bash
.venv/bin/python manage.py restore_paper /path/to/paper-backup.json --dry-run
.venv/bin/python manage.py restore_paper /path/to/paper-backup.json --owner alice
```

The owner must be an existing active human account in the destination. Restore
validates all branches, parent connections, artifact fingerprints, and reconstructed Git commit IDs in
staging before publishing. Repeating an identical restore is harmless; different
content under an existing paper ID is rejected. This is offline backup recovery,
not a mechanism for trusting authorship in arbitrary external submissions.
Imported names remain archival metadata, not newly authenticated local authors.
No scripts or experiment commands execute during restore. The prototype limits backup
input to 32 MB; a long history with multiple PDFs can exceed this limit.

Back up `common` and the private account database separately, with the service
stopped for a consistent copy. Exports intentionally omit credentials, grants,
sessions and private Git indexes. Losing account security state requires explicit
administrator reprovisioning; a normal API caller cannot claim archived content.
Retain original research files and all accepted artifacts. No automatic garbage
collection or evidence deletion is implemented.

## Tests and local limitations

```bash
bash paper_platform/dev.sh check
bash paper_platform/dev.sh browser-install
bash paper_platform/dev.sh browser
bash paper_platform/dev.sh browser-evidence  # focused chart workflow checks
bash paper_platform/dev.sh browser-collapse # repeated expand/collapse size checks
bash paper_platform/dev.sh browser-comments # recipients, shared visibility and history
bash paper_platform/dev.sh browser-discussions # database comments, master access, resolved controls
bash paper_platform/dev.sh browser-preferences # saved comment/compile options and account isolation
bash paper_platform/dev.sh audit
```

Backend tests cover competing writers, stale revisions, retry deduplication,
publication and index failures, root deletion policy, authentication, token scope,
corruption, symlink rejection, PDF version anchors, export, dry-run and recovery.
Branch tests cover independent writers, preserved legacy bytes/Git IDs, reply
union, atomic evidence conflicts, root-only deletion decisions, sequential merges,
stale review invalidation, author identity and restoration of saved merge reviews.
The browser suite exercises login, PDF rendering/search, two-way agent review,
stale drafts, experiments, Pending, historical views, onboarding, token revocation,
branch creation, saved conflict decisions, stale review recomputation, reviewed
completion, restoring an old snapshot, and a 390-pixel mobile viewport. Screenshots
and a summary are in `test-results/`.
Browser tests create and remove their own synthetic temporary runtime.
Saved-preference maintenance validation: **37 frontend unit tests, 49 full browser
scenarios and 3 preference scenarios pass**. The focused checks verify reload,
editor reopening, enabling/disabling continuous preview, real compilation after
idle, separate users in the same browser, mobile layout and unchanged history.
Report: `test-results/preferences-browser-summary.json`.
Dark-mode maintenance validation: **39 frontend unit tests and 55 full Chromium
scenarios pass**, including three theme scenarios. These check actual rendered PDF
colors, unchanged experiment figures, refresh and next-login persistence, account
isolation, logout during a pending load, compiled previews and mobile preferences.
Run `bash paper_platform/dev.sh browser-theme` for the focused checks. Reports:
`test-results/theme-browser-summary.json` and `dark-*.png`; live assets verified.

Branch-ownership 0.9.0 validation: **118 backend tests, 37 frontend unit tests and 52 Chromium
scenarios**, plus TypeScript/Vite build and live preview verification. Ownership
checks cover all content routes and merge destinations; concurrency tests preserve
comments, manuscript, charts and tables in the exact Git snapshot. Browser checks
cover creator controls, personal forks and saves while comments arrive. Run the
three focused ownership scenarios with `bash paper_platform/dev.sh browser-ownership`.

Account-preference 0.10.0 validation: **126 backend tests, 39 frontend unit tests
and 61 full Chromium scenarios pass**, including six focused preference scenarios.
These verify legacy import with database precedence, separate comment panels,
fresh-browser restoration, account isolation, continuous preview, failed-save
recovery, stale responses after logout and unchanged workspace history. Build,
migration consistency and live preview checks also pass. Run the focused checks
with `bash paper_platform/dev.sh browser-preferences`; the full suite includes them.

Page-control maintenance validation: **seven focused preference browser scenarios
and the production build pass**. Additional coverage checks page/menu changes in
both directions, independent comment settings, mobile controls, failed page saves,
and editor/menu continuous compilation with actual idle previews. Read-only live
checks confirm all controls reflect database values without changing paper history.

Previous version 0.8.0 validation: **109 backend tests, 34 frontend unit tests, 49 full Chromium
scenarios and 4 focused comment scenarios pass** (2026-11-23), including existing
editor/branch/diff regressions. Comment checks cover username/agent attribution,
recipient validation, shared visibility, stale and revoked recipients, mobile
draft recovery, and exact historical paper/chart/table/comment state. Git snapshot,
branch restore, rebuild and export/restore consistency are verified together.
Reports include `comments-browser-summary.json` and `live-comments-check.json`;
comment screenshots are `comments-desktop.png` and `comments-mobile.png`.
The unchanged launcher previously passed its 8 tests on the same date.
New coverage checks tab creation/edit/order, multi-tab experiment links, scripts,
comments on all tabs, exact historical paper/discussion state, restored branches,
stale drafts, merge conflicts, permissions and unchanged legacy archives.
Chart coverage checks complete saves, shared files, replacement/removal, historical
restoration, stale/invalid writes, permissions, atomic merge conflicts, export and
byte-identical reproduction of the synthetic PDFs. Desktop/mobile screenshots are
in `test-results/experiment-charts-desktop.png`, `experiment-charts-mobile.png`
and `experiment-chart-editor-mobile.png`. Table/paired-chart screenshots are in
`tables-compact-desktop.png`, `tables-expanded-desktop.png`,
`tables-compact-mobile.png` and `table-editor-mobile.png`. Coverage includes CSV
quoting/empty cells/precision, generated versus manually modified data, table
edits/downloads/history, view-only expansion and mobile editing. Results are recorded in
`test-results/browser-summary.json` and `../SUMMARY.txt`.
TypeScript/Vite builds successfully; it reports the 769 kB PDF-containing application
chunk as larger than its default warning limit. Run the focused text-loading unit
tests with `bash paper_platform/dev.sh unit`; `test` and `check` also include them.
The added checks cover PDF preview/publication identity, required commit comments,
atomic new-branch editing, source/Git recovery, stale draft recovery, root-only
master writes through every endpoint, destination-owned merges, cancelled drafts and the
editor at desktop and mobile widths.
LaTeX checks also cover failed commits after successful previews on existing/new
branches, root and agent calls, real three-page source maps, preserved blank lines,
bounded/corrupt maps, cursor navigation, continuous compilation, manual page retention,
shorter PDF page clamping, and failed builds keeping the last good temporary PDF.
Automatic text loading tests cover wrapped titles, retained multi-page text, unmatched
metadata, empty/oversized PDFs and opening/cancelling without creating a change.

This release supports a **single service host** and a small history. Reads scan
and verify retained snapshots and artifacts; full snapshots are intentionally
simple, not optimized for large histories. The filesystem must support working
locks, atomic hard links and directory synchronization. Multi-host/network-volume
deployment needs its own crash and locking validation. SQLite is for this preview;
PostgreSQL configuration exists but was not exercised here.

A production installer is available in0.27.0; see [DEPLOYMENT.md](DEPLOYMENT.md).
It requires a separate supported Linux server, PostgreSQL, a DNS name and HTTPS.
`PAPER_PRODUCTION=1` (or `true`) enables strict configuration checks and secure
cookies. Private root bootstrap/recovery, Caddy/systemd units and versioned release
upgrades are included. The existing login-node preview is not converted or exposed.
Actual DNS, certificates, firewall and systemd sandbox policy must pass checks on
the destination; schedule and retain off-host backups according to your needs.

## Next stages

1. Personal inbox for comments requesting a response (R14); page/region discussion
   anchors and reference/claim links.
2. Outbound cluster connector: allowed dataset references and bounded job
   manifests, Slurm submission/status, selected result publication and provenance.
   Training data measured in terabytes stays on the cluster, alongside workers.
   The website receives approved small result artifacts and metadata.
3. Managed isolated Dev execution and compute resource limits. Private chat now
   connects an owner-run terminal agent; it does not provision isolated machines.
4. Private production deployment and operational recovery validation.

In **History**, select a commit and click **Check out this commit** to open the
paper, experiments and tabs stored at that revision. This is a historical website
view: branch heads and server Git working files are unchanged. **Branch from this
revision** creates an editable branch; **Return to current** loads the branch's
latest state. Discussion visibility continues to follow its database commit anchors.

The website does not run uploaded scripts or provide a general execution endpoint.
Private chat can ask the connected terminal agent to work on its own machine.
Neither an API token nor clicking a chart alone runs a scientific job. The approved
real manuscript, common-folder destination, reviewers and compute allocations
remain decisions for the next applicable stage.

Run `bash paper_platform/dev.sh browser-conflicts` for the sequential conflict,
resume, preview/commit, stale refresh, retry, global discovery, authenticated
review links, account isolation and mobile/dark-mode scenarios.
`PAPER_FRONTEND_ROOT` may point the test server at an isolated build directory.
Run `bash paper_platform/dev.sh browser-accounts` for token expiry/revocation,
root user creation, new-user agent ownership and selected-commit checkout checks.


### Personal Pending and paper Chat rooms (0.24)

Account & agents → Account identifies the username and Root administrator or
Standard user role. Only root and root-owned agents explicitly granted Collaborators
may add collaborators. Other users continue managing their own agents.

Select a paper, then **Pending** for requests across all its branches: unresolved
comments addressed to you, your owned agents or **General**, ready drafts you can approve,
merge reviews you proposed or whose destination you own, paper-scoped agent action
approvals, and personal reminders. **To: General** comments appear for every
participant in that paper, including the author. Use **Action type → General
comments** (or its count button) to show only shared requests. **Tagged conversations**
shows explicit requests addressed to you or your agents; badges distinguish the two.
Root sees the selected participant's tags when inspecting another user's list.
**All comments**
includes both shared and personally addressed discussions. An inherited conversation
is listed once; resolution removes
it until reopened. Links open its retained paper revision, experiment/tab, room or
review. Merely viewing or replying does not resolve it. Root can select another
paper participant; this permits inspection, not editing their reminders or approving
on their behalf. Existing cross-paper tools and saved draft lists remain available.

Use **Add reminder** for a private title and notes. Status is Open, In progress or
Done; completed reminders can be shown again. This is a manual note, never a job
runner. Legacy tasks remain in saved commits and history exports. The History page
no longer displays a separate task list. Existing task-comment requests can still
be opened from Pending.

**Chat** contains rooms for the selected paper. Every paper collaborator can see
room names/descriptions, create a room, or request access. **New room** requires a
name and description and optionally lets you select existing paper collaborators;
the creator joins automatically. Open **Members → Edit room details** to update
the description. A member may add another paper collaborator or approve/decline an
access request; only its requester can cancel it. Requests are visible to every
paper collaborator in **Pending → Room access requests** until resolved.

Only explicit members may read messages, member lists and attachments, including
root. An authorized agent uses its owner's membership and existing Comments grant;
joining a room never grants paper editing or publication rights. Removing paper
access removes room memberships and cancels that user's pending access requests.
Re-adding paper access requires fresh room invitations. New paper collaborators do
not automatically join existing rooms.

Each room has one chronological stream. **Reply** quotes the original message and
appends your reply at the bottom; click its quote to jump back and highlight the
original. Type **@** to choose a member or their agent. User handles use usernames;
agent handles include the owner, agent name and a short unique ID. Multiple tags
are supported. Each tag is an independent request in the recipient's/agent owner's
Pending list. Sender or addressed owner can **Mark addressed** or **Reopen** each
request. Untagged room messages do not enter Pending. Mentioning an agent queues
automatic work only when its owner enabled room replies (see0.25.0 below).
General paper/experiment comments retain their existing shared policy.

Room badges show unread messages and unresolved mentions. **Mentions for me** finds
requests throughout the full history, including beyond the latest50 messages.
Pending links open and highlight the exact message. **Load earlier messages** and
**Jump to latest** navigate history. Updates poll every five seconds while visible;
reading older messages does not force the stream to the bottom. Sending also retains
your reading position and any loaded history; when already at the bottom, the view
follows new messages after rendering. Agent chat uses the same rule (0.25.1).
Human read markers
are private per account and never resolve requests. **Hide resolved requests** and
its Account Preferences control share a database setting across logins. Messages
with all their tags resolved are hidden by that filter; untagged messages remain.

**Attach** accepts PDF, PNG/JPEG, UTF-8 LaTeX/text/Markdown and CSV files up to10 MiB
each, at most5 per message. Images are limited to16 million pixels. Unsent uploads
are visible only to their uploader; saved messages expose them only to current room
members through authenticated downloads. The website does not execute attachments.
Unsent files can be reused or removed through **Unsent uploads**; at most50 are kept
per sender/room. Attachments and message records live in the database, not Git or
public paper artifacts. Private **Agent chat** remains a separate interface.

Migrations0022/0023 add room members, normalized messages, individual mentions,
attachments and access requests. Old conversations/authors/timestamps/resolution
states remain intact and are imported into the stream. Older replies quote their
conversation's opening message, because historical data did not identify individual
reply targets. Existing rooms retain access for their current paper collaborators
and get an editable starter description based on their room title. Old links map
to imported messages; legacy thread reads remain membership-protected, writes return
410. Old per-conversation expansion choices are retained in the database, but the
new interface has no separate conversation threads to collapse.

Back up the **whole database** alongside paper/common artifacts. Git and paper
comment exports do not include Chat records or files. All room writes retain
attribution and stable idempotency UUIDs; requests/mention decisions require exact
revisions. Retries never duplicate messages/uploads. API reads use private/no-store.
Database downgrade is refused while Chat data exists; restore a verified backup
instead of discarding new room history. Root Pending filtering never bypasses room
membership. No content commit or branch merge is needed for Chat.

Authenticated MCP tools `papertrail_pending`, `papertrail_rooms`,
`papertrail_room_write` and `papertrail_reminder` use the same API permissions and
paper access. Room writes use Comments; reminders have their own per-agent grant.
Root agents need Users permission to inspect another participant's Pending list.
Existing attenuated review-task credentials cannot write rooms or reminders.
Use `papertrail_help(topic="general")` for the complete Chat workflow and
`papertrail_request` for membership, access decisions, files and mention resolution.
`papertrail_rooms` lists directory metadata or messages; `papertrail_room_write`
creates a room or appends a message with optional `reply_to`. See openapi.json for
routes, required revisions, recipients and pagination. The source connector is0.24.0;
older copied standalone connectors must use the new generic routes or be rebuilt.
Run `bash paper_platform/dev.sh browser-rooms` for isolated Chat browser validation.

The website and `papertrail_pending` accept `kind=general_comment` and
`kind=tagged_comment`. Returned comment items carry `general: true` for a General
recipient and `tagged`, `tagged_user`, `tagged_agents`, `tagged_comment_ids` for
explicit requests. `comment_id` identifies the addressed comment to open.
`counts.general_comment` and `counts.tagged_comment` are overlapping subsets of
`counts.comment`; `pending_count` counts each conversation only once. Filtering
precedes pagination. Existing unresolved General
comments are included automatically without rewriting events or content commits.
Paper membership and agent Comments permission still limit access.


### Comments on passages and page areas (0.21)

On the Paper page, select text in the PDF and choose **Add comment on selected
text** beside the highlight. **Comment on area** lets you drag a rectangle around
a figure, table or equation. The area can also be moved with arrow keys and resized
with Shift + arrows. Choose the recipient and post; the thread opens beside the
paper and its numbered marker opens the conversation. General paper comments remain
available. The saved Show comments / Show resolved comments preferences also control
markers, and resolved conversations remain collapsible.

Markers and discussion cards share the same numbers across pages. Clicking a paper
marker scrolls to its highlighted discussion. Each discussion has one compact
control combining the comment number, **Page N**, and **Show on paper**; clicking
any part opens the matching page and highlights the passage or area (frontend0.25.3).
The number matches the comment marker, not the page number. Relocated passages show
**Moved**, with the location explanation in its tooltip. Location-repair controls
share the same row and wrap on narrow screens.
Posting keeps the new discussion selected even when the saved comments preference
is off. Manuscript controls wrap beside the discussion; historical views offer
**Edit current paper**, which opens the latest content on that branch.

The discussion lists anchored comments for the current PDF page. **General
comments** and **Location needs review** remain accessible in separate groups,
collapsed by default. Changing pages hides the other pages' discussions without
deleting or resolving anything; numbers remain consistent across the paper.
With **Show comments** off, scroll through consecutive pages using the mouse wheel,
trackpad or scrollbar. Enabling comments keeps the page you reached and switches
to its annotation view. Page arrows and text search also work in reading mode.

The editor's **Cancel** returns to Paper, including while the source is loading.
Unsaved edits open a centered confirmation: **Keep editing** retains the draft and
**Discard draft** closes it. Cancellation remains disabled during commit submission.

Locations retain their original commit, PDF fingerprint, page, selected quote,
surrounding context and rectangles normalized to page dimensions. All members with
Comments permission can annotate any accessible branch, including master and older
revisions. Original locations are immutable. **Reattach** records a new location
against the current viewed revision using an exact discussion version; it never
resolves the conversation or advances a content branch. Earlier attachments remain
in the discussion event history and existing discussion exports/backups. No database
schema migration is needed for these optional event fields.

For a changed PDF, the website searches for one unambiguous match of the normalized
quote and surrounding context. Such relocation is a display aid, not a stored
reattachment or evidence that a comment was addressed. Changed, repeated or missing
passages show **Location needs review**. Area comments require reattachment after
the PDF changes. **View original passage/area** opens the retained PDF and page.
**View original** and **Reattach** appear only while the location needs review;
exact or uniquely relocated comments just offer navigation to the current location.
Attachments made on sibling branches are excluded from the current revision's
location selection. Matching tolerates whitespace and Unicode ligature differences;
it does not guess semantic equivalents. Selections are limited to one page, 100
rectangles and 10,000 text characters; image-only pages support area comments.

MCP's `papertrail_annotate` uses the same authenticated discussion endpoint. Read the
selected commit and PDF artifact first, then pass `anchor` with kind `text` or
`area`, a one-based page and normalized `{x,y,width,height}` rectangles measured
from the page's top-left corner at its intrinsic rotation. Text anchors also carry
`quote` and optionally `prefix`/`suffix`. The server supplies commit and PDF identity,
validates structure/bounds and retains the authenticated author. It does not extract
PDF text or discover page positions on the agent's behalf. Reattachment additionally
requires `thread_id` and the current `expected_version`. Generic API callers use
`command.type=reanchor`, `id`, `anchor` and `expected_version`. Keep the same request
UUID for retries. Auto-relocated website positions are not authoritative persisted
locations; inspect the retained PDF or explicitly reattach when acting through MCP.

For the local preview, `manage.py seed_annotation_demo` adds **Paper comments —
three-page demo** to the paper selector, with four sample comments across pages
1, 2, 2 and 3. It requires the existing synthetic demo accounts, is disabled in
production, and does not modify those accounts or their existing papers. Repeating
the command preserves edits, comments, resolutions and removed example memberships.
Choose the example on `master` and enable **Show comments** to try both directions.

### Room presence and automatic agent replies (0.25.0)

Chat uses usernames (`alice`) and agent names with their owner's username
(`sqr_chat (alice)`). Members shows people and explicitly added agents separately.
An agent needs both its own room membership and its owner's current paper/room access.
Existing authorized agents retain their room access during migration; newly created
agents must be added through Members → Add an agent.

People show Online, Away or Offline. Human browser contact expires after 65 seconds;
three minutes without activity shows Away. Workers show Listening, Working, Paused,
Auto replies off or Needs attention. Ordinary MCP requests show recent/last activity;
connecting once does not claim the agent is continuously listening. Presence details
are available only to room members and never expose private worker paths or machines.

The room creator and root, when a member, may remove participants. Everyone can leave,
and owners can remove their own agents. The last human member cannot leave; a departing
creator passes management to the longest-standing remaining member. Removing a human
also removes their room agents and cancels automatic requests. Messages/files remain
in history, while future reads and writes require renewed membership.

In **Chat → Members**, use the single **Remove member** button (frontend0.25.2).
Search and select a person or agent; nobody is selected by default. **Continue** opens
a confirmation naming that member and room, explaining the loss of room access and
cancellation of automatic work. **Confirm removal** performs the change; selecting
yourself instead offers **Confirm leave room**. **Back**, **Cancel** and Escape let you
leave without removing anyone. Only permitted targets are selectable, and the last
person is protected. This flow applies to Chat rooms; paper and account management
keep their separate controls.

Under Account & agents, each active agent has two saved **Automatic replies** settings:
room requests and paper/experiment comments. Both start off. Once enabled, room members
can request work by mentioning the agent or replying directly to its message; paper
comments must address that exact agent. Ordinary chatter, general comments, tags for
the owner, and agent-authored messages do not launch automatic work. Enabling a setting
queues retained unhandled requests recorded since this feature was installed. Disabled
settings do not prevent explicit manual tool use within the agent's existing grants.
Disabling a setting stops its automatic execution. Publication still follows saved
agent permissions and review-first rules; root/branch ownership restrictions apply.

A continuous `agent_worker.py` service polls the same queue used by the authenticated
`papertrail_inbox` MCP tool. Worker and MCP claims compete atomically; the first wins.
The worker creates a fresh native session for each addressed request, supplying current
room/thread context rather than reusing private Agent chat history. Native permission
requests/questions remain private to the owner through **Open execution**.

Ordinary MCP agents should check `papertrail_inbox` when starting, about every60
seconds during active work, between tasks, before publication and before finishing. `papertrail_help(topic="inbox")` provides the full workflow:

1. `action="list"` reads only that exact agent's eligible requests.
2. `action="claim"` with a stable `request_id` reserves one request. Retain its `id`
   and `claim`; read the returned paper/branch/source context before acting.
3. Call `action="heartbeat"` with `id`/`claim` at least every 60 seconds during work.
   Use normal staging tools for paper/experiment changes; create an owned branch if needed.
4. Call `action="complete"` with `id`, `claim`, `body` and optional `proposal_id`.
   The server posts that answer once in the original conversation and adds its review
   link. Do not separately post another reply or mark the request addressed.
5. Use `action="fail"` if unable to finish. Expired/interrupted executions remain
   failed; the owner inspects saved work before selecting Retry. No silent replay.

MCP discovery instructions cannot schedule a stopped or idle model. Unattended replies
require the running worker or a scheduler supplied by the agent application. Restart
local workers to load the updated prompt/tool instructions; the website never starts
model processes itself. Previously copied portable clients must be refreshed to expose
the dedicated inbox tool, or may call the documented `/api/agent-inbox/` route directly.

There is no separate website Inbox page. Queued/Working/Replied/Failed status appears
beside the original request, with draft links and owner-only execution/Stop/Retry
controls. Pending continues to show unresolved mentions/comments. A successful answer
does not resolve the human's request. Status, queue records, room membership and reply
preferences are stored in the database and do not advance content branch heads.

Migration `0024_agent_inbox_presence` adds these records and preferences. Back up the
whole database before upgrade; retained paper files and authored messages are unchanged.
Restore the whole pre-upgrade database for rollback rather than dropping queue tables
containing request/execution history. Tests use synthetic agents and never call a model.

## Portable dedicated client (0.29)

Use root `client_agent.sh` or a complete platform-specific client archive. It
packages Python/MCP dependencies and provider downloads, keeps startup chat/session
identity across restarts, and supports explicit `--new-session`/`--session-id`.
See [client README](agent_client_README.md) and [release maintenance](../README.md#maintaining-compatible-releases).
