"""Offline single-file LaTeX adapter. Never fall back to an unsandboxed build."""
import fcntl
import hashlib
import os
import signal
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from django.conf import settings
from .archive import ArchiveError
from .source_mapping import read_source_pages

ROOT = Path(os.environ.get('PAPER_LATEX_ROOT', Path(settings.BASE_DIR) / '.runtime' / 'latex'))
LIMITS = {'wall_seconds': 20, 'cpu_seconds': 10, 'memory_mb': 768, 'file_mb': 12, 'total_mb': 48}
SYSTEM_CA_BUNDLES = (
    Path('/etc/pki/tls/certs/ca-bundle.crt'),
    Path('/etc/ssl/certs/ca-certificates.crt'),
    Path('/etc/ssl/cert.pem'),
)


def certificate_bundle():
    """Expose one public trust bundle; never mount host configuration or private keys."""
    for candidate in SYSTEM_CA_BUNDLES:
        try:
            path = candidate.resolve(strict=True)
            if path.is_file() and path.stat().st_size and os.access(path, os.R_OK):
                return path
        except OSError:
            continue
    raise ArchiveError('The LaTeX compiler cannot find a readable system certificate bundle. '
                       'This is a server setup problem; changing the paper source will not fix it.')


def tex_escape(value):
    escapes = {'\\': r'\textbackslash{}', '{': r'\{', '}': r'\}', '%': r'\%', '&': r'\&', '$': r'\$', '#': r'\#', '_': r'\_', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}
    return ''.join(escapes.get(c, c) for c in value)


def manuscript_tex(source):
    return ('\\newcommand{\\papertitle}{' + tex_escape(source['title']) + '}\n' + source['body'] + '\n').encode('utf-8')


@lru_cache(maxsize=4)
def compile_latex(title, body):
    compiler = ROOT / 'bin' / 'tectonic'
    if not compiler.is_file() or not (ROOT / 'cache').is_dir():
        raise ArchiveError('LaTeX compiler is not installed. Ask the administrator to run dev.sh latex-setup.')
    certificates = certificate_bundle()
    # One compiler per host installation; do not queue an unbounded number of builds.
    with (ROOT / 'compile.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ArchiveError('Another preview is compiling. Try Compile preview again shortly.')
        with tempfile.TemporaryDirectory(prefix='paper-latex-') as directory:
            work = Path(directory)
            source = manuscript_tex({'title': title, 'body': body})
            (work / 'manuscript.tex').write_bytes(source)
            args = ['/usr/bin/prlimit', '--as=805306368', '--cpu=10', '--fsize=12582912', '--nofile=64', '--core=0', '--',
                    '/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
                    '--clearenv', '--setenv', 'HOME', '/work', '--setenv', 'XDG_CACHE_HOME', '/cache', '--setenv', 'XDG_CONFIG_HOME', '/config',
                    '--setenv', 'SOURCE_DATE_EPOCH', '946684800', '--setenv', 'FORCE_SOURCE_DATE', '1',
                    '--setenv', 'TECTONIC_UNTRUSTED_MODE', '1', '--setenv', 'TZ', 'UTC',
                    '--setenv', 'SSL_CERT_FILE', '/certs/ca-bundle.crt',
                    '--dir', '/certs', '--ro-bind', str(certificates), '/certs/ca-bundle.crt',
                    '--ro-bind', str(compiler), '/tectonic', '--ro-bind', str(ROOT / 'cache'), '/cache',
                    '--bind', str(work), '/work', '--dev', '/dev', '--proc', '/proc',
                    '--dir', '/config', '--remount-ro', '/', '--chdir', '/work',
                    '/tectonic', '--untrusted', '--only-cached', '--keep-logs', '--synctex', '--color', 'never', '--reruns', '1', 'manuscript.tex']
            with (work / 'compiler-output.txt').open('wb') as output:
                try:
                    process = subprocess.Popen(args, stdout=output, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                               env={'PATH': '/usr/bin:/bin'}, start_new_session=True)
                except OSError as error:
                    raise ArchiveError('The isolated LaTeX compiler could not start.') from error
                failure = None
                start = time.monotonic()
                try:
                    while process.poll() is None:
                        files = list(work.iterdir())
                        if time.monotonic() - start > LIMITS['wall_seconds']:
                            failure = 'LaTeX compilation exceeded the 20-second time limit.'
                        elif len(files) > 128 or sum(p.stat().st_size for p in files if p.is_file()) > 48 * 1024 * 1024:
                            failure = 'LaTeX compilation exceeded its output limit.'
                        if failure:
                            break
                        time.sleep(0.05)
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
            log = (work / 'compiler-output.txt').read_text(errors='replace')[-8000:]
            pdf = work / 'manuscript.pdf'
            if failure or process.returncode or not pdf.is_file():
                raise ArchiveError((failure or 'LaTeX compile failed. Fix the source and compile again.') + '\n' + log)
            data = pdf.read_bytes()
            if not data.startswith(b'%PDF-') or len(data) > 12 * 1024 * 1024:
                raise ArchiveError('LaTeX output is not a PDF within the 12 MB limit.')
            mapping = read_source_pages(work, body, manuscript_tex({'title': title, 'body': ''}).decode().count('\n') - 1)
            return data, {'engine': 'tectonic-0.17.0', 'engine_sha256': hashlib.sha256(compiler.read_bytes()).hexdigest(),
                          'bundle_indexes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT / 'cache' / 'tectonic' / 'bundles' / 'data').glob('*.index'))},
                          'adapter': 'latex-v1', 'offline': True, 'untrusted': True, 'limits': LIMITS,
                          'source_date_epoch': 946684800, 'reruns': 1, 'synctex': True,
                          'input_sha256': hashlib.sha256(source).hexdigest(), 'log': log}, mapping
