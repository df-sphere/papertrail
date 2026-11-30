"""Saved competing content submissions and owner-reviewed, append-only resolution."""
import copy
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from .archive import ArchiveError, Conflict, ancestors, canonical, fingerprint, immutable_write, text_value, timestamp, uid
from .branch_policy import branch_creator, can_edit_branch, owner_id, require_compatible_head
from .models import ContentConflict

MISSING = object()


def review_url(review):
    """Same-origin human link; authorization is still required at its destination."""
    return '/?' + urlencode({'paper': str(review.paper_id), 'conflict': str(review.pk)})


class PendingConflict(Conflict):
    def __init__(self, review):
        self.review_id = str(review.pk)
        self.review_url = review_url(review)
        super().__init__('The branch changed while you were editing. Your submission and files are saved for conflict review.')


def signature(branch, expected, actor, note, command):
    return fingerprint(canonical({'branch': branch, 'base': expected, 'actor': actor['id'], 'note': note, 'command': command}))


def submission_base(archive, records, head, expected, actor, note, request_id, command):
    """Called under the publication lock. Return base plus whether review is needed."""
    if archive.database_discussions:
        previous = ContentConflict.objects.filter(paper_id=archive.paper_id, request_id=uid(request_id)).first()
        if previous:
            if previous.request_hash != signature(head['branch'], expected, actor, note, command):
                raise Conflict('Request identifier reused for a different submission.')
            raise PendingConflict(previous)
    try:
        require_compatible_head(records, head, expected)
        return head, False
    except Conflict:
        if not archive.database_discussions or not isinstance(expected, str) or expected not in ancestors(records, head['id']):
            raise
        base = next(r for r in records if r['id'] == expected)
        if base['branch'].startswith('review/'):
            raise ArchiveError('Start editing from an official content revision.')
        return base, True


def retain(archive, records, head, base, state, actor, note, request_id, command):
    from .merging import validate_state
    state = copy.deepcopy(state)
    state['threads'] = {}
    validate_state(state)
    for artifact in state['artifacts'].values():
        archive.artifact(artifact['sha256'], artifact['size'])
    creator = actor if head['branch'] == 'master' else branch_creator(records, head['branch'])
    review = ContentConflict.objects.create(
        paper_id=archive.paper_id, branch=head['branch'], owner_id=owner_id(creator) or actor['id'],
        base_commit=base['id'], target_commit=head['id'], incoming_actor=dict(actor), incoming_state=state,
        note=text_value(note, 1000), request_id=uid(request_id),
        request_hash=signature(head['branch'], base['id'], actor, note, command),
        audit=[{'action': 'submitted', 'actor': dict(actor), 'at': timestamp(), 'target_commit': head['id']}])
    raise PendingConflict(review)


def normalized(state):
    value = copy.deepcopy(state)
    value['threads'] = {}
    manuscript = value.get('manuscript')
    if manuscript:
        value['manuscript'] = ({'source': manuscript['source']} if manuscript.get('source')
                               else {'retained_pdf': manuscript})
    return value


def evidence_units(evidence):
    """Keep each figure/generated table coupled to its reproduction inputs."""
    if not isinstance(evidence, dict): return {}
    recipes = evidence.get('reproductions', {})
    units = {}
    for section in evidence.get('subsections', []):
        for item in section.get('charts', []) + section.get('tables', []):
            recipe = item.get('reproduction_id')
            if recipe:
                units[item['id']] = [item.get('figure', {k:item.get(k) for k in ('columns','rows','source')}),
                                     recipe, recipes.get(recipe)]
    return units


def plan(base, current, incoming, resolutions=None, *, review_deletions=False):
    """Three-way fields, stable-ID evidence lists and Git text conflict regions."""
    resolutions = resolutions or {}
    conflicts = []

    def choose(path, b, t, s, kind='value', occurrence=0):
        values = [None if v is MISSING else v for v in (b, t, s)]
        missing = [v is MISSING for v in (b, t, s)]
        key = fingerprint(canonical([path, values, missing, occurrence]))
        custom = kind == 'text' or (isinstance(t, str) and isinstance(s, str) and path[-1] in
                    ('title', 'description', 'question', 'summary', 'conclusions', 'body', 'content', 'explanation', 'owner'))
        decision = resolutions.get(key)
        conflicts.append({'id': key, 'path': path, 'kind': kind, 'base': values[0], 'current': values[1],
                          'incoming': values[2], 'missing': dict(zip(('base', 'current', 'incoming'), missing)),
                          'allow_custom': custom, 'root_required': kind == 'deletion', 'resolution': decision})
        if decision is None:
            return copy.deepcopy(t) if t is not MISSING else MISSING
        selection = decision.get('choice')
        if selection == 'current':
            return copy.deepcopy(t) if t is not MISSING else MISSING
        if selection == 'incoming':
            return copy.deepcopy(s) if s is not MISSING else MISSING
        if selection == 'custom' and custom:
            value = decision.get('value')
            if not isinstance(value, str) or len(value) > 200000 or '\x00' in value:
                raise ArchiveError('Combined text must contain at most 200,000 characters.')
            return value
        raise ArchiveError('Choose the current version, incoming version or supported combined text.')

    def merge_text(path, b, t, s):
        # A fresh marker width keeps literal marker-like text unambiguous.
        width = max(15, max((len(line) for v in (b,t,s) for line in v.splitlines()
                             if line.startswith(('<','>','|','='))), default=0) + 1)
        with tempfile.TemporaryDirectory(prefix='paper-content-merge-') as directory:
            files = [Path(directory)/name for name in ('current','base','incoming')]
            for file, value in zip(files, (t,b,s)):
                file.write_text(value, encoding='utf-8')
            result = subprocess.run(['git','merge-file','--diff3','--stdout',f'--marker-size={width}',
                                     '-L','CURRENT','-L','BASE','-L','INCOMING','--',*(str(p) for p in files)],
                                    capture_output=True, timeout=15)
        if result.returncode < 0 or result.returncode > 127:
            raise ArchiveError('Could not compare the manuscript text. The saved drafts are retained.')
        lines = result.stdout.decode('utf-8').splitlines(keepends=True)
        markers = ['<'*width+' CURRENT', '|'*width+' BASE', '='*width, '>'*width+' INCOMING']
        output, chunks, active, number = [], [[],[],[]], None, 0
        for line in lines:
            label = line.rstrip('\r\n')
            if label == markers[0]:
                active = 0; chunks = [[],[],[]]
            elif active is not None and label == markers[1]: active = 1
            elif active is not None and label == markers[2]: active = 2
            elif active is not None and label == markers[3]:
                number += 1
                output.append(choose(path+['region '+str(number)], ''.join(chunks[1]), ''.join(chunks[0]), ''.join(chunks[2]), 'text', number))
                active = None
            elif active is None: output.append(line)
            else: chunks[active].append(line)
        if active is not None:
            raise ArchiveError('Incomplete manuscript comparison.')
        return ''.join(output)

    def visit(path, b, t, s):
        if (review_deletions and len(path) == 2 and path[0] == 'experiments' and t != s
                and any(isinstance(v, dict) and v.get('deleted') for v in (b, t, s))):
            return choose(path, b, t, s, 'deletion')
        if t == s: return copy.deepcopy(t) if t is not MISSING else MISSING
        # Even a wholly unchanged destination can receive a protected deletion.
        # Descend through these containers before accepting a one-sided change.
        protected_container = review_deletions and path in ([], ['experiments'])
        if not protected_container and t == b: return copy.deepcopy(s) if s is not MISSING else MISSING
        if not protected_container and s == b: return copy.deepcopy(t) if t is not MISSING else MISSING
        if (len(path)==2 and path[0]=='tabs' and isinstance(t,dict) and isinstance(s,dict)
                and bool(t.get('removed')) != bool(s.get('removed'))):
            return choose(path,b,t,s,'section-removal')
        if t is MISSING or s is MISSING:
            return choose(path,b,t,s,'removal')
        if path and path[-1]=='paper_link':
            return choose(path,b,t,s,'paper-link')
        if path and path[-1] == 'actor':
            return copy.deepcopy(t)
        if path == ['artifacts']:
            # Keys identify immutable bytes. Different build provenance for the
            # same PDF is not a user-content conflict; source is compared above
            # and the selected manuscript gets fresh build metadata on completion.
            return {**copy.deepcopy(s), **copy.deepcopy(t)}
        if len(path)==3 and path[0]=='experiments' and path[-1]=='evidence':
            bu,tu,su = [evidence_units(v) for v in (b,t,s)]
            if any(tu.get(key)!=bu.get(key) and su.get(key)!=bu.get(key) and tu.get(key)!=su.get(key)
                   for key in set(bu)|set(tu)|set(su)):
                return choose(path,b,t,s,'evidence')
        if path == ['manuscript','source','body'] and all(isinstance(v,str) for v in (b,t,s)):
            return merge_text(path,b,t,s)
        if path == ['manuscript'] and any(v is None or 'retained_pdf' in v for v in (t,s)):
            return choose(path,b,t,s,'manuscript')
        if isinstance(t,dict) and isinstance(s,dict) and (isinstance(b,dict) or b is MISSING):
            if len(path)==2 and path[0]=='experiments' and bool(t.get('deleted')) != bool(s.get('deleted')):
                return choose(path,b,t,s,'removal')
            original = b if isinstance(b,dict) else {}
            merged = {}
            for key in sorted(set(original)|set(t)|set(s)):
                value = visit(path+[key],original.get(key,MISSING),t.get(key,MISSING),s.get(key,MISSING))
                if value is not MISSING: merged[key] = value
            return merged
        if all(isinstance(v,list) for v in (b,t,s)) and path and path[-1] in ('subsections','charts','tables','scripts'):
            identity = 'name' if path[-1]=='scripts' else 'id'
            if all(isinstance(item,dict) and identity in item for v in (b,t,s) for item in v):
                maps = [{item[identity]:item for item in v} for v in (b,t,s)]
                merged = visit(path+['items'],*maps)
                base_order, current_order, incoming_order = [[item[identity] for item in v] for v in (b,t,s)]
                common = set(base_order)&set(current_order)&set(incoming_order)
                bo,co,so = [[key for key in order if key in common] for order in (base_order,current_order,incoming_order)]
                if co!=bo and so!=bo and co!=so:
                    order = choose(path+['order'],base_order,current_order,incoming_order,'order')
                else: order = incoming_order if co==bo and so!=bo else current_order
                order = list(order)
                # Insert independent additions beside their surviving neighbors,
                # rather than moving all additions from the other draft to the end.
                for candidate in (current_order, incoming_order):
                    for index, key in enumerate(candidate):
                        if key not in order:
                            following = next((item for item in candidate[index+1:] if item in order), None)
                            order.insert(order.index(following) if following is not None else len(order), key)
                return [merged[key] for key in order if key in merged]
        return choose(path,b,t,s)

    merged = visit([], normalized(base), normalized(current), normalized(incoming))
    return merged, conflicts


def get_review(archive, identity):
    review = ContentConflict.objects.filter(pk=uid(str(identity)),paper_id=archive.paper_id).first()
    if not review:
        raise ArchiveError('Conflict review does not exist in this paper.')
    return review


def can_resolve(archive, records, review, actor):
    from .auth import delegated
    return ((actor.get('kind')=='human' or delegated(actor, 'conflicts')) and getattr(actor,'content_editor',True)
            and owner_id(actor)==review.owner_id and can_edit_branch(records,review.branch,actor))


def describe(archive, review, actor, detail=True, records=None):
    records = archive.records() if records is None else records
    by_id = {r['id']:r for r in records}
    current = by_id[review.target_commit]
    result = {'id':str(review.pk),'paper_id':str(review.paper_id),'review_url':review_url(review),
              'branch':review.branch,'base_commit':review.base_commit,
              'target_commit':review.target_commit,'incoming_actor':review.incoming_actor,'current_actor':current['actor'],
              'note':review.note,'revision':review.revision,'status':review.status,'result_commit':review.result_commit,
              'created_at':review.created_at.isoformat(),'updated_at':review.updated_at.isoformat(),
              'stale':review.status=='pending' and archive.head(review.branch,records)['id']!=review.target_commit,
              'can_resolve':can_resolve(archive,records,review,actor)}
    if detail:
        state, conflicts = plan(by_id[review.base_commit]['state'],current['state'],review.incoming_state,review.resolutions)
        result.update(conflicts=conflicts,remaining=sum(c['resolution'] is None for c in conflicts),state=state,audit=review.audit,
                      incoming_files=[{**a, 'name': file_name(review.incoming_state, key)} for key,a in review.incoming_state['artifacts'].items()
                                      if key not in by_id[review.base_commit]['state']['artifacts']])
    return result


def file_name(state, digest):
    """Use a validated evidence filename rather than its storage fingerprint."""
    def find(value):
        if isinstance(value, dict):
            if value.get('sha256') == digest and isinstance(value.get('name'), str):
                return value['name']
            for child in value.values():
                result = find(child)
                if result: return result
        elif isinstance(value, list):
            for child in value:
                result = find(child)
                if result: return result
    return find(state.get('experiments', {})) or 'paper.pdf'


def assembled(archive, state, base_commit):
    """Recompile selected source and validate every retained experiment/file reference."""
    from .editing import document, render_pdf
    from .merging import validate_state
    state = copy.deepcopy(state)
    manuscript = state.get('manuscript')
    pdf = None
    if manuscript and 'source' in manuscript:
        source = document(manuscript['source'])
        pdf = render_pdf(source,state['synthetic'])
        digest = fingerprint(pdf)
        artifact = {'sha256':digest,'size':len(pdf),'name':'paper.pdf','media_type':'application/pdf',
                    'source':source,'source_sha256':fingerprint(canonical(source)),'renderer':'papertext-v1'}
        if source['format']=='latex':
            from .latex import compile_latex
            artifact.update(renderer='latex-v1',build={**compile_latex(source['title'],source['body'])[1],
                            'base_revision':base_commit,'pdf_sha256':digest})
        state['manuscript'] = artifact
        state['artifacts'][digest] = artifact
    elif manuscript:
        state['manuscript'] = manuscript['retained_pdf']
        pdf = archive.artifact(state['manuscript']['sha256'],state['manuscript']['size'])
    validate_state(state)
    for key, artifact in state['artifacts'].items():
        if pdf is None or key != fingerprint(pdf): archive.artifact(key,artifact['size'])
    return state, pdf


def update(archive, identity, actor, body, request_id):
    from .branch_policy import BranchPermissionDenied
    action = body.get('action')
    request_id = uid(request_id)
    with archive.lock():
        records = archive.records()
        review = get_review(archive,identity)
        if not can_resolve(archive,records,review,actor):
            raise BranchPermissionDenied('Only the human branch owner can resolve this submission.')
        digest = fingerprint(canonical({'actor':actor['id'],'body':body}))
        retry = next((a for a in review.audit if a.get('request_id')==request_id),None)
        if retry:
            if retry['request_hash']!=digest: raise Conflict('Request identifier reused for another review action.')
            return describe(archive,review,actor,records=records), next((r for r in records if r['id']==review.result_commit),None)
        # An accepted file commit survives an interrupted database status update.
        completed = next((r for r in records if r.get('collision',{}).get('review_id')==str(review.pk)),None)
        if completed:
            saved_hash = completed['collision']['completion_request_hash']
            if completed['request_id']==request_id and saved_hash!=digest:
                raise Conflict('Request identifier reused for another review action.')
            if review.status!='resolved':
                review.audit=[*review.audit,{'action':'complete','actor':completed['actor'],'at':completed['created_at'],
                    'request_id':completed['request_id'],'request_hash':saved_hash,'recovered':True}]
                review.revision+=1
                review.status='resolved';review.result_commit=completed['id'];review.save()
            return describe(archive,review,actor,records=records),completed
        if review.status!='pending': raise Conflict('This conflict review is already closed.')
        if type(body.get('expected_revision')) is not int or body['expected_revision']!=review.revision:
            raise Conflict('The review changed in another window. Reload it before choosing.')
        latest = archive.head(review.branch,records)
        if action=='refresh':
            review.target_commit=latest['id'];review.resolutions={}
        elif action=='discard': review.status='discarded'
        else:
            if latest['id']!=review.target_commit:
                raise Conflict('The branch changed again. Refresh the comparison before continuing.')
            detail=describe(archive,review,actor,records=records)
            if action=='resolve':
                item=next((c for c in detail['conflicts'] if c['id']==body.get('conflict_id')),None)
                if not item: raise ArchiveError('Conflict is not part of this comparison.')
                review.resolutions={**review.resolutions,item['id']:{'choice':body.get('choice'),'value':body.get('value'),
                    'actor':dict(actor),'at':timestamp()}}
                describe(archive,review,actor,records=records) # Validate the selection before saving it.
            elif action=='complete':
                if detail['remaining']: raise Conflict('Resolve every conflict before publishing.')
                if body.get('confirmed') is not True: raise ArchiveError('Confirm the reviewed result before publishing.')
                note=text_value(body.get('note'),1000)
                state,pdf=assembled(archive,detail['state'],review.target_commit)
                if pdf: immutable_write(archive.path/'artifacts'/fingerprint(pdf),pdf)
                command={'type':'resolve_content_conflict','review_id':str(review.pk),'revision':review.revision}
                completed=archive.append(records,review.branch,[latest['id']],state,actor,note,request_id,command,
                    collision={'review_id':str(review.pk),'base_commit':review.base_commit,'incoming_actor':review.incoming_actor,
                               'reviewed_by':dict(actor),'resolutions':review.resolutions,'completion_request_hash':digest})
                review.status='resolved';review.result_commit=completed['id'];records=[*records,completed]
            else: raise ArchiveError('Unsupported conflict review action.')
        review.audit=[*review.audit,{'action':action,'actor':dict(actor),'at':timestamp(),'request_id':request_id,
                      'request_hash':digest,'details':body}]
        review.revision+=1;review.save()
        return describe(archive,review,actor,records=records),completed
