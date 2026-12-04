# Papertrail

Collaborative papers, experiments, reviews and authenticated agents.

After cloning on a supported Linux machine:

```bash
./install.sh
./run.sh
```

Installation offers **local/SSH** or **public HTTPS**, installs dependencies,
builds the website and prepares the database and LaTeX compiler. Choose the
website `root` password at the hidden prompt. No default login or demonstration
data is created. Existing installations keep their accounts and papers.

Startup offers optional Resend configuration when email is not configured.
Press Enter to skip and continue. Users configure their receiving addresses and
notification preferences in the website separately.

```bash
./run.sh --configure-email  # Set sender, website URL and a hidden Resend API key
./run.sh --skip-email       # Start without the optional prompt
./run.sh --status
./run.sh --restart
./run.sh --stop
```

Local mode prints the URL and exact SSH tunnel command. Public HTTPS requires
Ubuntu 24.04 or Debian 12/13, administrator access, a DNS name pointing at the
server and available ports 80/443. On other Linux x86_64 systems, local mode
requires the system prerequisites listed in help to be available. Neither script
changes DNS/firewalls or disables the LaTeX sandbox.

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
