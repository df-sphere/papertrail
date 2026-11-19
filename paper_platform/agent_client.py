"""Small standard-library client. PAPER_API_TOKEN is never written to stdout."""
import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlparse, urlencode
from urllib.request import Request, urlopen
from uuid import uuid4


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',default=os.environ.get('PAPER_API_URL','http://127.0.0.1:8765'))
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('papers')
    get=sub.add_parser('get');get.add_argument('paper');get.add_argument('--commit');get.add_argument('--branch',default='master')
    feed=sub.add_parser('activity');feed.add_argument('paper');feed.add_argument('--after',type=int,default=0)
    compare=sub.add_parser('diff');compare.add_argument('paper');compare.add_argument('from_commit');compare.add_argument('to_commit')
    change=sub.add_parser('change');change.add_argument('paper');change.add_argument('envelope',type=Path,help='JSON file containing expected_head, note, command');change.add_argument('--request-id',required=True,help='UUID retained across retries')
    export=sub.add_parser('export');export.add_argument('paper');export.add_argument('output',type=Path)
    for name in ('branches','merges'):
        sub.add_parser(name).add_argument('paper')
    review=sub.add_parser('review');review.add_argument('paper');review.add_argument('proposal')
    for name in ('fork','propose','review-change','edit'):
        action=sub.add_parser(name);action.add_argument('paper')
        if name=='review-change':action.add_argument('proposal')
        action.add_argument('envelope',type=Path);action.add_argument('--request-id',required=True)
    args=parser.parse_args()
    parsed=urlparse(args.url)
    if parsed.scheme!='https' and not (parsed.scheme=='http' and parsed.hostname in ('127.0.0.1','localhost')):
        parser.error('Use HTTPS, except for a loopback local preview')
    token=os.environ.get('PAPER_API_TOKEN')
    if not token: parser.error('Set PAPER_API_TOKEN to your scoped agent token')
    from uuid import UUID
    if hasattr(args,'paper'):
        try: args.paper=str(UUID(args.paper))
        except ValueError: parser.error('Invalid paper UUID')
    path='papers/' if args.action=='papers' else f'papers/{args.paper}/'
    body=None;headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
    if args.action=='get':
        query={'branch':args.branch}
        if args.commit:
            import re
            if not re.fullmatch('[a-f0-9]{64}',args.commit): parser.error('Invalid commit identifier')
            query['commit']=args.commit
        path+='?'+urlencode(query)
    if args.action=='activity':path+='history/?after='+str(args.after)
    if args.action=='diff':path+='compare/?'+urlencode({'from':args.from_commit,'to':args.to_commit})
    if args.action=='change':
        path+='changes/';body=args.envelope.read_bytes();headers['Idempotency-Key']=str(UUID(args.request_id))
    if args.action=='export':path+='export/'
    if args.action in ('branches','merges'):path+=args.action+'/'
    if args.action in ('review','review-change'):path+='merges/'+str(UUID(args.proposal))+'/'
    if args.action in ('fork','propose','review-change','edit'):
        if args.action!='review-change':path+=({'fork':'branches','propose':'merges','edit':'edit'}[args.action])+'/'
        body=args.envelope.read_bytes();headers['Idempotency-Key']=str(UUID(args.request_id))
    try:
        with urlopen(Request(args.url.rstrip('/')+'/api/'+path,data=body,headers=headers),timeout=60) as response:data=response.read()
    except HTTPError as error:
        parser.exit(1,f'HTTP {error.code}: {error.read().decode()}\n')
    if args.action=='export':
        # Never replace an existing local export by accident.
        with args.output.open('xb') as stream:stream.write(data)
        print(f'Export saved to {args.output}')
    else: print(json.dumps(json.loads(data),indent=2))


if __name__=='__main__':main()
