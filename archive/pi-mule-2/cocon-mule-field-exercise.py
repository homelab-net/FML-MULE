#!/usr/bin/env python3
"""Scoped synthetic workload and credential-free receipt collection."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import time


def exercise(base, case, count, label):
    if label not in ('PI1','PI2') or not 1<=count<=10 or not case.replace('-','').isalnum():
        raise ValueError('Synthetic case bounds')
    if str(base).startswith('/opt/cocon-server/'):
        f=json.loads((base/'fixture.json').read_text())
        s=importlib.util.spec_from_file_location('api','/opt/cocon-server/scripts/cocon-mule-field-api.py')
        api=importlib.util.module_from_spec(s);s.loader.exec_module(api)
        for index in range(count):
            text='FIELD-'+f['run']+'-'+label+'-'+case+'-'+secrets.token_hex(12)
            wall=time.time()
            status,r=api.request('POST','/channels/'+f['channel_id']+'/messages',f['fluxer_user']['token'],{'content':text})
            rec={'stage':'chat-sent','case':case,'label':label,'wall':wall,'status':status,
                 'payload_hash':hashlib.sha256(text.encode()).hexdigest()}
            if status<400:rec['id']='fx-'+r['id']
            else:rec['error']=(r or {}).get('code')
            with (base/'chat-sends.jsonl').open('a') as stream:stream.write(json.dumps(rec)+'\n')
            time.sleep(.7)
        print(json.dumps({'case':case,'chat_attempts':count,'label':label}))
    else:
        cfg=json.loads((base/'client/config.json').read_text())
        for index in range(count):
            ident=case+'-'+label+'-'+str(index)+'-'+secrets.token_hex(4)
            p=base/'data/command.json'
            temp=p.with_suffix('.tmp')
            temp.write_text(json.dumps({'id':ident,'case':case,'target':'COCON-FIELD-'+cfg['run']+'-BRIDGE'}))
            temp.chmod(0o644);temp.replace(p)
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                rows=[json.loads(x) for x in (base/'data/receipts.jsonl').read_text().splitlines()]
                if any(x.get('id')==ident and x['stage']=='sent' for x in rows):break
                time.sleep(.1)
            else:
                raise RuntimeError('Endpoint did not confirm command before the deadline')
            time.sleep(.4)
        print(json.dumps({'case':case,'endpoint_commands':count,'label':label}))


def collect(base):
    result={}
    for label,path in [('BRIDGE',base/'bridge-client/data/receipts.jsonl')]:
        if path.exists():result[label]=[json.loads(x) for x in path.read_text().splitlines()]
    if (base/'fixture.json').exists():
        f=json.loads((base/'fixture.json').read_text())
        s=importlib.util.spec_from_file_location('api','/opt/cocon-server/scripts/cocon-mule-field-api.py')
        api=importlib.util.module_from_spec(s);s.loader.exec_module(api)
        result['chat_sends']=[json.loads(x) for x in (base/'chat-sends.jsonl').read_text().splitlines()]
        received=[];before=None
        for page in range(5):
            url='/channels/'+f['channel_id']+'/messages?limit=100'+('&before='+before if before else '')
            rows=api.call('GET',url,f['fluxer_user']['token'])
            for row in rows:
                text=row.get('content','').removeprefix('UNVERIFIED ORIGIN \u2014 TEST ONLY ')
                if not text.startswith('FIELD-'+f['run']+'-'):continue
                received.append({'id':row['id'],'author':'bot' if row['author']['id']==f['bot']['user_id'] else 'user',
                                 'payload_hash':hashlib.sha256(text.encode()).hexdigest(),
                                 'timestamp':row.get('timestamp'),'collected_wall':time.time()})
            if len(rows)<100:break
            before=rows[-1]['id']
        result['chat_native_receipts']=received
    else:
        result['endpoint']=[json.loads(x) for x in (base/'data/receipts.jsonl').read_text().splitlines()]
        result['state']=json.loads((base/'data/state.json').read_text())
        if (base/'fault-observer.json').exists():result['fault']=json.loads((base/'fault-observer.json').read_text())
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['exercise','collect']);p.add_argument('base',type=Path)
    p.add_argument('--case',default='initial');p.add_argument('--count',type=int,default=10);p.add_argument('--label',default='PI1')
    a=p.parse_args();os.umask(0o077)
    if a.action=='exercise':exercise(a.base,a.case,a.count,a.label)
    else:
        import base64,zlib
        import textwrap
        print('BEGIN_FIELD_RECEIPTS');print('\n'.join(textwrap.wrap(base64.b64encode(zlib.compress(json.dumps(collect(a.base)).encode())).decode(),64)));print('END_FIELD_RECEIPTS')
