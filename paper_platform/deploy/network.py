"""Persistent loopback listener and proxy choices, shared by setup and management."""
import socket
from .release import DeploymentError


def port_number(value):
    try: result = int(value)
    except (TypeError, ValueError): raise DeploymentError('Use an application port between 1024 and 65535.') from None
    if isinstance(value, bool) or not 1024 <= result <= 65535:
        raise DeploymentError('Use an application port between 1024 and 65535.')
    return result


def network_settings(record=None):
    record = record or {}
    proxy = record.get('proxy', 'managed')
    if proxy not in ('managed', 'external'):
        raise DeploymentError('Unknown HTTPS proxy mode.')
    return {'port': port_number(record.get('port', 8765)), 'proxy': proxy}


def check_port(port, host='127.0.0.1'):
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try: probe.bind((host, port))
        except OSError as error:
            raise DeploymentError(f'Port {host}:{port} is unavailable ({error.strerror}). Choose another port; no process was stopped.') from None


def public_ports():
    for port in (80, 443):
        try:
            check_port(port, '0.0.0.0')
            if socket.has_ipv6:
                with socket.socket(socket.AF_INET6) as probe:
                    probe.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    try: probe.bind(('::', port))
                    except OSError as error:
                        if error.errno not in (97, 99): raise
        except (DeploymentError, OSError):
            raise DeploymentError(f'Public port {port} is already used or unavailable. Choose --proxy external and route this hostname through the existing HTTPS server; it will not be stopped.') from None
