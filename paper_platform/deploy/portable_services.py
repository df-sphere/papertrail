"""Minimal systemd registration for an unprivileged, user-owned installation."""
import json
import pwd


def quoted(value):
    # systemd specifiers expand even inside quotes; never allow a path to inject one.
    return json.dumps(str(value).replace('%','%%'),ensure_ascii=False)


def scalar_path(value):
    # These systemd settings consume the complete value, not a quoted word list.
    return str(value).replace('%','%%')


def unit(layout, settings, component):
    owner=pwd.getpwuid(layout.check()['uid']).pw_name
    role='database' if component=='database' else component
    writable=[layout.root/'logs'/role,layout.temp/role]
    hidden=[layout.control,layout.backups]
    requirements=''
    extra=''
    if component=='application':
        writable += [layout.runtime, settings['latex']+'/compile.lock']
        hidden += [layout.database,layout.root/'proxy']
        requirements=f'Requires={layout.name}-database.service\nAfter={layout.name}-database.service\n'
    elif component=='database':
        writable += [layout.database]
        extra=f'RuntimeDirectory={layout.name}\nRuntimeDirectoryMode=0700\n'
        hidden += [layout.runtime,layout.config/'app.json',layout.root/'proxy']
    elif component=='proxy':
        writable += [layout.root/'proxy']
        hidden += [layout.database,layout.runtime,layout.config/'app.json']
        requirements=f'After={layout.name}-application.service\n'
        extra='AmbientCapabilities=CAP_NET_BIND_SERVICE\nCapabilityBoundingSet=CAP_NET_BIND_SERVICE\n'
    else:raise ValueError('Unknown service component')
    # systemd resolves its initial executable before switching UID. Use an OS
    # trampoline, then open private NFS Python/code only as the service account.
    args=['/usr/bin/env','--',settings['python'],settings['release']+'/deploy/portable_service.py',str(layout.root),component]
    return f'''[Unit]
Description=Papertrail {component} ({layout.name})
After=network-online.target
Wants=network-online.target
RequiresMountsFor={quoted(layout.root)}
ConditionPathExists={scalar_path(layout.marker)}
{requirements}
[Service]
Type=simple
User={owner}
Group={pwd.getpwuid(layout.check()['uid']).pw_gid}
WorkingDirectory={scalar_path(layout.root)}
ExecStart=:{' '.join(quoted(value) for value in args)}
Restart=on-failure
RestartSec=5
TimeoutStopSec=45
KillMode=mixed
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=tmpfs
BindReadOnlyPaths={quoted(layout.root)}
BindPaths={' '.join(quoted(path) for path in writable)}
ReadWritePaths={' '.join(quoted(path) for path in writable)}
InaccessiblePaths={' '.join('-'+quoted(path) for path in hidden)}
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
StandardOutput=journal
StandardError=journal
{extra}
[Install]
WantedBy=multi-user.target
'''
