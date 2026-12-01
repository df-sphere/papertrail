#!/usr/bin/env python3
"""MCP permission host: requests decisions from the worker, never self-approves."""
import json
import os
import socket


def request_decision(kind, payload):
    path = os.environ.get('PAPER_APPROVAL_SOCKET')
    if not path:
        return {'status': 'deny', 'answer': {}, 'detail': 'No permission host is connected.'}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(1850)
        client.connect(path)
        client.sendall((json.dumps({'kind': kind, 'payload': payload})+'\n').encode())
        with client.makefile('rb') as stream:
            return json.loads(stream.readline(65537))


def create_server():
    from mcp.server import MCPServer
    server = MCPServer('Papertrail permissions')

    @server.tool(structured_output=False)
    def approve(tool_name: str, input: dict, tool_use_id: str = '') -> str:
        """Ask the human owner to approve exactly this local tool invocation."""
        try:
            answer = request_decision('permission', {'tool_name': tool_name, 'input': input, 'tool_use_id': tool_use_id})
            if answer.get('status') == 'allow':
                return json.dumps({'behavior': 'allow', 'updatedInput': input})
        except Exception:
            pass
        return json.dumps({'behavior': 'deny', 'message': 'The owner did not approve this action. Continue without it or explain the blocker.'})

    @server.tool()
    def ask_user(question: str) -> dict:
        """Ask a clarification in the private website chat and wait for its owner."""
        answer = request_decision('input', {'questions': [{'id': 'answer', 'question': question}]})
        return {'answer': answer.get('answer', {}).get('answer', ''), 'status': answer.get('status')}

    return server


if __name__ == '__main__':
    create_server().run(transport='stdio')
