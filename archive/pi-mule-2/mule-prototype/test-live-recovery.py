"""Private TBR-HA-01 live crash and post-recovery recipient controls."""
import json
import subprocess
import sys
import time
from pathlib import Path

bench = '--bench' in sys.argv
containers = (['fml-mq', 'fml-pg', 'fml-ots', 'fml-eud_handler', 'fml-cot_parser', 'fml-tiles', 'fml-eud_ssl'] if bench
              else ['rabbitmq', 'postgresql', 'opentakserver', 'eud-handler', 'cot-parser', 'systemd-martin'])
units = ['container-' + name + '.service' for name in containers] if bench else [name + '.service' for name in ('rabbitmq', 'postgresql', 'opentakserver', 'eud-handler', 'cot-parser', 'martin')]
manager = ['systemctl'] + ([] if bench else ['--user'])
trial = Path('/home/mule1/mule-prototype') if bench else Path.home() / 'mule-prototype'
def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL).strip()
def inspect(name):
    return json.loads(run('podman', 'inspect', name))[0]
def ready():
    try:
        if run(*manager, 'is-active', *units).splitlines() != ['active'] * len(units):
            return False
        for name in containers:
            data = inspect(name)
            if not data['State']['Running']:
                return False
            if data['Config'].get('Healthcheck') and data['State'].get('Health', {}).get('Status') != 'healthy':
                return False
        return True
    except subprocess.CalledProcessError:
        return False
def wait(predicate, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(1)
    raise RuntimeError('Live recovery deadline expired')
def delivery():
    handler = 'fml-eud_handler' if bench else 'eud-handler'
    result = subprocess.run(['podman', 'exec', '-i', handler, 'python', '-'], input=(trial / 'test-named-eud-baseline.py').read_bytes(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout.decode(), flush=True)
    assert result.returncode == 0, 'Post-recovery named EUD delivery failed'
wait(ready)
delivery()
results = []
for name in (('fml-eud_ssl' if bench else 'eud-handler'), ('fml-mq' if bench else 'rabbitmq')):
    run(*manager, 'reset-failed', *units)
    before = inspect(name)['State']['Pid']
    started = time.monotonic()
    run('podman', 'kill', '--signal=KILL', name)
    wait(lambda: ready() and inspect(name)['State']['Pid'] != before)
    elapsed = round(time.monotonic() - started, 3)
    results.append({'container': name, 'all_services_healthy_s': elapsed})
    print(json.dumps(results[-1]), flush=True)
    delivery()
run(*manager, 'reset-failed', *units)
print(json.dumps({'crash_recovery': results, 'recipient_controls_after_each_fault': 'passed', 'prototype_only': True}), flush=True)
