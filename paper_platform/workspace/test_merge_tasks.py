from uuid import uuid4
from .test_staging import StagingTestBase
from rest_framework.test import APIClient


class MergeTaskTests(StagingTestBase):
    def test_lists_separate_drafts_and_merges_before_limit_with_existing_access_checks(self):
        from .models import StagingProposal, Membership
        self.fork('incoming'); self.fork('destination')
        merge = self.merge(client=self.client)
        draft = self.create()
        for endpoint in ('/api/staging/', self.url):
            for kind, expected in (('content', [draft['id']]), ('merge', [merge['id']]), ('', [draft['id'], merge['id']])):
                response = self.client.get(endpoint, {'kind': kind})
                self.assertEqual(response.status_code, 200, response.content)
                items = response.json()['items'] if endpoint == '/api/staging/' else response.json()
                self.assertCountEqual([item['id'] for item in items], expected)
            self.assertEqual(self.client.get(endpoint, {'kind': 'unknown'}).status_code, 400)
        self.assertEqual(len(self.client.get('/api/staging/?kind=merge&mine=1').json()['items']), 1)
        StagingProposal.objects.filter(pk=merge['id']).update(status='closed')
        self.assertEqual(self.client.get('/api/staging/?kind=merge').json()['items'], [])
        StagingProposal.objects.bulk_create([StagingProposal(paper_id=self.pid, owner=self.root,
            actor=draft['actor'], title='Extra draft', branch='master', base_commit=draft['base_commit'],
            target_commit=draft['target_commit'], state={}, request_id=uuid4(), request_hash='fixture') for _ in range(201)])
        self.assertEqual([item['id'] for item in self.client.get('/api/staging/?kind=merge&closed=1').json()['items']], [merge['id']])
        Membership.objects.filter(user=self.alice, paper_id=self.pid).delete()
        self.assertEqual(self.other.get('/api/staging/?kind=merge&closed=1').json()['items'], [])
        self.agent.paper_ids = []; self.agent.save()
        self.assertEqual(self.bot.get('/api/staging/?kind=content').json()['items'], [])

    def post(self, client, path, body, key=None):
        return client.post(f'/api/papers/{self.pid}/{path}', body, format='json', HTTP_IDEMPOTENCY_KEY=key or str(uuid4()))

    def fork(self, name, client=None, source='master'):
        head = self.archive.head(source)['id']
        response = self.post(client or self.other, 'branches/', {'name': name, 'from_branch': source,
            'base_commit': head, 'expected_head': head, 'note': 'Fixture branch'})
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def change(self, branch, title, client=None):
        response = self.post(client or self.other, 'changes/', {'branch': branch,
            'expected_head': self.archive.head(branch)['id'], 'note': 'Fixture change',
            'command': {'type': 'metadata', 'title': title}})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def paper(self, branch, body, client=None, format='markdown'):
        response = self.post(client or self.other, 'edit/', {'branch': branch,
            'expected_head': self.archive.head(branch)['id'], 'note': 'Fixture paper',
            'document': {'title': 'Merge paper', 'format': format, 'body': body}})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def merge(self, source='incoming', target='destination', client=None, review=True):
        response = self.post(client or self.other, 'staging/', {'title': 'Branch comparison', 'branch': target,
            'expected_head': self.archive.head(target)['id'], 'merge_source_branch': source,
            'expected_source': self.archive.head(source)['id'], 'review_first': review})
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def action(self, row, action, client=None, **extra):
        return self.post(client or self.other, 'staging/'+row['id']+'/',
            {'action': action, 'expected_revision': row['revision'], **extra})

    def finish(self, row, client=None):
        ready = self.action(row, 'submit', client)
        self.assertEqual(ready.status_code, 200, ready.content)
        row = ready.json()
        return self.action(row, 'publish', client, note='Reviewed branches', confirmed=True,
            expected_head=row['target_commit'], expected_source=row['merge_source_commit'])

    def test_owner_merges_into_own_branch_preserves_both_parents_and_other_heads(self):
        self.fork('incoming'); self.fork('destination')
        source = self.change('incoming', 'Merged title')
        target = self.archive.head('destination')['id']
        row = self.merge()
        self.assertEqual(row['owner_id'], str(self.alice.pk))
        self.assertTrue(row['can_approve'])
        self.assertEqual(self.archive.head('destination')['id'], target)
        result = self.finish(row)
        self.assertEqual(result.status_code, 200, result.content)
        merged = self.archive.head('destination')
        self.assertEqual(merged['parents'], [target, source['id']])
        self.assertEqual(merged['state']['title'], 'Merged title')
        self.assertEqual(self.archive.head('incoming')['id'], source['id'])
        self.assertEqual(self.archive.head()['id'], self.first['id'])

    def test_non_root_proposes_master_but_only_root_can_publish(self):
        self.fork('incoming'); self.change('incoming', 'Proposed for root')
        row = self.merge(target='master')
        self.assertFalse(row['can_approve']); self.assertTrue(row['can_edit'])
        ready = self.action(row, 'submit').json()
        denied = self.action(ready, 'publish', confirmed=True, note='No authority',
            expected_head=ready['target_commit'], expected_source=ready['merge_source_commit'])
        self.assertEqual(denied.status_code, 403)
        result = self.finish(ready, self.client)
        self.assertEqual(result.status_code, 200, result.content)

    def test_only_destination_owner_publishes_even_if_root_created_review(self):
        self.fork('incoming', self.client); self.fork('destination')
        self.change('incoming', 'Source title', self.client)
        row = self.merge(client=self.client)
        self.assertTrue(row['can_edit']); self.assertFalse(row['can_approve'])
        self.assertEqual(self.finish(row, self.client).status_code, 403)
        current = self.other.get(self.url + row['id'] + '/').json()
        self.assertEqual(self.finish(current).status_code, 200)

    def test_keep_destination_still_records_merge_ancestry_and_exact_source(self):
        self.fork('incoming'); self.fork('destination')
        self.change('incoming', 'Source title'); target = self.change('destination', 'Destination title')
        row = self.merge()
        row = self.action(row, 'resolve', conflict_id=row['conflicts'][0]['id'], choice='current').json()
        row = self.action(row, 'submit').json()
        missing = self.action(row, 'publish', expected_head=row['target_commit'], confirmed=True, note='Keep destination')
        self.assertEqual(missing.status_code, 409)
        result = self.finish(row)
        self.assertEqual(result.status_code, 200, result.content)
        head = self.archive.head('destination')
        self.assertEqual(head['state'], target['state'])
        self.assertEqual(head['parents'], [target['id'], row['merge_source_commit']])

    def test_unrelated_editor_can_comment_but_cannot_resolve_or_publish(self):
        self.fork('incoming'); self.fork('destination')
        self.change('incoming', 'Source'); self.change('destination', 'Target')
        row = self.merge()
        bob = APIClient(); bob.force_login(self.bob)
        self.assertEqual(self.action(row, 'resolve', bob, conflict_id=row['conflicts'][0]['id'], choice='incoming').status_code, 403)
        comment = self.post(bob, 'staging/' + row['id'] + '/comments/', {'revision': row['revision'], 'body': 'Review note'})
        self.assertEqual(comment.status_code, 200, comment.content)
        self.assertEqual(self.archive.head('destination')['id'], row['target_commit'])

    def test_text_regions_combine_independent_edits_then_compile_once_for_publication(self):
        base = 'Introduction\n\nOriginal results\n\nOriginal conclusion\n'
        self.paper('master', base, self.client)
        self.fork('incoming'); self.fork('destination')
        self.paper('incoming', base.replace('Original results', 'Updated results'))
        self.paper('destination', base.replace('Original conclusion', 'Updated conclusion'))
        row = self.merge()
        self.assertEqual(row['remaining'], 0)
        self.assertIn('Updated results', row['state']['manuscript']['source']['body'])
        self.assertIn('Updated conclusion', row['state']['manuscript']['source']['body'])
        result = self.finish(row)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertIn('sha256', self.archive.head('destination')['state']['manuscript'])

    def test_source_and_destination_advances_require_refresh_and_exact_revision(self):
        self.fork('incoming'); self.fork('destination')
        self.change('incoming', 'Source'); self.change('destination', 'Destination')
        row = self.merge(); conflict = row['conflicts'][0]
        row = self.action(row, 'resolve', conflict_id=conflict['id'], choice='incoming').json()
        for branch in ('incoming', 'destination'):
            self.change(branch, 'Advanced '+branch)
            self.assertEqual(self.action(row, 'submit').status_code, 409)
            refreshed = self.action(row, 'refresh')
            self.assertEqual(refreshed.status_code, 200, refreshed.content)
            self.assertEqual(self.action(row, 'refresh').status_code, 409)
            row = refreshed.json(); self.assertEqual(row['remaining'], 1)
        old = self.other.get(f'/api/papers/{self.pid}/staging/{row["id"]}/?revision=1').json()
        self.assertNotEqual(old['merge_source_commit'], row['merge_source_commit'])

    def test_conflicts_grant_does_not_grant_publication_and_review_first_cannot_be_bypassed(self):
        self.fork('incoming', self.client); self.fork('destination', self.client)
        self.change('incoming', 'Source', self.client); self.change('destination', 'Target', self.client)
        self.agent.permissions = {'publish': 'allowed', 'conflicts': 'allowed'}; self.agent.save()
        row = self.merge(client=self.bot, review=False)
        self.assertFalse(row['review_required'])
        selected = self.action(row, 'resolve', self.bot, conflict_id=row['conflicts'][0]['id'], choice='incoming')
        self.assertEqual(selected.status_code, 200, selected.content)
        self.assertEqual(self.finish(selected.json(), self.bot).status_code, 403)
        self.agent.permissions = {'publish': 'allowed', 'conflicts': 'allowed', 'merges': 'allowed'}; self.agent.save()
        row = self.bot.get(f'/api/papers/{self.pid}/staging/{row["id"]}/').json()
        self.assertEqual(self.finish(row, self.bot).status_code, 200)
        self.change('incoming', 'Next source', self.client)
        row = self.merge(client=self.bot, review=True)
        self.assertEqual(self.finish(row, self.bot).status_code, 403)

    def test_deletion_needs_root_decision_before_destination_owner_can_merge(self):
        made = self.post(self.client, 'changes/', {'expected_head': self.first['id'], 'note': 'Fixture',
            'command': {'type': 'experiment', 'title': 'Control', 'question': 'Synthetic'}}).json()
        eid = next(iter(made['state']['experiments']))
        self.fork('incoming', self.client); self.fork('destination')
        removed = self.post(self.client, 'changes/', {'branch': 'incoming', 'expected_head': self.archive.head('incoming')['id'],
            'note': 'Remove control', 'command': {'type': 'delete', 'kind': 'experiment', 'id': eid, 'reason': 'Fixture'}})
        self.assertEqual(removed.status_code, 200)
        row = self.merge(); conflict = row['conflicts'][0]
        self.assertTrue(conflict['root_required']); self.assertFalse(conflict['can_resolve'])
        self.assertEqual(self.action(row, 'resolve', conflict_id=conflict['id'], choice='incoming').status_code, 403)
        chosen = self.action(row, 'resolve', self.client, conflict_id=conflict['id'], choice='incoming')
        self.assertEqual(chosen.status_code, 200, chosen.content)
        result = self.finish(chosen.json())
        self.assertEqual(result.status_code, 200, result.content)
        self.assertTrue(self.archive.head('destination')['state']['experiments'][eid]['deleted'])

    def test_invalid_combined_latex_blocks_publish_and_can_be_corrected(self):
        base = '\\documentclass{article}\n\\begin{document}\nOriginal result.\n\\end{document}\n'
        self.paper('master', base, self.client, format='latex')
        self.fork('incoming'); self.fork('destination')
        self.paper('incoming', base.replace('Original', 'Incoming'), format='latex')
        self.paper('destination', base.replace('Original', 'Destination'), format='latex')
        row = self.merge(); item = next(c for c in row['conflicts'] if c['kind'] == 'text')
        selected = self.action(row, 'resolve', conflict_id=item['id'], choice='custom', value='\\UndefinedMergeCommand\n')
        self.assertEqual(selected.status_code, 200, selected.content)
        row = selected.json(); head = self.archive.head('destination')['id']
        self.assertEqual(self.action(row, 'submit').status_code, 400)
        self.assertEqual(self.archive.head('destination')['id'], head)
        row = self.action(row, 'resolve', conflict_id=item['id'], choice='custom', value='Reviewed result.\n').json()
        self.assertEqual(self.finish(row).status_code, 200)

    def test_revoked_root_agent_deletion_decision_requires_new_root_review(self):
        made = self.post(self.client, 'changes/', {'expected_head': self.first['id'], 'note': 'Fixture',
            'command': {'type': 'experiment', 'title': 'Control', 'question': 'Synthetic'}}).json()
        eid = next(iter(made['state']['experiments']))
        self.fork('incoming', self.client); self.fork('destination')
        self.post(self.client, 'changes/', {'branch': 'incoming', 'expected_head': self.archive.head('incoming')['id'],
            'note': 'Remove control', 'command': {'type': 'delete', 'kind': 'experiment', 'id': eid, 'reason': 'Fixture'}})
        self.agent.permissions = {'conflicts': 'allowed', 'deletions': 'allowed'}; self.agent.save()
        row = self.merge(); item = row['conflicts'][0]
        selected = self.action(row, 'resolve', self.bot, conflict_id=item['id'], choice='incoming')
        self.assertEqual(selected.status_code, 200, selected.content)
        row = selected.json()
        for grant in ('approval', 'disabled'):
            self.agent.permissions = {'conflicts': 'allowed', 'deletions': grant}; self.agent.save()
            self.assertEqual(self.finish(row).status_code, 403)
            row = self.other.get(self.url + row['id'] + '/').json()
        row = self.other.get(self.url + row['id'] + '/').json()
        row = self.action(row, 'resolve', self.client, conflict_id=item['id'], choice='incoming').json()
        self.assertEqual(self.finish(row).status_code, 200)

    def test_legacy_review_remains_completable_by_destination_owner(self):
        self.fork('incoming'); self.fork('destination'); self.change('incoming', 'Legacy result')
        created = self.post(self.other, 'merges/', {'source_branch': 'incoming', 'target_branch': 'destination',
            'source_head': self.archive.head('incoming')['id'], 'target_head': self.archive.head('destination')['id'],
            'note': 'Legacy review'})
        self.assertEqual(created.status_code, 201, created.content)
        identity = created.json()['proposal']['id']
        detail = self.other.get(f'/api/papers/{self.pid}/merges/{identity}/').json()
        result = self.post(self.other, f'merges/{identity}/', {'action': 'complete',
            'expected_review': detail['review_head'], 'expected_source': detail['source_head'],
            'expected_target': detail['target_head'], 'confirm_review': True, 'note': 'Reviewed legacy merge'})
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(len(self.archive.head('destination')['parents']), 3)

    def test_full_paper_repair_retains_combined_edits_history_and_compile_gate(self):
        from .models import StagingRevision
        base = '\\documentclass{article}\n\\begin{document}\nIntroduction.\n\nOriginal results.\n\nOriginal conclusion.\n\\end{document}\n'
        self.paper('master', base, self.client, format='latex')
        self.fork('incoming'); self.fork('destination')
        self.paper('incoming', base.replace('Original results', 'Source results'), format='latex')
        self.paper('destination', base.replace('Original conclusion', 'Destination conclusion'), format='latex')
        row = self.merge()
        original = row['state']['manuscript']['source']
        self.assertIn('Source results', original['body'])
        self.assertIn('Destination conclusion', original['body'])
        # Simulate an old retained revision from before the new database field.
        saved = StagingRevision.objects.get(proposal_id=row['id'], revision=1)
        saved.snapshot.pop('merge_paper'); saved.save()
        before = self.archive.export()
        broken = {**original, 'body': original['body'].replace('Introduction.', '\\UndefinedMergeRepair')}
        result = self.action(row, 'edit_paper', document=broken)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(self.action(row, 'edit_paper', document=broken).status_code, 409)
        row = result.json()
        self.assertEqual(row['state']['manuscript']['source'], broken)
        self.assertEqual(self.action(row, 'submit').status_code, 400)
        self.assertEqual(self.action(row, 'publish', confirmed=True, note='Broken',
            expected_head=row['target_commit'], expected_source=row['merge_source_commit']).status_code, 409)
        self.assertEqual(self.archive.export(), before)
        old = self.other.get(self.url + row['id'] + '/?revision=1').json()
        self.assertEqual(old['state']['manuscript']['source'], original)
        fixed = {**original, 'body': original['body'].replace('Introduction.', 'Corrected introduction.')}
        row = self.action(row, 'edit_paper', document=fixed).json()
        preview = self.other.post(self.url + row['id'] + '/preview/', {'expected_revision': row['revision']}, format='json')
        self.assertEqual(preview.status_code, 200, preview.content)
        row = self.action(row, 'submit').json()
        row = self.action(row, 'edit_paper', document=fixed).json()
        self.assertEqual(row['status'], 'draft')
        self.assertEqual(self.finish(row).status_code, 200)
        merged = self.archive.head('destination')
        self.assertEqual(merged['parents'], [row['target_commit'], row['merge_source_commit']])
        self.assertEqual(merged['state']['manuscript']['source'], fixed)

    def test_paper_corrections_survive_refresh_and_conflicting_advances_need_review(self):
        base = 'Original introduction\n\nResults\n\nConclusion\n'
        self.paper('master', base, self.client)
        self.fork('incoming'); self.fork('destination')
        self.paper('incoming', base.replace('Results', 'Source results'))
        row = self.merge()
        correction = {**row['state']['manuscript']['source'], 'body': base.replace('Results', 'Source results').replace('Original introduction', 'Reviewed introduction')}
        row = self.action(row, 'edit_paper', document=correction).json()
        self.paper('destination', base.replace('Conclusion', 'New conclusion'))
        self.assertEqual(self.action(row, 'edit_paper', document=correction).status_code, 409)
        row = self.action(row, 'refresh').json()
        self.assertEqual(row['remaining'], 0)
        self.assertIn('Reviewed introduction', row['state']['manuscript']['source']['body'])
        self.assertIn('New conclusion', row['state']['manuscript']['source']['body'])
        self.paper('incoming', base.replace('Results', 'Source results').replace('Original introduction', 'Advanced introduction'))
        self.assertEqual(self.action(row, 'edit_paper', document=correction).status_code, 409)
        row = self.action(row, 'refresh').json()
        self.assertEqual(row['remaining'], 1)
        conflict = row['conflicts'][0]
        self.assertTrue(conflict['paper_repair'])
        self.assertIn('Advanced introduction', conflict['current'])
        self.assertIn('Reviewed introduction', conflict['incoming'])
        self.assertEqual(self.action(row, 'edit_paper', document=correction).status_code, 409)
        row = self.action(row, 'resolve', conflict_id=conflict['id'], choice='incoming').json()
        self.assertEqual(self.finish(row).status_code, 200)
        self.assertIn('Reviewed introduction', self.archive.head('destination')['state']['manuscript']['source']['body'])

    def test_repair_permissions_and_master_approval_remain_separate(self):
        self.fork('incoming'); self.change('incoming', 'Source')
        row = self.merge(target='master')
        correction = {'title': 'Fixed paper', 'format': 'markdown', 'body': 'Corrected merged paper.'}
        bob = APIClient(); bob.force_login(self.bob)
        self.assertEqual(self.action(row, 'edit_paper', bob, document=correction).status_code, 403)
        self.agent.permissions = {'conflicts': 'disabled'}; self.agent.save()
        self.assertEqual(self.action(row, 'edit_paper', self.bot, document=correction).status_code, 403)
        self.agent.permissions = {'conflicts': 'approval', 'merges': 'allowed'}; self.agent.save()
        changed = self.action(row, 'edit_paper', self.bot, document=correction)
        self.assertEqual(changed.status_code, 200, changed.content)
        row = changed.json(); self.assertTrue(row['review_required'])
        self.assertEqual(self.finish(row, self.bot).status_code, 403)
        row = self.other.get(self.url + row['id'] + '/').json()
        self.assertEqual(self.finish(row).status_code, 403)
        row = self.other.get(self.url + row['id'] + '/').json()
        self.assertEqual(self.finish(row, self.client).status_code, 200)
        normal = self.create(self.client)
        self.assertEqual(self.action(normal, 'edit_paper', self.client, document=correction).status_code, 400)

    def test_paper_repair_keeps_root_evidence_decision_and_blocks_unresolved_choices(self):
        made = self.post(self.client, 'changes/', {'expected_head': self.first['id'], 'note': 'Fixture',
            'command': {'type': 'experiment', 'title': 'Control', 'question': 'Synthetic'}}).json()
        eid = next(iter(made['state']['experiments']))
        self.fork('incoming', self.client); self.fork('destination')
        self.post(self.client, 'changes/', {'branch': 'incoming', 'expected_head': self.archive.head('incoming')['id'],
            'note': 'Remove control', 'command': {'type': 'delete', 'kind': 'experiment', 'id': eid, 'reason': 'Fixture'}})
        row = self.merge(); conflict = row['conflicts'][0]
        correction = {'title': 'Corrected paper', 'format': 'markdown', 'body': 'Evidence reviewed.'}
        self.assertEqual(self.action(row, 'edit_paper', document=correction).status_code, 409)
        row = self.action(row, 'resolve', self.client, conflict_id=conflict['id'], choice='incoming').json()
        decision = row['conflicts'][0]['resolution']
        row = self.action(row, 'edit_paper', document=correction).json()
        self.assertEqual(row['conflicts'][0]['resolution'], decision)
        self.assertEqual(self.finish(row).status_code, 200)
        self.assertTrue(self.archive.head('destination')['state']['experiments'][eid]['deleted'])
