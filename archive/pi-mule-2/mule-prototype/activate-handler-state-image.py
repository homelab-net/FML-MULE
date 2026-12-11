"""Activate immutable patched lab images with rollback metadata."""
import json
import subprocess
import sys
from pathlib import Path

bench = '--bench' in sys.argv
trial = Path('/home/mule1/mule-prototype') if bench else Path.home() / 'mule-prototype'
image = (trial / 'handler-state-image-id').read_text().strip()
assert image.startswith('sha256:')
def run(*args):
    return subprocess.check_output(args, text=True).strip()
if not bench:
    for name in ('opentakserver', 'eud-handler', 'cot-parser'):
        path = Path.home() / '.config/containers/systemd' / (name + '.container.d/91-handler-state-image.conf')
        text = '# FML-ADR-048 / TBR-HA-01 tested upstream bookkeeping fix.\n[Container]\nImage=' + image + '\n'
        assert not path.exists() or path.read_text() == text
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    run('systemctl', '--user', 'daemon-reload')
    run('systemctl', '--user', 'stop', 'opentakserver.target')
    run('systemctl', '--user', 'reset-failed')
    run('systemctl', '--user', 'start', 'opentakserver.target')
else:
    names = ('fml-eud_handler', 'fml-eud_ssl')
    before = {}
    for name in names:
        info = json.loads(run('podman', 'inspect', name))[0]
        next_name = name + '-state-fixed'
        assert subprocess.run(['podman', 'container', 'exists', next_name]).returncode == 1
        run('podman', 'container', 'clone', name, next_name, image)
        after = json.loads(run('podman', 'inspect', next_name))[0]
        assert after['Mounts'] == info['Mounts'], name
        assert after['Config']['Env'] == info['Config']['Env'], name
        assert after['HostConfig']['NetworkMode'] == info['HostConfig']['NetworkMode'], name
        port = 8089 if name.endswith('ssl') else 8088
        health = '/app/venv/bin/python -c \'import psutil,sys; sys.exit(not any(c.status == psutil.CONN_LISTEN and c.laddr.port == ' + str(port) + ' for c in psutil.net_connections(kind="tcp")))\''
        run('podman', 'update', '--health-cmd', health, '--health-on-failure=kill', next_name)
        unit = Path('/etc/systemd/system') / ('container-' + name + '.service')
        text = unit.read_text()
        assert text.count(info['Id']) == 1
        before[name] = {'old_id': info['Id'], 'new_id': after['Id'], 'original_unit': text, 'mounts': info['Mounts']}
    (trial / 'handler-state-rollout.json').write_text(json.dumps(before, indent=2) + '\n')
    run('systemctl', 'stop', 'fml-prototype-stack.target')
    for name in names:
        run('podman', 'rename', name, name + '-before-handler-state')
        run('podman', 'rename', name + '-state-fixed', name)
        unit = Path('/etc/systemd/system') / ('container-' + name + '.service')
        unit.write_text(before[name]['original_unit'].replace(before[name]['old_id'], before[name]['new_id']))
    run('systemctl', 'daemon-reload')
    run('systemctl', 'reset-failed')
    run('systemctl', 'start', 'fml-prototype-stack.target')
    for name in names:
        assert json.loads(run('podman', 'inspect', name))[0]['Mounts'] == before[name]['mounts']
print(json.dumps({'patched_image': image, 'activated': True, 'rollback_recorded': True}))
