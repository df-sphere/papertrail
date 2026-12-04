# Papertrail MCP client

Copy this entire directory to the machine running your terminal agent. It contains
the connector and all of its Python dependency wheels. A wheel is a prebuilt Python
package. This directory does not contain your paper repository, accounts or tokens.

`bundle.json` records the Python version and platform the wheels support. Python
itself, including `venv` and `ensurepip`, must already be available on the destination.
Native dependencies require matching Python/platform versions; this is not a copied
virtual environment with paths tied to the original server.
On Linux, `minimum_glibc` in `bundle.json` also records the required system C library
version. Setup checks this before creating the environment.

## 1. Copy and install

For example, run on the destination machine, substituting the source host/path:

```bash
scp -r USER@SOURCE_HOST:/absolute/path/papertrail_mcp_client ./
cd papertrail_mcp_client
python3 setup.py
```

Use the Python major/minor version recorded in `bundle.json`, for example
`python3.13 setup.py` when it says `3.13`. Installation uses only the included
`wheels/` directory, verifies SHA-256 checksums, and creates a new `.venv` here.
It never downloads packages from the internet. `python3 setup.py --verify-only`
checks the copied files before installing. `--venv /another/new/path` chooses an
alternative environment; use that environment's interpreter in the commands below.

Copy the distribution before installing it. If moving an already-installed copy,
use `setup.py --venv /new/path` and configure the new interpreter; a Python virtual
environment should not be moved between machines or directories.

## 2. Connect to the website

The connector sends authenticated requests to the Papertrail website/API. If the
website runs on the same machine, use `http://127.0.0.1:8766`.

If it runs on another server, start this tunnel on the machine running the agent:

```bash
ssh -N -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:8766:127.0.0.1:8766 USER@PAPERTRAIL_HOST
```

Keep that SSH process running. `127.0.0.1` now reaches the forwarded service from
this machine. If local port8766 is occupied, use a different local port and set
`PAPER_API_URL` to that port. A publicly reachable installation can use its HTTPS
origin instead. Non-local unencrypted HTTP and redirects are rejected.

## 3. Supply credentials

Create a scoped agent token under **Account & agents** in the website. Use the
account whose paper access the agent should inherit. Supply the token through
your MCP client's environment/secret settings or a private UTF-8 file outside
this copied directory. It is never included in the bundle.

Both environment variables are read directly by **mcp_server.py**:

| Setting | Purpose |
| --- | --- |
| `PAPER_API_URL` | Website/API origin; defaults to `http://127.0.0.1:8766`. |
| `PAPER_API_TOKEN` | Active scoped agent credential, required unless using `--token-file`. |

`--url` overrides `PAPER_API_URL`. `--token-file /private/path/token` overrides
`PAPER_API_TOKEN`; the file contains just the token. No separate service reads or
stores these settings for the connector. Keep token files readable only by their
owner, for example `chmod 600 /private/path/token` on Linux/macOS.

## 4. Test the connection

```bash
./run.sh --help
./run.sh --url http://127.0.0.1:8766 --token-file /private/path/token --check
```

`--check` checks the installed MCP library, authentication and accessible papers,
then exits. It performs only reads. With environment variables already supplied,
`./run.sh --check` is sufficient. It never prints the token.

The equivalent command without the shell wrapper is:

```bash
.venv/bin/python mcp_server.py --token-file /private/path/token --check
```

## 5. Configure the terminal agent's MCP client

MCP means **Model Context Protocol**. Configure a **stdio** connection: the agent's
MCP client launches the following process and communicates through its standard
input/output. Use absolute paths and adapt these fields to your client's format:

```text
command: /absolute/path/papertrail_mcp_client/.venv/bin/python
args:
  /absolute/path/papertrail_mcp_client/mcp_server.py
  --token-file
  /private/path/token
env:
  PAPER_API_URL: http://127.0.0.1:8766
```

Alternatively omit `--token-file` and its path, and supply `PAPER_API_TOKEN` in the
client's environment/secret configuration. Never include `--check` in this MCP
configuration: the client needs the process to remain running.

Then ask the agent:

> Use Papertrail MCP. Read the overview and API schema, then update the selected
> paper and experiments. Prepare a draft for my review.

The connector supplies the workflow instructions and tool descriptions itself.
Website roles, branch ownership and agent grants are enforced by the service.

## Startup behavior and troubleshooting

- `./run.sh` normally waits silently for MCP messages. It is not an interactive
  prompt, HTTP server or background chat worker. Let the agent's MCP client launch
  it; typing text into its terminal does not send a chat request.
- `http://127.0.0.1:8766` is the website/API origin, not an HTTP MCP endpoint.
- Missing token: supply `PAPER_API_TOKEN` or `--token-file`.
- HTTP401/403: check token expiration/revocation, the owner's account and paper
  access. Create a separate agent token for this connection if needed.
- Cannot connect: check the website process, SSH host and tunnel/local port.
- No accessible papers: check the token's selected papers and owner memberships.
- Missing/incompatible dependencies: run setup with the bundle's Python version.
  If pip cannot find a compatible wheel offline, request a bundle built for the
  destination Python/OS/processor. There is no automatic online fallback.
- `.venv/bin/python` is the Linux/macOS interpreter path. On Windows use
  `.venv/Scripts/python.exe` directly; `run.sh` is a Bash convenience wrapper.

Third-party package licenses and notices remain inside their original wheels and
installed package metadata. `requirements.lock.txt` records exact versions and
hashes; `bundle.json` records file checksums and the intended platform.

## Reading complete context and checking for requests

Call `papertrail_overview`, then `papertrail_help(topic="context")`.
`papertrail_help(topic="all")` returns all workflow guides;
`papertrail_api_schema(catalog=true)` lists every operation and the unfiltered
schema tool returns its full contract. Read exact branch/commit and draft revisions,
live discussions, relevant room history and attachments; do not treat summaries
or truncated context as complete.

For an ordinary terminal agent, check `papertrail_inbox` at startup, roughly every
60 seconds while actively working, between tasks, before publication and before
finishing. Follow `next_offset`. Only claim work permitted by the owner's automatic
reply preferences. MCP itself does not wake an idle agent or schedule polling.
This package is an MCP adapter, not the dedicated chat worker. The separate
`agent_worker.py` client polls both chat and addressed requests every 2 seconds
when idle (`--poll-interval` changes it), with a 5-second heartbeat while busy.
