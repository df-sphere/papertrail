import tempfile
from pathlib import Path
from unittest.mock import patch
from django.test import SimpleTestCase
from .archive import ArchiveError
from .latex import certificate_bundle, compile_latex
from .tests import RuntimeMixin


class CertificateBundleTests(SimpleTestCase):
    def test_public_bundle_symlink_is_resolved_and_unusable_candidates_are_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            missing, empty, public, link = [root / name for name in ('missing', 'empty', 'public.pem', 'bundle.crt')]
            empty.touch(); public.write_text('Synthetic certificate fixture'); link.symlink_to(public)
            with patch('workspace.latex.SYSTEM_CA_BUNDLES', (missing, empty, link)):
                self.assertEqual(certificate_bundle(), public)

    def test_missing_certificates_explain_server_failure_before_running_the_compiler(self):
        compile_latex.cache_clear()
        with patch('workspace.latex.SYSTEM_CA_BUNDLES', ()), patch('workspace.latex.subprocess.Popen') as process:
            with self.assertRaisesMessage(ArchiveError, 'server setup problem'):
                compile_latex('Certificate diagnostic', r'\documentclass{article}\begin{document}Test\end{document}')
            process.assert_not_called()


class IsolatedCompilerCertificateTests(RuntimeMixin, SimpleTestCase):
    def test_cold_offline_compilation_loads_only_public_certificates_and_keeps_isolation(self):
        import subprocess
        compile_latex.cache_clear()
        with patch('workspace.latex.subprocess.Popen', wraps=subprocess.Popen) as process:
            pdf, _build, _mapping = compile_latex('Cold certificate test',
                '\\documentclass{article}\n\\begin{document}\nOffline certificate check.\n\\end{document}')
        self.assertTrue(pdf.startswith(b'%PDF-'))
        args = process.call_args.args[0]
        self.assertIn('--unshare-all', args)
        self.assertIn('--only-cached', args)
        self.assertIn('--untrusted', args)
        source = str(certificate_bundle())
        index = args.index(source)
        self.assertEqual(args[index-1:index+2], ['--ro-bind', source, '/certs/ca-bundle.crt'])
        self.assertIn('SSL_CERT_FILE', args)
        self.assertNotIn('/etc', args)
        compile_latex.cache_clear()
