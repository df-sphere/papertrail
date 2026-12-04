"""Dedicated services; existing web-server configuration is never overwritten."""


def application_unit():
    return '''[Unit]
Description=Papertrail application and background workers
After=network.target postgresql.service
Requires=postgresql.service

[Service]
Type=simple
User=papertrail
Group=papertrail
WorkingDirectory=/opt/papertrail/current
Environment=PAPER_CONFIG_FILE=/etc/papertrail/config.json
Environment=HOME=/var/lib/papertrail
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStartPre=/opt/papertrail/current/.venv/bin/python manage.py check --deploy --fail-level WARNING
ExecStartPre=/opt/papertrail/current/.venv/bin/python manage.py check_installation --latex
ExecStart=/opt/papertrail/current/.venv/bin/python serve.py 8765
Restart=on-failure
RestartSec=5
TimeoutStartSec=90
TimeoutStopSec=30
KillMode=mixed
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/papertrail /var/cache/papertrail
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
# User namespaces must remain available for the unprivileged LaTeX sandbox.

[Install]
WantedBy=multi-user.target
'''


def proxy_unit():
    return '''[Unit]
Description=Papertrail HTTPS proxy
After=network-online.target papertrail.service
Wants=network-online.target

[Service]
Type=notify
User=papertrail-proxy
Group=papertrail-proxy
Environment=HOME=/var/lib/papertrail-proxy
ExecStart=/usr/bin/caddy run --config /etc/papertrail/Caddyfile --adapter caddyfile
Restart=on-failure
TimeoutStopSec=5
LimitNOFILE=1048576
UMask=0077
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/papertrail-proxy

[Install]
WantedBy=multi-user.target
'''


def caddyfile(domain):
    # Domain validation happens before interpolation. Do not serve application
    # directories: all PDFs/attachments continue through authenticated endpoints.
    return f'''{{
    admin off
}}
{domain} {{
    request_body {{
        max_size 20MB
    }}
    reverse_proxy 127.0.0.1:8765 {{
        header_up Host {domain}
        header_up X-Forwarded-Proto {{scheme}}
        header_up X-Forwarded-For {{remote_host}}
    }}
    header Strict-Transport-Security "max-age=3600"
    header X-Content-Type-Options "nosniff"
    header X-Frame-Options "DENY"
}}
'''
