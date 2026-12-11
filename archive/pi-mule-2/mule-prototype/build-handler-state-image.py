"""Build a pinned lab image carrying the bounded upstream handler fix."""
import json
import subprocess
import sys
from pathlib import Path

bench = '--bench' in sys.argv
trial = Path('/home/mule1/mule-prototype') if bench else Path.home() / 'mule-prototype'
name = 'fml-eud_handler' if bench else 'eud-handler'
base = subprocess.check_output(['podman', 'inspect', '--format', '{{.Image}}', name], text=True).strip()
if not base.startswith('sha256:'):
    base = 'sha256:' + base
context = trial / 'handler-state-build'
context.mkdir(exist_ok=True)
patch = trial / 'isolate_handler_state.py'
(context / 'isolate_handler_state.py').write_bytes(patch.read_bytes())
python = '/app/venv/bin/python' if bench else 'python'
(context / 'Containerfile').write_text('FROM ' + base + '\nCOPY isolate_handler_state.py /usr/local/bin/fml-isolate-handler-state.py\nRUN ' + python + ' /usr/local/bin/fml-isolate-handler-state.py\n')
iid = trial / 'handler-state-image-id'
subprocess.run(['podman', 'build', '--network=none', '--iidfile', str(iid), '-f', str(context / 'Containerfile'), str(context)], check=True)
image = iid.read_text().strip()
assert image.startswith('sha256:')
print(json.dumps({'original_image': base, 'patched_image': image, 'scope': 'upstream mutable state isolation only'}))
