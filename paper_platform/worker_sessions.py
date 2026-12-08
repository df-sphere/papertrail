"""Durable startup-chat selection; each website chat retains its own native session."""
from uuid import UUID, uuid4


def chat_uuid(value):
    return str(UUID(value))


def open_startup_chat(worker):
    args, journal, api = worker.args, worker.journal, worker.api
    state = journal.state
    pending = state.get('pending_startup')
    paper = args.paper_id or state.get('last_startup_paper')
    if pending:
        pending_paper = pending['path'].split('/')[1]
        if ((args.paper_id and args.paper_id != pending_paper) or getattr(args, 'chat_id', None)
                or (args.session_id and args.session_id != pending['body']['session_id'])):
            raise ValueError('A chat creation is awaiting confirmation. Restart with its original paper/session first.')
        paper = pending_paper
    if not paper:
        if getattr(args, 'new_session', False):
            raise ValueError('--new-session needs --paper-id or a previously selected paper.')
        return
    paper = chat_uuid(paper)
    base = f'papers/{paper}/chat/'
    selected = state.setdefault('startup_chats', {}).get(paper)

    def remember(row):
        identity = chat_uuid(row['id'])
        state['startup_chats'][paper] = identity
        state['last_startup_paper'] = paper
        if row.get('session_id'):
            previous = state['sessions'].get(identity)
            if previous and previous != row['session_id']:
                raise ValueError('The saved native session differs from the website. Refusing to replace it.')
            state['sessions'][identity] = row['session_id']
        state.pop('pending_startup', None)
        journal.save()
        session = row.get('session_id') or state['sessions'].get(identity) or 'initializing'
        print(f'Chat {identity}\nAgent session {session}\nPaper: {paper}; branch: {row.get("branch", args.branch)}', flush=True)
        if row.get('archived') or row.get('paused'):
            print('This chat is archived or paused. Resume it in the website to receive requests.', flush=True)

    def reopen(identity):
        row = api.call(base + chat_uuid(identity) + '/')
        if row['service_id'] != worker.service_id or row['paper_id'] != paper:
            raise ValueError('That chat belongs to a different service or paper. Use its original state directory.')
        if row.get('inbox_scope'):
            raise ValueError('Automatic inbox conversations cannot be selected as private startup chats.')
        if args.session_id and row.get('session_id') not in ('', args.session_id):
            raise ValueError('--chat-id and --session-id identify different conversations.')
        remember(row)

    if not pending:
        explicit_chat = getattr(args, 'chat_id', None)
        if explicit_chat:
            reopen(explicit_chat)
            return
        if selected and not args.session_id and not getattr(args, 'new_session', False):
            reopen(selected)  # Never silently create another chat after a failed GET.
            return
        if args.session_id or (state['sessions'] and not state['startup_chats'] and not getattr(args, 'new_session', False)):
            rows = api.call(base + '?archived=1')['items']
            candidates = [row for row in rows if row['service_id'] == worker.service_id and (
                (args.session_id and (row.get('session_id') == args.session_id or
                 (row.get('job') or {}).get('context', {}).get('resume_session') == args.session_id)) or
                (not args.session_id and row['id'] in state['sessions']))]
            if len(candidates) > 1:
                raise ValueError('Several existing chats match. Select one with --chat-id; no new chat was created.')
            if candidates:
                remember(candidates[0])
                return
            if not args.session_id:
                raise ValueError('Saved sessions exist but no startup chat was found. Select --chat-id or --new-session.')
        body = {'service_id': worker.service_id, 'branch': args.branch,
                'session_id': args.session_id or '', 'title': args.title or 'New conversation'}
        pending = {'path': base, 'body': body, 'identity': str(uuid4())}
        state['pending_startup'] = pending
        journal.save()
    # Recover a lost response even if --new-session is omitted on restart. The
    # saved request and idempotency key are authoritative until confirmed.
    created = api.call(pending['path'], pending['body'], identity=pending['identity'])
    remember(created)
