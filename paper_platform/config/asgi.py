"""One HTTP origin for Django and authenticated Streamable HTTP MCP."""
import os

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

from django.core.asgi import get_asgi_application

django_application = get_asgi_application()

from workspace.remote_mcp import RemoteMCP

mcp_application = RemoteMCP()


async def application(scope, receive, send):
    if scope['type'] == 'lifespan' or scope.get('path') in ('/mcp', '/mcp/'):
        return await mcp_application(scope, receive, send)
    return await django_application(scope, receive, send)
