"""Verify the actual database, schema, storage and sandbox before activation."""
import json
import os
import sys
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class Command(BaseCommand):
    help = 'Check release/runtime compatibility and applied migrations. --latex also compiles an isolated REVTeX sample. Does not send email.'

    def add_arguments(self, parser):
        parser.add_argument('--latex', action='store_true')

    def handle(self, *args, **options):
        release = json.loads((settings.BASE_DIR / 'release.json').read_text())
        current = sys.version_info[:2]
        if not tuple(map(int, release['python']['min'].split('.'))) <= current < tuple(map(int, release['python']['max_exclusive'].split('.'))):
            raise CommandError('Python version is outside this release’s supported range.')
        if not settings.DEBUG:
            info = settings.RUNTIME.stat()
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise CommandError('Production runtime must be owned by the service account with mode 0700.')
            if connection.vendor != 'postgresql':
                raise CommandError('Production requires PostgreSQL.')
        connection.ensure_connection()
        if connection.vendor == 'postgresql':
            major = connection.pg_version // 10000
            if not release['postgresql']['min'] <= major < release['postgresql']['max_exclusive']:
                raise CommandError('PostgreSQL major version is unsupported by this release; upgrade it separately.')
            if not settings.DEBUG:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname = current_user')
                    if cursor.fetchone()[0]:
                        raise CommandError('The production database account must not have administrator, role-creation, replication or row-security bypass privileges.')
        executor = MigrationExecutor(connection)
        executor.loader.check_consistent_history(connection)
        unknown = set(executor.loader.applied_migrations) - set(executor.loader.disk_migrations)
        if unknown:
            raise CommandError('Database contains unknown/newer migrations. Restore matching application code; do not downgrade.')
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise CommandError('Database migrations are pending. Run the supported upgrade command.')
        if options['latex']:
            from workspace.latex import compile_latex
            try:
                data, _, _ = compile_latex('Installation check', r'\documentclass{revtex4-2}' + '\n' + r'\begin{document}Sandbox check.\end{document}')
                if not data.startswith(b'%PDF-'):
                    raise ValueError()
            except Exception as error:
                raise CommandError('Isolated LaTeX check failed: ' + str(error)) from None
        self.stdout.write(json.dumps({'version': release['version'], 'schema_current': True,
                                      'database': connection.vendor, 'latex_checked': options['latex']}))
