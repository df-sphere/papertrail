"""Opt-in private PostgreSQL cold backup/restore, with no system services.

PAPER_TEST_PRIVATE_TOOLS points to a disposable prepared installation containing
tools/postgresql-*, tools/python-*, tools/latex-* and one prepared release. All
database writes go to a new temporary cluster; the supplied tools are read-only.
"""
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy import portable as manager
from deploy.storage import Layout, read_json, atomic_json


@unittest.skipUnless(os.environ.get('PAPER_TEST_PRIVATE_TOOLS'),'Requires prepared private runtime tools')
class PrivatePostgresTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pt-private-pg-')
        self.addCleanup(self.temp.cleanup)
        self.layout=Layout(Path(self.temp.name)/'installation').reserve()
        self.layout.socket=Path(self.temp.name)/'socket';self.layout.socket.mkdir(mode=0o700)
        supplied=Path(os.environ['PAPER_TEST_PRIVATE_TOOLS'])
        self.settings={'mode':'https','proxy':'external','domain':'papers.example.org','port':18779,'version':'0.31.0',
                       'release':str(sorted((supplied/'releases').glob('0.31.0-*'))[-1]),
                       'postgres':str(next((supplied/'tools').glob('postgresql-*'))/'bin'),
                       'python':str(next((supplied/'tools').glob('python-*'))/'python/bin/python3'),
                       'latex':str(next((supplied/'tools').glob('latex-*')))}
        self.running=False
        self.addCleanup(lambda:self.service(self.layout,'stop','database'))
        manager.write_config(self.layout,self.settings,self.settings['latex'])
        manager.write_network(self.layout,self.settings)
        manager.init_database(self.layout,self.settings)
        self.service(self.layout,'start','database')
        manager.provision_database(self.layout,self.settings)

    def service(self,layout,action,component,check=True):
        if component!='database':return True
        binary=Path(self.settings['postgres'])/'pg_ctl'
        args=[str(binary),'-D',str(layout.database),'-w']
        if action=='start' and not self.running:
            args+=['-l',str(layout.logs/'postgres-test.log'),'-o',"-k '"+str(layout.socket)+"' -h '' -p 5432",'start']
        elif action=='stop' and self.running:args+=['-m','fast','stop']
        else:return True
        result=subprocess.run(args,env=layout.environment(),capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.running=action=='start';return True

    def python(self,source):
        release=Path(self.settings['release'])
        env=dict(self.layout.environment(),PAPER_CONFIG_FILE=str(self.layout.config/'app.json'),DJANGO_SETTINGS_MODULE='config.settings')
        result=subprocess.run([str(release/'.venv/bin/python'),'-c','import django;django.setup();'+source],cwd=release,
                              env=env,text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        return result.stdout.strip()

    def test_migration_retry_cold_backup_and_interrupted_restore_preserve_records(self):
        # Begin at the previous schema and retain representative account/comment state.
        manager.manage(self.layout,self.settings,'migrate','workspace','0025','--noinput',capture=True)
        manager.manage(self.layout,self.settings,'bootstrap_root','--password-stdin',input=secrets.token_urlsafe(32)+'\n',capture=True)
        self.python("from django.contrib.auth import get_user_model; from workspace.models import UserPreferences,DiscussionLog,DiscussionEvent;import uuid;"
                    "u=get_user_model().objects.get(username='root');UserPreferences.objects.create(user=u,dark_mode=True,pdf_zoom=125);"
                    "p=DiscussionLog.objects.create(paper_id=uuid.uuid4(),revision=1);"
                    "DiscussionEvent.objects.create(paper=p,sequence=1,request_id=uuid.uuid4(),value={'comment':'retain me'})")
        before=self.python("from django.contrib.auth import get_user_model;print(get_user_model().objects.get(username='root').password)")
        for _ in range(2):manager.manage(self.layout,self.settings,'migrate','--noinput',capture=True)
        manager.init_database(self.layout,self.settings)  # Must not reset the committed cluster.
        manager.provision_database(self.layout,self.settings)
        manager.manage(self.layout,self.settings,'check','--deploy','--fail-level','WARNING',capture=True)
        manager.manage(self.layout,self.settings,'check_installation','--latex',capture=True)
        atomic_json(self.layout.installation,self.settings)
        (self.layout.runtime/'paper.tex').write_text('durable paper')
        with patch.object(manager,'service',side_effect=self.service),patch.object(manager,'register'):
            backup=manager.snapshot(self.layout,self.settings)
            self.service(self.layout,'start','database')
            self.python("from workspace.models import UserPreferences,DiscussionEvent;UserPreferences.objects.update(pdf_zoom=50);DiscussionEvent.objects.all().delete()")
            (self.layout.runtime/'paper.tex').write_text('changed')
            with patch.object(manager,'manage',side_effect=RuntimeError('simulated interrupted validation')):
                with self.assertRaises(RuntimeError):manager.restore(self.layout,backup)
            self.assertEqual(read_json(self.layout.operation)['phase'],'checking')
            manager.restore(self.layout,backup)
        self.assertEqual((self.layout.runtime/'paper.tex').read_text(),'durable paper')
        self.assertEqual(self.python("from django.contrib.auth import get_user_model;print(get_user_model().objects.get(username='root').password)"),before)
        self.assertEqual(self.python("from workspace.models import UserPreferences,DiscussionEvent;print(UserPreferences.objects.get().pdf_zoom,DiscussionEvent.objects.get().value['comment'])"),'125 retain me')
        self.assertFalse(self.layout.operation.exists())


if __name__=='__main__':unittest.main()
