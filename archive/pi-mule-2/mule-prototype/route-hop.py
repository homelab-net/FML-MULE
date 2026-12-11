"""Temporary, narrowly filtered Pi 2/Pi 1/bench forwarding trial.

Private operator artifact, not production network configuration. FML-ADR-031,
FML-ADR-053 and FML-ADR-056; infrastructure AP rather than 802.11s.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

os.environ['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
role, action = sys.argv[1:]
state = Path('/run/fml-route-hop.json')
table = 'fml_hop_trial'

def run(*argv, check=True, stdin=None):
    return subprocess.run(argv, input=stdin, text=True, capture_output=True, check=check)

def save(data):
    fd = os.open(state, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)

if action == 'setup':
    if state.exists():
        raise RuntimeError('Trial already exists')
    if role == 'pi1':
        if Path('/proc/sys/net/ipv4/ip_forward').read_text().strip() != '0':
            raise RuntimeError('Expected original forwarding disabled')
        if run('nft', 'list', 'table', 'ip', table, check=False).returncode == 0:
            raise RuntimeError('Trial table already exists')
        values = {str(p): p.read_text() for p in Path('/proc/sys/net/ipv4/conf').glob('*/*') if p.is_file()}
        values['/proc/sys/net/ipv4/ip_forward'] = '0\n'
        save({'role':role, 'sysctl':values})
        # Filter is installed BEFORE enabling global forwarding. Previously the
        # host forwarded nothing; retain that boundary outside this exact pair.
        rules = f'''table ip {table} {{
          chain forward {{
            type filter hook forward priority -10; policy drop;
            iifname "fmlbat0" oifname "fmlbat0" ip saddr 10.237.75.3 ip daddr 10.237.75.1 ip protocol icmp counter accept
            iifname "fmlbat0" oifname "fmlbat0" ip saddr 10.237.75.1 ip daddr 10.237.75.3 ip protocol icmp counter accept
            iifname "fmlbat0" oifname "fmlbat0" ip saddr 10.237.75.3 ip daddr 10.237.75.1 tcp dport 8088 counter accept
            iifname "fmlbat0" oifname "fmlbat0" ip saddr 10.237.75.1 ip daddr 10.237.75.3 tcp sport 8088 counter accept
          }}
        }}'''
        run('nft','-f','-',stdin=rules)
        # Kernel docs: "Change its value is special, it resets all configuration
        # parameters to their default state (RFC1122 for hosts, RFC1812 for
        # routers)." Snapshot all per-interface values for exact restoration.
        Path('/proc/sys/net/ipv4/ip_forward').write_text('1\n')
        # Kernel docs: "Send redirects, if router. TRUE (default)". Omitting
        # these would let same-interface forwarding redirect Pi 2 past Pi 1.
        for interface in ['all','fmlbat0']:
            Path(f'/proc/sys/net/ipv4/conf/{interface}/send_redirects').write_text('0\n')
    else:
        destination = '10.237.75.1/32' if role == 'pi2' else '10.237.75.3/32'
        prior = json.loads(run('ip','-j','route','show',destination).stdout)
        if prior:
            raise RuntimeError('Existing host route would be overwritten')
        save({'role':role,'destination':destination})
        run('ip','route','add',destination,'via','10.237.75.2','dev','fmlbat0')
    print(json.dumps({'role':role,'action':action,'state':str(state)}))
elif action in ['block','unblock']:
    assert role == 'pi1' and state.exists()
    if action == 'block':
        run('nft','insert','rule','ip',table,'forward','counter','drop','comment','"fml-negative"')
    else:
        rules = json.loads(run('nft','-j','list','chain','ip',table,'forward').stdout)['nftables']
        handles = [r['rule']['handle'] for r in rules if r.get('rule',{}).get('comment') == 'fml-negative']
        assert len(handles) == 1
        run('nft','delete','rule','ip',table,'forward','handle',str(handles[0]))
    print(run('nft','list','table','ip',table).stdout)
elif action == 'restore':
    data = json.loads(state.read_text())
    assert data['role'] == role
    if role == 'pi1':
        Path('/proc/sys/net/ipv4/ip_forward').write_text('0\n')
        errors = []
        for name,value in data['sysctl'].items():
            p=Path(name)
            if p.read_text() != value:
                try:
                    p.write_text(value)
                except OSError as e:
                    errors.append([name,str(e)])
        if errors:
            raise RuntimeError(json.dumps(errors))
        run('nft','delete','table','ip',table)
        assert all(Path(n).read_text() == v for n,v in data['sysctl'].items())
    else:
        run('ip','route','del',data['destination'],'via','10.237.75.2','dev','fmlbat0')
    state.unlink()
    print(json.dumps({'role':role,'restored':True}))
elif action == 'status':
    print(run('ip','route','get','10.237.75.1' if role != 'bench' else '10.237.75.3').stdout)
    if role == 'pi1':
        print(run('nft','list','table','ip',table).stdout)
else:
    raise ValueError(action)
