#!/usr/bin/env python3
"""Owned, temporary routed-IP field screening; no production bridge activation.

Gateway/RF/origin qualification requires actual Mule interfaces independently.
No shell command strings, broad cleanup, persistent units or signer key copies.
"""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import pwd
import grp
import secrets
import shutil
import socket
import ssl
import subprocess
import time
import xml.etree.ElementTree as ET


def call(*args, check=True, stdin=None, cwd=None):
    p = subprocess.run(args, input=stdin, text=True, capture_output=True,
                       timeout=45, cwd=cwd)
    if check and p.returncode:
        raise RuntimeError(f'{args[0]} exit {p.returncode}: {p.stderr[-1200:]}')
    return p.stdout


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2))
    tmp.chmod(0o600)
    tmp.replace(path)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def uid_processes(uid):
    owned=[]
    for status in Path('/proc').glob('[0-9]*/status'):
        try:
            if any(line.startswith('Uid:') and str(uid) in line.split()[1:]
                   for line in status.read_text().splitlines()):owned.append(int(status.parent.name))
        except (FileNotFoundError,ProcessLookupError):pass
    return owned


def snapshot(home):
    routes = json.loads(call('ip', '-j', 'route', 'show', 'table', 'all'))
    links = json.loads(call('ip', '-j', 'addr'))
    for link in links:
        for address in link.get('addr_info', []):
            for key in ('valid_life_time', 'preferred_life_time'):
                address.pop(key, None)
    containers = call('runuser', '-u', 'mule_admin', '--', 'podman', 'ps', '-q',
                      cwd=home).split()
    source = home / 'mule-prototype/source'
    sysctls = {str(p.relative_to('/proc/sys/net/ipv4')): p.read_text().strip()
               for p in Path('/proc/sys/net/ipv4/conf').glob('*/*') if p.is_file()}
    return {'routes': routes, 'links': links, 'container_ids': sorted(containers),
            'forwarding': Path('/proc/sys/net/ipv4/ip_forward').read_text().strip(),
            'ipv6_forwarding': Path('/proc/sys/net/ipv6/conf/all/forwarding').read_text().strip(),
            'ipv4_sysctls': sysctls,
            'nft': json.loads(call('nft', '-j', 'list', 'ruleset')),
            'source_sha': call('git', '-C', str(source), 'rev-parse', 'HEAD').strip(),
            'source_dirty': call('git', '-C', str(source), 'status', '--porcelain'),
            'source_diff_hash': hashlib.sha256(call('git', '-C', str(source), 'diff').encode()).hexdigest(),
            'namespaces': call('ip', 'netns', 'list').splitlines()}


def inventory(base):
    home = Path('/home/mule_admin')
    base.mkdir(parents=True, exist_ok=False, mode=0o700)
    state = snapshot(home)
    state['listeners'] = call('ss', '-H', '-lntup')
    state['gateway_processes'] = [line for line in call('ps', '-eo', 'pid,comm,args').splitlines()
                                  if any(s in line for s in ('rf-eud-mixed-session', 'forward-rf-eud', 'MissionTrust'))]
    state['radio_devices'] = [str(p) for p in Path('/dev/serial/by-id').glob('*')]
    state['helper_hashes'] = {name: hashlib.sha256((home/'mule-prototype'/name).read_bytes()).hexdigest()
                              for name in ('rf-eud-mixed-session.py', 'forward-rf-eud.py')}
    state['memory'] = Path('/proc/meminfo').read_text()
    save(base/'before.json', state)
    print(json.dumps({'source_sha': state['source_sha'], 'source_clean': not state['source_dirty'],
                      'containers': len(state['container_ids']), 'forwarding': state['forwarding'],
                      'gateway_process_count': len(state['gateway_processes']),
                      'radio_device_count': len(state['radio_devices'])}))


def prepare(base, bench, subnet):
    before = json.loads((base/'before.json').read_text())
    if before['forwarding'] != '0' or any(v!='0' for k,v in before['ipv4_sysctls'].items()
                                        if k.endswith('/forwarding')):
        raise ValueError('This fixture requires originally disabled IPv4 host/interface forwarding')
    net = ipaddress.ip_network(subnet)
    if net.prefixlen != 30 or not net.is_private:
        raise ValueError('Unused private /30 required')
    for route in before['routes']:
        dst = route.get('dst')
        if dst and dst != 'default' and net.overlaps(ipaddress.ip_network(dst, strict=False)):
            raise ValueError('Test subnet overlaps existing host route')
    run = base.name
    if len(run) != 8 or any(c not in '0123456789abcdef' for c in run):
        raise ValueError('Eight hexadecimal run ID required')
    uid = 61423
    try:
        pwd.getpwuid(uid)
        raise ValueError('Fixture numeric UID already belongs to an account')
    except KeyError:
        pass
    for status in Path('/proc').glob('[0-9]*/status'):
        try:
            if any(line.startswith('Uid:') and str(uid) in line.split()[1:]
                   for line in status.read_text().splitlines()):
                raise ValueError('Fixture UID already owns processes')
        except (FileNotFoundError, ProcessLookupError):
            pass
    if snapshot(Path('/home/mule_admin')) != {k:v for k,v in before.items()
                                              if k not in ('listeners','gateway_processes','radio_devices','helper_hashes','memory')}:
        raise ValueError('Host state changed since inventory; refresh before mutation')
    route = json.loads(call('ip', '-j', 'route', 'get', bench))[0]
    if route['dev'] != 'eth0':
        raise ValueError('Inspected lab fixture requires eth0 uplink')
    m = {'run': run, 'namespace': 'cf'+run, 'veth': 'cv'+run,
         'table': 'cf'+run, 'unit': 'cocon-field-'+run, 'uid': uid,
         'bench': str(ipaddress.ip_address(bench)), 'gateway': str(net[1]),
         'client': str(net[2]), 'subnet': subnet, 'phase': 'planned',
         'created': [], 'startup_max': 60, 'window': 30, 'count': 10,
         'budget': {'memory_bytes': 134217728, 'tasks': 12, 'cpu_percent': 25,
                    'receipt_limit': 500, 'runtime_seconds': 1800}}
    save(base/'manifest.json', m)
    root = base/'root'
    for d in ('usr', 'etc', 'proc', 'dev', 'run', 'tmp', 'app'):
        (root/d).mkdir(parents=True, exist_ok=True)
    (root/'lib').symlink_to('usr/lib')
    (root/'bin').symlink_to('usr/bin')
    client = base/'client'
    client.mkdir(mode=0o755)
    shutil.copyfile(__file__, client/'runner.py')
    (client/'runner.py').chmod(0o444)
    data = base/'data'
    data.mkdir(mode=0o700)
    os.chown(data,uid,uid)

    def mutate(tag, *args, stdin=None):
        m['created'].append({'kind': tag, 'status': 'planned'})
        save(base/'manifest.json', m)
        call(*args, stdin=stdin)
        m['created'][-1]['status'] = 'created'
        save(base/'manifest.json', m)

    mutate('namespace', 'ip', 'netns', 'add', m['namespace'])
    mutate('veth', 'ip', 'link', 'add', m['veth'], 'type', 'veth', 'peer', 'name', 'eud0')
    call('ip', 'link', 'set', 'eud0', 'netns', m['namespace'])
    # A host network manager may clear addresses on a newly discovered veth.
    # Only our disposable link is unmanaged; no physical profile is changed.
    if shutil.which('nmcli'):
        mutate('temporary-link-unmanaged', 'nmcli', 'device', 'set', m['veth'], 'managed', 'no')
    call('ip', 'addr', 'add', m['gateway']+'/30', 'dev', m['veth'])
    call('ip', 'link', 'set', m['veth'], 'up')
    call('ip', '-n', m['namespace'], 'addr', 'add', m['client']+'/30', 'dev', 'eud0')
    call('ip', '-n', m['namespace'], 'link', 'set', 'eud0', 'up')
    call('ip', '-n', m['namespace'], 'link', 'set', 'lo', 'up')
    call('ip', '-n', m['namespace'], 'route', 'add', 'default', 'via', m['gateway'])
    # Forwarding was globally disabled; this owned default-drop guard preserves
    # denial for every non-fixture forwarding path before enabling IPv4 routing.
    t, v, b, c = m['table'], m['veth'], m['bench'], m['client']
    rules = f'''table inet {t} {{
 chain input_guard {{ type filter hook input priority -350; policy accept;
  iifname "{v}" counter drop
 }}
 chain forward_guard {{ type filter hook forward priority -350; policy accept;
  iifname "{v}" oifname "eth0" ip saddr {c} ip daddr {b} tcp dport 8089 counter accept
  iifname "eth0" oifname "{v}" ip saddr {b} ip daddr {c} tcp sport 8089 ct state established counter accept
  meta nfproto ipv4 counter drop
  iifname "{v}" counter drop
  oifname "{v}" counter drop
 }}
 chain postroute {{ type nat hook postrouting priority srcnat; policy accept;
  oifname "eth0" ip saddr {c} ip daddr {b} tcp dport 8089 masquerade
 }}
}}'''
    call('nft', '--check', '-f', '-', stdin=rules)
    mutate('table', 'nft', '-f', '-', stdin=rules)
    mutate('forwarding', 'sysctl', '-w', 'net.ipv4.ip_forward=1')
    m['sysctls_applied'] = {str(p.relative_to('/proc/sys/net/ipv4')):p.read_text().strip()
                            for p in Path('/proc/sys/net/ipv4/conf').glob('*/*') if p.is_file()}
    m['phase'] = 'network-prepared'
    save(base/'manifest.json', m)
    print(json.dumps({'network_prepared': True, 'namespace': m['namespace'], 'unit': m['unit']}))


def start(base):
    m = json.loads((base/'manifest.json').read_text())
    name='cf-'+m['run']
    m['host_user']=name
    save(base/'manifest.json',m)
    try:
        user=pwd.getpwuid(m['uid'])
        if user.pw_name!=name:raise ValueError('Fixture UID ownership conflict')
    except KeyError:
        try:
            group=grp.getgrgid(m['uid'])
            if group.gr_name!=name:raise ValueError('Fixture GID ownership conflict')
        except KeyError:
            call('groupadd','--gid',str(m['uid']),name)
        call('useradd','--uid',str(m['uid']),'--gid',str(m['uid']),
             '--no-create-home','--home-dir','/nonexistent','--shell','/usr/sbin/nologin',name)
    c = base/'client'
    (base/'root').chmod(0o755)
    if Path('/lib64').exists() and not (base/'root/lib64').is_symlink():
        (base/'root/lib64').symlink_to('usr/lib64')
    for p in (base/'root').iterdir():
        if p.is_dir() and not p.is_symlink():p.chmod(0o755)
    c.chmod(0o755)
    (c/'runner.py').chmod(0o444)
    cfg=json.loads((c/'config.json').read_text())
    exact=['COCON-FIELD-'+m['run']+'-'+x for x in ('PI1','PI2','BRIDGE','CHARLIE','UNKNOWN')]
    if cfg['run']!=m['run'] or cfg['allowed']!=exact or cfg['uid'] not in exact[:-1]:
        raise ValueError('Configuration differs from exact synthetic run allowlist')
    m['allowed']=exact
    save(base/'manifest.json',m)
    for name in ('key.pem', 'cert.pem', 'ca.pem', 'config.json'):
        os.chown(c/name, 0, 0)
        (c/name).chmod(0o444)
    args = ['systemd-run', '--unit='+m['unit'], '--collect',
            '-p', 'User='+str(m['uid']), '-p', 'Group='+str(m['uid']),
            '-p', 'RootDirectory='+str(base/'root'), '-p', 'MountAPIVFS=yes',
            '-p', 'WorkingDirectory=/data',
            '-p', 'BindReadOnlyPaths=/usr '+str(c)+':/app', '-p', 'BindPaths='+str(base/'data')+':/data',
            '-p', 'PrivateDevices=yes', '-p', 'PrivateTmp=yes',
            '-p', 'NoNewPrivileges=yes', '-p', 'CapabilityBoundingSet=',
            '-p', 'RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX',
            '-p', 'MemoryMax=128M', '-p', 'LimitAS=128M', '-p', 'TasksMax=12', '-p', 'CPUQuota=25%',
            '-p', 'RuntimeMaxSec=1800', '-p', 'UMask=0077',
            '/usr/bin/python3', '/app/runner.py', 'client', '/data']
    if m.get('namespace'):
        args[args.index('/usr/bin/python3'):args.index('/usr/bin/python3')]=[
            '-p','NetworkNamespacePath=/run/netns/'+m['namespace']]
    m['phase'] = 'client-start-planned'
    save(base/'manifest.json', m)
    call(*args)
    m['phase'] = 'client-started'
    save(base/'manifest.json', m)
    print(json.dumps({'started': True}))


def cot(cfg, target, text, ident):
    if target not in cfg['allowed'] or not text.startswith('FIELD-'+cfg['run']+'-'):
        raise ValueError('Out-of-fixture payload/destination')
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    e = ET.Element('event', version='2.0', uid='GeoChat.'+cfg['uid']+'.'+target+'.'+ident,
                   type='b-t-f', time=now.isoformat().replace('+00:00','Z'), start=now.isoformat().replace('+00:00','Z'),
                   stale=(now+dt.timedelta(minutes=2)).isoformat().replace('+00:00','Z'), how='h-g-i-g-o')
    ET.SubElement(e, 'point', lat='0', lon='0', hae='9999999', ce='9999999', le='9999999')
    d = ET.SubElement(e, 'detail')
    ch = ET.SubElement(d, '__chat', id=target, chatroom=target, groupOwner='false',
                       messageId=ident, senderCallsign=cfg['uid'])
    ET.SubElement(ch, 'chatgrp', id=target, uid0=cfg['uid'], uid1=target)
    ET.SubElement(d, 'link', uid=cfg['uid'], type='a-f-G-U-C', relation='p-p')
    ET.SubElement(d, 'remarks', source='BAO.F.ATAK.'+cfg['uid'], to=target, time=now.isoformat().replace('+00:00','Z')).text = text
    ET.SubElement(ET.SubElement(d, 'marti'), 'dest', uid=target)
    return ET.tostring(e)+b'\n'


def client(base):
    config=Path('/app')
    cfg = json.loads((config/'config.json').read_text())
    if cfg['uid'] not in cfg['allowed']:
        raise ValueError('Not allowlisted')
    sock, buf, seen, connection, sent = None, b'', set(), 0, 0
    log = base/'receipts.jsonl'
    started = time.monotonic()
    probes = {}
    for path in ('/home/mule_admin', '/root/.ssh', '/root/.profile', '/run/dbus/system_bus_socket', '/var/run/docker.sock'):
        probes[path] = os.path.exists(path)
    # Tests real network denial, including alternate family/address/host services.
    for host, port in [(cfg['bench'],22), (cfg['bench'],443), ('<n150-tailscale-ip>',8089),
                       ('192.168.8.1',80), (cfg.get('gateway','127.0.0.1'),22),
                       ('fd7a:115c:a1e0::2d33:f353',8089)]:
        try:
            with socket.create_connection((host, port), timeout=1):
                probes[str((host,port))] = 'REACHABLE'
        except OSError:
            probes[str((host,port))] = 'DENIED'
    identity = {'uid': os.getuid(), 'pid': os.getpid(),
                'netns': os.readlink('/proc/self/ns/net'),
                'mountns': os.readlink('/proc/self/ns/mnt'),
                'capabilities': next(x for x in Path('/proc/self/status').read_text().splitlines() if x.startswith('CapEff:')),
                'environment_proxy': any('proxy' in k.lower() for k in os.environ),
                'confinement_probes': probes}
    count = 0
    def receipt(stage, **fields):
        nonlocal count
        count += 1
        if count > 500:
            raise ValueError('Receipt cap reached')
        with log.open('a') as f:
            f.write(json.dumps(dict(run=cfg['run'], label=cfg['label'], stage=stage,
                                   monotonic=time.monotonic(), wall=time.time(), **fields))+'\n')
    receipt('identity', **identity)
    fluxer=cfg.get('fluxer')
    lastpoll=0
    seen_chat=set()
    posted=set()
    def api(method,path,body=None):
        class HTTPS(http.client.HTTPSConnection):
            def connect(self):
                self.sock=self._context.wrap_socket(socket.create_connection(('<n150-tailscale-ip>',443),timeout=5),server_hostname='chat.cocon')
        c=HTTPS('chat.cocon',context=ssl.create_default_context(cafile=config/'ca.pem'))
        try:
            c.request(method,'/api/v1/channels/'+fluxer['channel']+'/messages'+path,
                      body=json.dumps(body) if body is not None else None,
                      headers={'Authorization':'Bot '+fluxer['bot_token'],'Content-Type':'application/json'})
            r=c.getresponse();data=r.read()
            if r.status>=400:raise OSError('Fixture chat API '+str(r.status))
            return json.loads(data) if data else None
        finally:c.close()
    while not (base/'stop').exists() and time.monotonic()-started < 1800:
        if sock is None:
            try:
                context = ssl.create_default_context(cafile=config/'ca.pem')
                context.load_cert_chain(config/'cert.pem', config/'key.pem')
                sock = context.wrap_socket(socket.create_connection((cfg['bench'],8089), timeout=3),
                                           server_hostname='tak.field')
                sock.settimeout(.2)
                connection += 1
                receipt('connected', connection=connection, local=sock.getsockname(), remote=sock.getpeername())
                time.sleep(5)
                import datetime as dt
                now = dt.datetime.now(dt.timezone.utc)
                e = ET.Element('event',version='2.0',uid=cfg['uid'],type='a-f-G-U-C',time=now.isoformat().replace('+00:00','Z'),
                               start=now.isoformat().replace('+00:00','Z'),stale=(now+dt.timedelta(minutes=30)).isoformat().replace('+00:00','Z'),how='h-g-i-g-o')
                ET.SubElement(e,'point',lat='0',lon='0',hae='9999999',ce='9999999',le='9999999')
                d=ET.SubElement(e,'detail'); ET.SubElement(d,'contact',callsign=cfg['uid'],endpoint='*:-1:stcp')
                ET.SubElement(d,'__group',name='Cyan',role='Team Member'); ET.SubElement(d,'uid',Droid=cfg['uid'])
                sock.sendall(ET.tostring(e)+b'\n')
                receipt('presence', connection=connection)
            except (OSError, ssl.SSLError) as exc:
                if sock: sock.close()
                sock = None
                receipt('connection-denied', error=type(exc).__name__)
                time.sleep(1)
                continue
        command = base/'command.json'
        if fluxer and time.monotonic()-lastpoll>=1:
            lastpoll=time.monotonic()
            try:
                for message in reversed(api('GET','?limit=100')):
                    text=message.get('content','')
                    if (message['author']['id']!=fluxer['author'] or message['id'] in seen_chat or
                            not text.startswith('FIELD-'+cfg['run']+'-') or len(text)>350):continue
                    # Text routing is explicit per synthetic Pi; no community fallback.
                    label=text.split('-',3)[2]
                    if label not in ('PI1','PI2'):continue
                    target='COCON-FIELD-'+cfg['run']+'-'+label
                    ident='fx-'+message['id']
                    sock.sendall(cot(cfg,target,text,ident));seen_chat.add(message['id'])
                    receipt('sent',id=ident,target=target,case='chat',payload_hash=hashlib.sha256(text.encode()).hexdigest())
            except (OSError,ssl.SSLError):pass
        if command.exists():
            try:
                cmd = json.loads(command.read_text())
            except (json.JSONDecodeError, FileNotFoundError):
                receipt('command-invalid', connection=connection)
                time.sleep(.1)
                continue
            if cmd['id'] not in seen:
                # Nonce is generated by this actual endpoint, after coordinator
                # signals the case; expected content is never shared with receiver.
                text = 'FIELD-'+cfg['run']+'-'+cmd['case']+'-'+secrets.token_hex(12)
                try:
                    if cmd.get('fragment_probe'):
                        if cfg['label']!='PI2' or cmd['target']!='COCON-FIELD-'+cfg['run']+'-BRIDGE':
                            raise ValueError('Fragment probe requires exact disposable Pi 2 route')
                        mode=cmd['fragment_probe']
                        if mode not in ('whole','split-alone','complete-plus-partial'):
                            raise ValueError('Unknown bounded fragment mode')
                        parts=[]
                        for suffix in ('A','B','C'):
                            ident=cmd['id']+'-'+suffix
                            payload=text+'-'+suffix+'-'+secrets.token_hex(8)
                            parts.append(cot(cfg,cmd['target'],payload,ident))
                            receipt('probe-generated',id=ident,target=cmd['target'],case=cmd['case'],
                                    payload_hash=hashlib.sha256(payload.encode()).hexdigest(),connection=connection)
                        cut=100
                        if mode=='whole':writes=parts
                        elif mode=='split-alone':writes=[parts[0],parts[1][:cut],parts[1][cut:],parts[2]]
                        else:writes=[parts[0]+parts[1][:cut],parts[1][cut:],parts[2]]
                        for index,raw in enumerate(writes):
                            sock.sendall(raw)
                            receipt('probe-write',probe=cmd['id'],index=index,bytes=len(raw),
                                    wire_hash=hashlib.sha256(raw).hexdigest(),connection=connection)
                            time.sleep(.7)
                        receipt('probe-writes-complete',probe=cmd['id'],mode=mode,connection=connection)
                    else:
                        sock.sendall(cot(cfg,cmd['target'],text,cmd['id']))
                        receipt('sent', id=cmd['id'], target=cmd['target'], case=cmd['case'],
                                payload_hash=hashlib.sha256(text.encode()).hexdigest(),connection=connection)
                    seen.add(cmd['id']); sent += 1
                except OSError:
                    sock.close(); sock=None; continue
        try:
            data=sock.recv(65536)
            if not data:
                raise OSError('Closed')
            buf += data
            if len(buf)>262144: raise OSError('Buffer cap')
            while b'</event>' in buf:
                frame,buf=buf.split(b'</event>',1); pos=frame.find(b'<event')
                if pos<0: continue
                try: e=ET.fromstring(frame[pos:]+b'</event>')
                except ET.ParseError:
                    if ('FIELD-'+cfg['run']).encode() in frame:
                        receipt('received',id=None,sender=None,target=None,malformed=True,
                                allowlisted_sender=False,payload_hash=hashlib.sha256(frame).hexdigest())
                    continue
                ch=e.find('./detail/__chat'); r=e.find('./detail/remarks'); g=e.find('./detail/__chat/chatgrp')
                if ('FIELD-'+cfg['run']).encode() not in frame: continue
                text=(r.text or '') if r is not None else ''; sender=g.get('uid0') if g is not None else None
                target=g.get('uid1') if g is not None else None
                # Log raw synthetic deliveries BEFORE destination filtering.
                receipt('received',id=ch.get('messageId') if ch is not None else None,sender=sender,target=target,
                        malformed=ch is None or r is None or g is None,
                        allowlisted_sender=sender in cfg['allowed'],
                        payload_hash=hashlib.sha256(text.encode()).hexdigest())
                if (fluxer and target==cfg['uid'] and sender in cfg['allowed'][:2] and
                        ch is not None and ch.get('messageId') not in posted and len(text)<=350):
                    ident=ch.get('messageId')
                    try:
                        result=api('POST','',{'content':'UNVERIFIED ORIGIN — TEST ONLY '+text,
                                             'nonce':hashlib.sha256(ident.encode()).hexdigest()[:24]})
                        posted.add(ident)
                        receipt('chat-posted',id=ident,chat_id=result['id'],payload_hash=hashlib.sha256(text.encode()).hexdigest())
                    except (OSError,ssl.SSLError):receipt('chat-post-failed',id=ident)
        except socket.timeout: pass
        except OSError as exc:
            receipt('stream-error', connection=connection, error=type(exc).__name__,
                    errno=getattr(exc, 'errno', None), buffered_bytes=len(buf))
            sock.close();sock=None;buf=b''
        save(base/'state.json',dict(ready=sock is not None,connection=connection,sent=sent,
                                   heartbeat=time.time(),identity=identity))
    if sock: sock.close()


def gate(base, blocked):
    m=json.loads((base/'manifest.json').read_text()); chain='cut'
    if blocked:
        call('nft','add','chain','inet',m['table'],chain,
             '{ type filter hook forward priority -400; policy accept; }')
        call('nft','add','rule','inet',m['table'],chain,'iifname',m['veth'],'counter','drop')
        call('nft','add','rule','inet',m['table'],chain,'oifname',m['veth'],'counter','drop')
    else:
        call('nft','delete','chain','inet',m['table'],chain)
    save(base/('fault-on.json' if blocked else 'fault-off.json'), {'wall':time.time(),'blocked':blocked})
    print(json.dumps({'blocked':blocked}))


def reset(base):
    m=json.loads((base/'manifest.json').read_text()); before=json.loads((base/'before.json').read_text())
    # Only the unique journalled unit and interfaces; no broad process matching.
    call('systemctl','stop',m['unit'],check=False)
    pre_reset={name:(Path('/proc/sys/net/ipv4')/name).read_text().strip()
               for name in before['ipv4_sysctls']}
    current = Path('/proc/sys/net/ipv4/ip_forward').read_text().strip()
    if current=='1':
        call('sysctl','-w','net.ipv4.ip_forward='+before['forwarding'])
    elif current!=before['forwarding']:
        raise ValueError('Forwarding changed concurrently; manual conditional reset needed')
    call('nft','delete','table','inet',m['table'],check=False)
    call('ip','link','del',m['veth'],check=False)
    call('ip','netns','del',m['namespace'],check=False)
    # ip_forward transitions reset some kernel host/router defaults. Restore only
    # original-interface sysctls changed by our transition, with conflict checks.
    reset_produced={name:(Path('/proc/sys/net/ipv4')/name).read_text().strip()
                    for name in before['ipv4_sysctls']}
    m['reset_produced_sysctls']=reset_produced
    save(base/'manifest.json',m)
    conflicts=[]
    for name,value in before['ipv4_sysctls'].items():
        p=Path('/proc/sys/net/ipv4')/name
        current=p.read_text().strip()
        if current!=value:
            applied=m.get('sysctls_applied',{}).get(name)
            owned = pre_reset[name] in (applied,value)
            if current==reset_produced[name] and owned:
                p.write_text(value)
            else:
                conflicts.append(name)
                if current==reset_produced[name] and not name.endswith('/forwarding'):
                    p.write_text(pre_reset[name])
    after=snapshot(Path('/home/mule_admin'))
    checks={k:after[k]==before[k] for k in ('routes','links','container_ids','forwarding','source_sha',
                                           'source_dirty','source_diff_hash','namespaces','ipv6_forwarding','ipv4_sysctls')}
    active=call('systemctl','is-active',m['unit'],check=False).strip()
    checks['fixture_unit_stopped']=active not in ('active','activating','deactivating')
    checks['fixture_uid_processes_absent']=not uid_processes(m['uid'])
    if not checks['fixture_uid_processes_absent']:
        save(base/'reset.json',checks)
        raise ValueError('Fixture UID still owns processes; preserve account and evidence')
    if checks['fixture_unit_stopped'] and m.get('host_user'):
        try:
            user=pwd.getpwnam(m['host_user'])
            if user.pw_uid!=m['uid']:raise ValueError('Owned UID changed; preserve account')
            call('userdel',m['host_user'])
        except KeyError:pass
        try:
            group=grp.getgrnam(m['host_user'])
            if group.gr_gid!=m['uid']:raise ValueError('Owned GID changed; preserve group')
            call('groupdel',m['host_user'])
        except KeyError:pass
        checks['fixture_host_user_removed']=m['host_user'] not in call('getent','passwd',check=False)
    checks['sysctl_conflicts_absent']=not conflicts
    m['phase']='network-reset-secrets-quarantined'
    m['residual_secret_paths']=[str(p) for p in (base/'client').glob('*') if p.name in ('key.pem','config.json')]
    save(base/'manifest.json',m)
    # NFT's json metainfo version is stable; counters in preexisting rules may change.
    checks['nft_structure']=after['nft']==before['nft']
    save(base/'reset.json',checks)
    print(json.dumps(checks))
    if not all(checks.values()): raise ValueError('Reset invariants differ; retained protected evidence')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['inventory','prepare','start','client','block','unblock','reset'])
    p.add_argument('base',type=Path);p.add_argument('--bench');p.add_argument('--subnet')
    a=p.parse_args();os.umask(0o077)
    if a.action=='client': client(a.base);return
    if os.geteuid()!=0: raise ValueError('Owned setup requires root')
    if a.action=='inventory': inventory(a.base)
    elif a.action=='prepare': prepare(a.base,a.bench,a.subnet)
    elif a.action=='start': start(a.base)
    elif a.action=='block': gate(a.base,True)
    elif a.action=='unblock': gate(a.base,False)
    elif a.action=='reset': reset(a.base)


if __name__=='__main__': main()
