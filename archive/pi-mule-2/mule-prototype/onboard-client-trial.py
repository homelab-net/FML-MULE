"""Reversible station and host-route trial; FML-ADR-045/048, TBR-RF-03."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

os.environ['PATH'] = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
root = Path(__file__).resolve().parent
profile = json.loads((root / 'hardware-onboard-client-profile.json').read_text())
state = Path('/run/fml-onboard-client-trial.json')
key = Path('/run/NetworkManager/system-connections/fml-onboard-client.nmconnection')
interface = profile['interface']

def run(*args, check=True):
    result = subprocess.run(args, text=True, capture_output=True)
    if check and result.returncode:
        raise RuntimeError(args[0] + ': ' + result.stderr.strip())
    return result

def restore():
    previous = json.loads(state.read_text())['previous']
    run('ip', 'route', 'del', profile['bench'] + '/32', 'via', profile['gateway'], 'dev', interface, check=False)
    run('nmcli', 'connection', 'down', 'uuid', profile['uuid'], check=False)
    run('nmcli', 'connection', 'delete', 'uuid', profile['uuid'], check=False)
    key.unlink(missing_ok=True)
    run('nmcli', '-w', '40', 'connection', 'up', 'uuid', previous)
    state.unlink()
    print(json.dumps({'station_trial_restored': True}), flush=True)

def status():
    link = run('iw', 'dev', interface, 'link').stdout
    assert profile['ap_bssid'] in link.lower(), 'Wrong AP associated'
    address = json.loads(run('ip', '-j', '-4', 'address', 'show', 'dev', interface).stdout)[0]['addr_info'][0]['local']
    route = json.loads(run('ip', '-j', 'route', 'get', profile['bench']).stdout)[0]
    print(json.dumps({'associated_to_pi1_ap': True, 'station_ipv4': address,
                      'bench_route_device': route['dev'], 'bench_route_gateway': route.get('gateway'),
                      'link': link}), flush=True)

action = sys.argv[1]
if action == 'setup':
    assert not state.exists() and not key.exists()
    defaults = json.loads(run('ip', '-j', '-4', 'route', 'show', 'default').stdout)
    assert min(defaults, key=lambda row: row.get('metric', 0))['dev'] == profile['management_interface']
    assert not json.loads(run('ip', '-j', 'route', 'show', 'exact', profile['bench'] + '/32').stdout)
    active = run('nmcli', '-t', '-f', 'UUID,DEVICE', 'connection', 'show', '--active').stdout
    previous = next(line.split(':')[0] for line in active.splitlines() if line.endswith(':' + interface))
    state.write_text(json.dumps({'previous': previous}))
    state.chmod(0o600)
    try:
        shutil.copyfile(root / 'hardware-onboard-client.nmconnection', key)
        key.chmod(0o600)
        run('nmcli', 'connection', 'load', str(key))
        run('nmcli', 'connection', 'down', 'uuid', previous)
        run('nmcli', '-w', '45', 'connection', 'up', 'uuid', profile['uuid'])
        status()
        print(run('ping', '-I', interface, '-c', '5', '-W', '2', profile['gateway']).stdout, flush=True)
    except BaseException:
        restore()
        raise
elif action == 'route':
    run('ip', 'route', 'add', profile['bench'] + '/32', 'via', profile['gateway'], 'dev', interface)
    status()
elif action == 'status':
    status()
elif action == 'restore':
    restore()
else:
    raise ValueError(action)
