# Papertrail dedicated agent client

This client connects your own Codex or Claude Code login to Papertrail. It polls
private website chats and enabled room/comment requests, runs one request at a
time in your working directory, and sends answers, questions, approval requests
and draft links back to the website. It is separate from the website installer
and from the MCP-only connector. MCP means Model Context Protocol, the tool
interface used by the local agent.

## Start

Use the archive matching your OS and CPU. Verify its `.sha256` file before
extracting (`sha256sum -c FILE.sha256` on Linux; `shasum -a 256 -c FILE.sha256`
on macOS), then copy the **entire extracted directory** to the destination.
Keep tokens, research files and workspaces outside that directory.

```bash
./client_agent.sh --help
./client_agent.sh --agent codex --login  # Or: --agent claude --login
PAPER_API_URL=https://papers.example.org \
PAPER_API_TOKEN="$TOKEN" \
./client_agent.sh --agent codex --cwd /path/to/research --paper-id PAPER_UUID
```

Use an agent token created by your human account under **Account & agents**.
`PAPER_WORKER_TOKEN` takes precedence over `PAPER_API_TOKEN`; `--token-file`
overrides both. A private token file avoids shell history containing a literal
secret. The Papertrail token is separate from your provider login. Your own
provider account/subscription and network access are still needed.

For an SSH tunnel, use `PAPER_API_URL=http://127.0.0.1:8766`. Remote HTTP is
refused; use HTTPS. No inbound port is needed on the client machine. Run with
`--check` to check login and dependencies, plus website compatibility if a token
is supplied. This never creates a chat or runs a model turn. `--install-only`
prepares dependencies without logging in or connecting to the website.

The archive includes private Python 3.13.18, locked offline Python wheels and,
by default, both verified provider downloads: Codex 0.174.0 and Claude 2.1.122.
No system Python, Node, sudo or Papertrail website installation is required.
Python and provider licenses remain in their distributions; Python dependency
licenses are retained in wheel metadata. Provider use is subject to its terms.

OS prerequisites: Bash, tar, a SHA-256 utility and trusted CA certificates;
curl is needed only for missing public downloads. Linux requires glibc 2.34+
(for example Ubuntu 22.04+, Debian 12+, RHEL 9+); Alpine/musl is not supported.
macOS requires 13+ on Apple Silicon. Intel macOS is not packaged because the
locked cryptography dependency no longer publishes Intel wheels. Use Git
and any research tools your tasks require. This client does not package your
training data, LaTeX toolchain, GPU libraries, Slurm or scientific environment.
Source-checkout `./client_agent.sh` uses the same launcher but downloads locked
Python/MCP dependencies on first use. Download failures can be retried.

## Keep the same conversation

Restart the **same command, profile and working directory**. The selected website
chat and native conversation ID are saved outside the extracted directory.
Leaving out `--paper-id` on a later start reopens the last selected startup chat.
A fresh profile without `--paper-id` waits for chats created on the website.

```bash
# Explicitly start another conversation; old history is retained.
./client_agent.sh --agent codex --token-file /private/token \
  --cwd /path/to/research --paper-id PAPER_UUID --new-session

# Attach an existing local native conversation.
./client_agent.sh --agent codex --token-file /private/token \
  --cwd /path/to/research --paper-id PAPER_UUID --session-id NATIVE_SESSION_ID

# Select a particular website chat already owned by this service.
./client_agent.sh --agent codex --token-file /private/token \
  --cwd /path/to/research --paper-id PAPER_UUID --chat-id CHAT_UUID
```

These three selection flags are mutually exclusive. Changing `--branch` or
`--title` on restart does not retarget an existing chat; use `--new-session` to
start a chat with those values. An explicit `--new-session` makes a new chat on
each successful invocation. If its creation response was lost, the next start
first confirms that same request, even without the flag. A failed read/resume
never silently starts another conversation. Archived/paused chats stay paused.

The website **New chat** button intentionally creates an independent native
conversation. Each website chat retains its own native ID; automatic inbox
work remains isolated. IDs are printed when selected/initialized and shown in
the website. To open a native conversation later, stop the worker first, then
use `codex resume NATIVE_SESSION_ID` or `claude --resume NATIVE_SESSION_ID` in
the same working directory. Do not run two processes against one native session.

State defaults to
`~/.local/state/papertrail/clients/<website-and-agent>/<provider>/<profile>`.
`--profile NAME` selects an independent service; `--state-dir DIR` explicitly
selects an existing journal. Token rotation for the same agent retains state.
Different agents, website origins, providers and working directories cannot
silently reuse an already-bound journal. Use a separate profile for another
working directory. If you change the website origin/tunnel port, explicitly
migrate after verifying it is the same website; do not delete a binding merely
to bypass the check.

When upgrading an old `agent_worker.py` service, pass its existing
`--state-dir` (the old default was `~/.local/state/papertrail/codex` or `claude`).
If several old chats match, choose `--chat-id`. Chats absent from a list can be
selected by exact ID. Keep the state directory **and the provider's own native
session storage**; the journal does not copy native conversation history.

Ctrl-C/SIGTERM stops gracefully. Closing the terminal can stop the service;
use your normal terminal multiplexer/service manager for unattended operation.
The worker preserves uncertain delivery results and never automatically reruns
an uncertain model turn. Review interrupted work in the website before retrying.
Two workers cannot share a state directory at once.

## Dependencies, permissions and updates

Private runtime cache: `~/.cache/papertrail-client` (or `XDG_CACHE_HOME`, with
`PAPER_CLIENT_CACHE` taking precedence). Removing the cache reinstalls runtime
dependencies; it does not remove journal state or native history. First use
verifies archive files, installs wheels offline and installs the chosen provider
privately when a matching tested executable is not on PATH. Your global provider
installation remains unchanged. `--executable` requires the tested version;
`--no-install` blocks missing-provider downloads, not Python/MCP setup.

The worker respects the agent's current grants and review-before-commit rules.
Account credentials stay in the worker; model jobs receive short-lived scoped
credentials. Approval questions are forwarded to the website. One native
session is never shared across unrelated chats or inbox requests. Nothing here
permits an agent to bypass human-required approval.

This release supports Papertrail **0.28.x** and servers advertising **worker
protocol 1**. Unknown older servers or incompatible protocols fail before
registration/claiming work. Existing 0.28 clients remain valid against 0.29.
Upgrade by stopping the worker, extracting the new verified archive alongside
the old one, and starting with the same profile/state/cwd. Never overwrite an
archive version, delete journals or downgrade native session formats to force
compatibility. Keep old archives available until validation succeeds.

Building from source (maintainer Python with pip required):

```bash
cd paper_platform
python build_agent_client.py --platform linux-x86_64 \
  --output .runtime/client-releases/papertrail-client-0.29.0-linux-x86_64.tar.gz
```

Other targets: `linux-aarch64`, `darwin-aarch64`. `--providers`
can choose `both` (default), `codex`, `claude` or `none`; omitted providers need
a first-use download. `--wheelhouse` accepts target-specific offline wheels.
Use `--help` for all builder flags. Source and archive checksums are integrity
checks; obtain the archive and checksum through a trusted release channel.

Provider references: [Codex CLI](https://learn.chatgpt.com/docs/codex/cli),
[Codex app server](https://learn.chatgpt.com/docs/app-server),
[Claude setup](https://code.claude.com/docs/en/setup),
[Claude headless sessions](https://code.claude.com/docs/en/headless).
