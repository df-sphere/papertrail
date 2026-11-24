from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase, override_settings


class FrontendCacheTests(SimpleTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.dist = self.base / 'frontend' / 'dist'
        self.dist.mkdir(parents=True)
        self.override = override_settings(BASE_DIR=self.base)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def test_entry_points_cannot_cache_obsolete_frontend_controls(self):
        index = self.dist / 'index.html'
        index.write_text('<html>old interface</html>')
        for path in ('/', '/index.html', '/workspace/paper'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response['Cache-Control'], 'no-store')
                self.assertEqual(b''.join(response.streaming_content), b'<html>old interface</html>')
                response.close()
        index.write_text('<html>database preferences</html>')
        response = self.client.get('/')
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertEqual(b''.join(response.streaming_content), b'<html>database preferences</html>')
        response.close()

    def test_unbuilt_frontend_error_is_not_cached_after_build(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response['Cache-Control'], 'no-store')
        (self.dist / 'index.html').write_text('<html>ready</html>')
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        response.close()
