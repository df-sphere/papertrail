import json
import math
from django.http import JsonResponse


class JSONRequestMiddleware:
    """All application writes accept objects; reject malformed envelopes early."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith('/api/') and request.method in ('POST', 'PATCH') and request.content_type == 'application/json':
            try:
                def reject_constant(value):
                    raise ValueError('Non-finite JSON number')
                def finite_float(value):
                    result = float(value)
                    if not math.isfinite(result):
                        raise ValueError('Non-finite JSON number')
                    return result
                data = json.loads(request.body, parse_constant=reject_constant, parse_float=finite_float)
                if not isinstance(data, dict):
                    raise ValueError('Object required')
            except (ValueError, UnicodeError):
                return JsonResponse({'detail': 'Expected a JSON object with finite numbers'}, status=400)
        response = self.get_response(request)
        from .approvals import finish
        finish(request, response)
        response['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; img-src 'self' data: blob:; font-src 'self' data: blob:; connect-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        response['Referrer-Policy'] = 'same-origin'
        if request.path.startswith('/api/'):
            response['Cache-Control'] = 'private, no-store'
        return response
