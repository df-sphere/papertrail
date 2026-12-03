from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4
from django.apps import apps
from django.db import connection
from .archive import fingerprint, immutable_write
from .models import ContentConflict, Paper, PaperNumber, PaperUpstream
from .paper_identity import paper_number, pdf_filename
from .test_staging import StagingTestBase
from .views import index_record


class PaperIdentityTests(StagingTestBase):
    def test_number_survives_rename_index_rebuild_remove_and_restoration(self):
        number = paper_number(self.pid)
        before = self.archive.export()
        self.assertEqual(self.client.get('/api/papers/').json()[0]['number'], number)
        self.assertEqual(self.archive.export(), before)
        renamed = self.archive.publish(self.first['id'], str(uuid4()), self.first['actor'], 'Rename',
            {'type':'metadata','title':'Renamed paper'})
        Paper.objects.all().delete()
        index_record(renamed)
        self.assertEqual(self.client.get('/api/papers/').json()[0]['download_name'], f'paper_{number}_renamed-paper.pdf')
        from .papers import remove_paper
        remove_paper(self.pid)
        self.assertEqual(self.client.get('/api/papers/').json(), [])
        self.assertEqual(paper_number(self.pid), number)
        PaperUpstream.objects.filter(paper_id=self.pid).update(removed_at=None)
        self.assertEqual(self.client.get('/api/papers/').json()[0]['number'], number)
        another = self.seed_paper(self.root, str(uuid4()), 'Another')
        self.assertGreater(paper_number(another['paper_id']), number)

    def test_migration_covers_retained_memberships_removed_papers_and_disposable_indexes(self):
        removed = uuid4(); indexed = uuid4()
        PaperUpstream.objects.create(paper_id=removed)
        Paper.objects.create(id=indexed,title='Indexed',head='a'*64)
        PaperNumber.objects.all().delete()
        migrate = import_module('workspace.migrations.0021_pdf_preferences_paper_numbers').number_existing_papers
        migrate(apps, SimpleNamespace(connection=connection))
        identities = dict(PaperNumber.objects.values_list('paper_id','number'))
        self.assertEqual(set(map(str,identities)), {self.pid,str(removed),str(indexed)})
        migrate(apps, SimpleNamespace(connection=connection))
        self.assertEqual(dict(PaperNumber.objects.values_list('paper_id','number')), identities)

    def test_download_names_are_safe_bounded_and_do_not_rename_retained_artifacts(self):
        number=paper_number(self.pid)
        self.assertEqual(pdf_filename(number,'Café / DFT: α?'), f'paper_{number}_cafe-dft.pdf')
        self.assertEqual(pdf_filename(number,'../\\\r\n" 中文'), f'paper_{number}.pdf')
        self.assertEqual(pdf_filename(number,'x'*100), f'paper_{number}_'+('x'*64)+'.pdf')
        data=b'%PDF-1.4\nfixture\n%%EOF'; digest=fingerprint(data)
        immutable_write(self.archive.path/'artifacts'/digest,data)
        self.archive.publish(self.first['id'],str(uuid4()),self.first['actor'],'PDF',
            {'type':'manuscript','artifact':{'sha256':digest,'size':len(data),'name':'old-name.pdf','media_type':'application/pdf'}})
        before=self.archive.export()
        path=f'/api/papers/{self.pid}/artifacts/{digest}/'
        for suffix,mode in (('', 'inline'),('?download=1','attachment')):
            response=self.other.get(path+suffix)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response['Content-Disposition'],f'{mode}; filename="paper_{number}_original.pdf"')
            self.assertEqual(response.content,data)
        self.assertEqual(self.archive.export(),before)
        renamed = self.client.get(path + f'?download=1&name=paper_{number}_renamed.pdf')
        self.assertEqual(renamed['Content-Disposition'], f'attachment; filename="paper_{number}_renamed.pdf"')
        for name in ('../bad.pdf', f'paper_{number + 1}.pdf', f'paper_{number}_bad%0d%0aheader.pdf'):
            self.assertEqual(self.client.get(path + '?name=' + name).status_code, 400)

    def test_staged_pdf_download_uses_its_title_and_the_same_paper_number(self):
        import base64
        from .editing import render_pdf
        pdf=render_pdf({'format':'markdown','title':'Staged title','body':'Draft text.'}, True)
        row=self.saved(self.create(),[{'type':'metadata','title':'Staged title'},
            {'type':'manuscript','name':'uploaded.pdf','pdf_base64':base64.b64encode(pdf).decode()}])
        artifact=row['state']['manuscript']
        self.assertIsNotNone(artifact)
        response=self.other.get(self.url+row['id']+'/artifacts/'+artifact['sha256']+'/?download=1')
        self.assertEqual(response.status_code,200,response.content[:200])
        self.assertEqual(response['Content-Disposition'],f'attachment; filename="paper_{paper_number(self.pid)}_staged-title.pdf"')

    def test_conflict_pdf_download_uses_same_identity_without_publishing(self):
        import copy
        data=b'%PDF-1.4\ncompeting submission\n%%EOF'; digest=fingerprint(data)
        immutable_write(self.archive.path/'artifacts'/digest,data)
        state=copy.deepcopy(self.first['state'])
        state['artifacts'][digest]={'sha256':digest,'size':len(data),'name':'old-name.pdf','media_type':'application/pdf'}
        review=ContentConflict.objects.create(paper_id=self.pid,branch='master',owner_id=str(self.root.pk),
            base_commit=self.first['id'],target_commit=self.first['id'],incoming_actor=self.first['actor'],
            incoming_state=state,note='Competing PDF',request_id=uuid4(),request_hash='a'*64)
        path=f'/api/papers/{self.pid}/conflicts/{review.pk}/artifacts/{digest}/'
        before=self.archive.export()
        for suffix,mode in (('', 'inline'),('?download=1','attachment')):
            response=self.other.get(path+suffix)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response['Content-Disposition'],f'{mode}; filename="paper_{paper_number(self.pid)}_original.pdf"')
            self.assertEqual(response.content,data)
        self.assertEqual(self.archive.export(),before)
