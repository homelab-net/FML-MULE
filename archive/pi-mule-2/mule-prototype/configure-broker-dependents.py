"""TBR-HA-01 trial: restart existing native clients after broker replacement."""
import json
import os
import subprocess
import sys
from pathlib import Path

bench = '--bench' in sys.argv
base = Path('/etc/systemd/system') if bench else Path.home() / '.config/systemd/user'
manager = ['systemctl'] + ([] if bench else ['--user'])
broker = 'container-fml-mq.service' if bench else 'rabbitmq.service'
dependents = (['container-fml-ots.service', 'container-fml-eud_handler.service', 'container-fml-cot_parser.service', 'container-fml-eud_ssl.service'] if bench
              else ['opentakserver.service', 'eud-handler.service', 'cot-parser.service'])
target = 'fml-prototype-stack.target' if bench else 'opentakserver.target'
source = '''# TBR-HA-01 prototype experiment; no production recovery decision.
# https://raw.githubusercontent.com/systemd/systemd/v257/man/systemd.unit.xml
# BindsTo is stronger than Requires: loss stops the dependent.
# Upholds quote: "usual per-unit rate-limit applies."
# Without Upholds, Wants starts dependencies only once; stopped clients stay down.
# Without BindsTo, broker loss need not stop the old client's cached state.
# PartOf propagates target administration; omitting it leaves services running.
'''
planned = {}
planned[base / (broker + '.d/91-broker-dependents.conf')] = source + '[Unit]\nUpholds=' + ' '.join(dependents) + '\n[Service]\nRestartMode=normal\n'
for name in dependents:
    planned[base / (name + '.d/91-broker-dependents.conf')] = source + '[Unit]\nBindsTo=' + broker + '\nAfter=' + broker + '\nPartOf=' + target + '\n'
if not bench:
    for name in ('postgresql.service', 'rabbitmq.service', 'martin.service'):
        path = base / (name + '.d/92-target-membership.conf')
        planned[path] = source + '[Unit]\nPartOf=' + target + '\n'
    planned[base / (target + '.d/91-tile-member.conf')] = source + '[Unit]\nWants=martin.service\n'
for path, text in planned.items():
    assert not path.exists() or path.read_text() == text, path
for path, text in planned.items():
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
subprocess.run([*manager, 'daemon-reload'], check=True)
env = dict(os.environ)
if not bench:
    env['SYSTEMD_UNIT_PATH'] = os.environ['XDG_RUNTIME_DIR'] + '/systemd/generator:'
subprocess.run(['systemd-analyze', *([] if bench else ['--user']), 'verify', broker, *dependents], env=env, check=True)
subprocess.run([*manager, 'reset-failed', broker, *dependents], check=True)
subprocess.run([*manager, 'restart', *dependents], check=True)
trial = Path('/home/mule1/mule-prototype') if bench else Path.home() / 'mule-prototype'
(trial / 'broker-dependents-manifest.json').write_text(json.dumps({'created_dropins': [str(p) for p in planned], 'trade': 'TBR-HA-01'}, indent=2) + '\n')
print(json.dumps({'broker': broker, 'managed_dependents': dependents, 'prototype_only': True}))
