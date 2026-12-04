"""Authenticated HTTP MCP, with the normal API middleware and authorization path."""
from contextvars import ContextVar
from email.message import Message
import io
import sys
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlsplit, unquote

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.handlers.wsgi import WSGIHandler
from django.core.exceptions import DisallowedHost
from django.db import close_old_connections
from django.http import HttpRequest
from rest_framework.exceptions import AuthenticationFailed
from starlette.responses import JSONResponse

from mcp_server import Service, create_server


_caller = ContextVar('papertrail_mcp_caller')


class CallerService:
    """SDK tool functions resolve a separate service for every HTTP request."""
    def __getattr__(self, name):
        return getattr(_caller.get(), name)


class APIResponse(io.BytesIO):
    def __init__(self, content, headers, status):
        super().__init__(content)
        self.headers = headers
        self.status = status


class InternalAPI:
    """Dispatch into Django's real WSGI stack, without networking or test clients.

    No session cookies or caller-selected authentication are forwarded. Every tool
    goes through bearer authentication, scoped credentials, grants and approvals.
    """
    def __init__(self, origin):
        self.origin = origin
        self.app = WSGIHandler()

    def open(self, request, timeout=None):
        parsed = urlsplit(request.full_url)
        if f'{parsed.scheme}://{parsed.netloc}' != self.origin or not parsed.path.startswith('/api/'):
            raise ValueError('Only this Papertrail API can be called.')
        content = request.data or b''
        environ = {
            'REQUEST_METHOD': request.get_method(), 'SCRIPT_NAME': '',
            'PATH_INFO': unquote(parsed.path).encode('utf-8').decode('latin-1'),
            'QUERY_STRING': parsed.query, 'SERVER_NAME': parsed.hostname,
            'SERVER_PORT': str(parsed.port or (443 if parsed.scheme == 'https' else 80)),
            'SERVER_PROTOCOL': 'HTTP/1.1', 'HTTP_HOST': parsed.netloc,
            'CONTENT_LENGTH': str(len(content)), 'wsgi.version': (1, 0),
            'wsgi.url_scheme': parsed.scheme, 'wsgi.input': io.BytesIO(content),
            'wsgi.errors': sys.stderr, 'wsgi.multithread': True,
            'wsgi.multiprocess': False, 'wsgi.run_once': False,
        }
        allowed = {'authorization', 'accept', 'content-type', 'idempotency-key', 'x-papertrail-approval'}
        for name, value in request.header_items():
            if name.lower() in allowed:
                key = 'CONTENT_TYPE' if name.lower() == 'content-type' else 'HTTP_' + name.upper().replace('-', '_')
                environ[key] = value
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured['status'] = int(status.split()[0])
            captured['headers'] = Message()
            for name, value in headers:
                captured['headers'][name] = value

        response = self.app(environ, start_response)
        try:
            chunks, size = [], 0
            for chunk in response:
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise ValueError('Response is too large. Request a smaller snapshot or artifact.')
                chunks.append(chunk)
            data = b''.join(chunks)
        finally:
            response.close()
        if 300 <= captured['status'] < 400:
            raise ValueError('The API redirected this request. Use the documented API path including its trailing slash.')
        if captured['status'] >= 400:
            raise HTTPError(request.full_url, captured['status'], 'API request failed', captured['headers'], io.BytesIO(data))
        return APIResponse(data, captured['headers'], captured['status'])


class RemoteService(Service):
    # HTTP requests are independent; proposal IDs and backend revision/review
    # policy carry the workflow. Never retain another request's token or task.
    remote = True

    def __init__(self, origin, token, context):
        super().__init__(origin, token)
        self.opener = InternalAPI(origin)
        self.chat_bound = hasattr(context, 'chat_job')
        credential = getattr(context, 'staging_credential', None)
        if credential:
            self.task = {'paper': str(credential.proposal.paper_id), 'id': str(credential.proposal_id), 'token': token}


def authenticate(token):
    from .auth import AgentAuthentication
    close_old_connections()
    try:
        request = SimpleNamespace(headers={'Authorization': 'Bearer ' + token})
        AgentAuthentication().authenticate(request)
        return request
    finally:
        close_old_connections()


class RemoteMCP:
    def __init__(self):
        from mcp.server.transport_security import TransportSecuritySettings
        server = create_server(CallerService(), remote=True)
        # Host and exact same-origin checks are enforced below using Django's
        # configured hosts, including HTTPS reverse-proxy deployments.
        self.app = server.streamable_http_app(
            streamable_http_path='/mcp', stateless_http=True, json_response=True,
            max_request_body_size=settings.DATA_UPLOAD_MAX_MEMORY_SIZE + 1024 * 1024,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            return await self.app(scope, receive, send)

        async def reject(status, message):
            headers = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY'}
            if not settings.DEBUG and scope.get('scheme') == 'https':
                headers['Strict-Transport-Security'] = f'max-age={settings.SECURE_HSTS_SECONDS}'
            if status == 401:
                headers['WWW-Authenticate'] = 'Bearer realm="Papertrail MCP"'
            await JSONResponse({'detail': message}, status_code=status, headers=headers)(scope, receive, send)

        headers = {}
        for key, value in scope['headers']:
            key = key.lower()
            if key in (b'host', b'origin', b'authorization') and key in headers:
                return await reject(400, 'Duplicate security headers are not accepted.')
            headers[key] = value.decode('latin-1')
        check = HttpRequest()
        if not headers.get(b'host'):
            return await reject(400, 'Host is required.')
        check.META['HTTP_HOST'] = headers.get(b'host', '')
        try:
            host = check.get_host()
        except DisallowedHost:
            return await reject(400, 'Host is not allowed.')
        origin = scope.get('scheme', 'http') + '://' + host
        if headers.get(b'origin') is not None and headers[b'origin'] != origin:
            return await reject(403, 'Origin must match the Papertrail website origin.')
        if not settings.DEBUG and scope.get('scheme') != 'https':
            return await reject(400, 'HTTPS is required.')
        if scope.get('query_string'):
            return await reject(400, 'Use the /mcp endpoint without query parameters. Supply credentials in Authorization.')
        authorization = headers.get(b'authorization', '')
        if not authorization.startswith('Bearer ') or len(authorization) > 8192 or any(c in authorization for c in ('\r', '\n')):
            return await reject(401, 'Supply an agent token in Authorization: Bearer <token>.')
        token = authorization[7:]
        try:
            context = await sync_to_async(authenticate, thread_sensitive=True)(token)
        except AuthenticationFailed:
            return await reject(401, 'Invalid, expired or revoked agent credential.')
        caller_token = _caller.set(RemoteService(origin, token, context))

        async def private_send(message):
            if message['type'] == 'http.response.start':
                if not settings.DEBUG and scope.get('scheme') == 'https':
                    message['headers'] = list(message.get('headers', [])) + [(b'strict-transport-security', f'max-age={settings.SECURE_HSTS_SECONDS}'.encode())]
                message['headers'] = list(message.get('headers', [])) + [(b'cache-control', b'private, no-store'), (b'x-content-type-options', b'nosniff')]
            await send(message)

        try:
            # Accept the conventional trailing slash without an HTTP redirect.
            await self.app({**scope, 'path': '/mcp', 'raw_path': b'/mcp'}, receive, private_send)
        finally:
            _caller.reset(caller_token)
