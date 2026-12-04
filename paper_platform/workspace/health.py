"""Minimal release/database readiness; no configuration or credentials exposed."""
import json
from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        version = json.loads((settings.BASE_DIR / 'release.json').read_text())['version']
    except Exception:
        return JsonResponse({'ready': False}, status=503, headers={'Cache-Control': 'no-store'})
    return JsonResponse({'ready': True, 'version': version}, headers={'Cache-Control': 'no-store'})
