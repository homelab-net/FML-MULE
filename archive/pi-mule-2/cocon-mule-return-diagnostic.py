#!/usr/bin/env python3
"""Bounded native OTS observer and disposable-field diagnostic preparation.

No source injection or live queue consumption. Copies broker publications to
exclusive auto-deleted observer queues and persists only this run's hashes.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time


def module(path):
    spec=importlib.util.spec_from_file_location('field',path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


def native_observer(run):
    import pika
    import xml.etree.ElementTree as ET
    from opentakserver.app import create_app
    app=create_app(cli=True)
    config=app.config
    credentials=pika.PlainCredentials(config['OTS_RABBITMQ_USERNAME'],config['OTS_RABBITMQ_PASSWORD'])
    conn=pika.BlockingConnection(pika.ConnectionParameters(config['OTS_RABBITMQ_SERVER_ADDRESS'],credentials=credentials,heartbeat=30))
    ch=conn.channel();uids=['COCON-FIELD-'+run+'-'+x for x in ('PI1','PI2','BRIDGE','CHARLIE')]
    queues=[];records=0;counts={'ignored':0,'synthetic':0}
    def emit(stage,**kw):
        print('DIAG:'+json.dumps(dict(run=run,stage=stage,wall=time.time(),monotonic=time.monotonic(),**kw)),flush=True)
    def callback(channel,delivery,properties,body):
        nonlocal records
        try:msg=json.loads(body)
        except (ValueError,UnicodeError):counts['ignored']+=1;return
        if msg.get('uid') not in uids:counts['ignored']+=1;return
        raw=msg.get('cot')
        if not raw:
            emit('native-disconnect',transport_uid=msg['uid'],boundary=delivery.exchange);return
        try:evt=ET.fromstring(raw)
        except ET.ParseError:emit('native-malformed',transport_uid=msg['uid'],boundary=delivery.exchange);return
        chat=evt.find('./detail/__chat');remarks=evt.find('./detail/remarks');group=evt.find('./detail/__chat/chatgrp')
        if chat is None or remarks is None or group is None:return
        text=remarks.text or ''
        if not text.startswith('FIELD-'+run+'-'):return
        records+=1;counts['synthetic']+=1
        if records>500:raise ValueError('Synthetic observer budget reached')
        emit('native-ingest' if delivery.exchange=='cot_parser' else 'native-route',
             transport_uid=msg['uid'],id=chat.get('messageId'),sender=group.get('uid0'),
             target=group.get('uid1'),payload_hash=hashlib.sha256(text.encode()).hexdigest())
    try:
        for index,exchange in enumerate(('cot_parser','dms')):
            q='cocon-diag-'+run+'-'+str(index)
            ch.queue_declare(q,exclusive=True,auto_delete=True,arguments={'x-max-length':200,'x-message-ttl':60000})
            queues.append(q)
            for key in (['cot_parser'] if exchange=='cot_parser' else uids):ch.queue_bind(q,exchange,key)
            ch.basic_consume(q,callback,auto_ack=True)
        emit('observer-ready',queues=queues)
        deadline=time.monotonic()+1200
        while time.monotonic()<deadline:conn.process_data_events(time_limit=.5)
    finally:
        if conn.is_open:conn.close()
        emit('observer-closed',counts=counts)


def make_pi(run):
    base=Path('/run/cocon-field')/run
    h=module(Path(__file__).with_name('cocon-mule-field-test.py'))
    h.inventory(base);h.prepare(base,'192.168.8.170','10.253.72.0/30')
    c=base/'client'
    subprocess.run(['openssl','req','-new','-newkey','rsa:2048','-nodes','-keyout',str(c/'key.pem'),
                    '-out',str(base/'PI2.csr'),'-subj','/CN=cocon_field_'+run+'_pi2'],check=True,capture_output=True)
    (c/'key.pem').chmod(0o600)
    print('CSR_BEGIN');print((base/'PI2.csr').read_text());print('CSR_END')


def start_bridge(run):
    base=Path('/opt/cocon-server/.runtime/field-test')/run
    f=json.loads((base/'fixture.json').read_text());b=base/'bridge-client'
    if b.exists():raise ValueError('Never overwrite a fixture client')
    b.mkdir(mode=0o700);root=b/'root'
    for name in ('usr','etc','proc','dev','run','tmp','app','data'):(root/name).mkdir(parents=True,exist_ok=True)
    (root/'lib').symlink_to('usr/lib');(root/'bin').symlink_to('usr/bin')
    c=b/'client';c.mkdir(mode=0o755);(b/'data').mkdir(mode=0o700);os.chown(b/'data',61423,61423)
    for name in ('key.pem','cert.pem','ca.pem'):shutil.copyfile(base/'BRIDGE'/name,c/name)
    allowed=['COCON-FIELD-'+run+'-'+x for x in ('PI1','PI2','BRIDGE','CHARLIE','UNKNOWN')]
    cfg={'run':run,'label':'BRIDGE','uid':allowed[2],'allowed':allowed,'bench':'192.168.8.170',
         'fluxer':{'channel':f['channel_id'],'author':f['fluxer_user']['user']['id'], 'bot_token':f['bot']['token']}}
    # Native SSO may report the user ID as user.id or user_id; inspect locally.
    (c/'config.json').write_text(json.dumps(cfg));(c/'config.json').chmod(0o600)
    shutil.copyfile(Path(__file__).with_name('cocon-mule-field-test.py'),c/'runner.py')
    manifest={'run':run,'unit':'cocon-field-bridge-'+run,'uid':61423,'allowed':allowed,'phase':'network-prepared'}
    h=module(Path(__file__).with_name('cocon-mule-field-test.py'));h.save(b/'manifest.json',manifest)
    table='cb'+run
    nft=f'''table inet {table} {{ chain output {{ type filter hook output priority -400; policy accept;
      meta skuid 61423 ip daddr 192.168.8.170 tcp dport 8089 counter accept
      meta skuid 61423 ip daddr <n150-tailscale-ip> tcp dport 443 counter accept
      meta skuid 61423 counter drop
    }} }}'''
    h.call('nft','--check','-f','-',stdin=nft);h.call('nft','-f','-',stdin=nft)
    h.start(b)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['observer','pi','bridge']);p.add_argument('run');a=p.parse_args()
    if not re.fullmatch('[0-9a-f]{8}',a.run):raise ValueError('Exact run ID required')
    os.umask(0o077)
    if a.action=='observer':native_observer(a.run)
    elif a.action=='pi':make_pi(a.run)
    else:start_bridge(a.run)
