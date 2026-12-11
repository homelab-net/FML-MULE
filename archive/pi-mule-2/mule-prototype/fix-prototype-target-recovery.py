"""Keep the lab capability target up while a required client recovers."""
import subprocess
from pathlib import Path

base = Path.home() / '.config/systemd/user'
path = base / 'opentakserver.target'
text = path.read_text()
backup = path.with_suffix('.target.before-prototype-recovery')
if not backup.exists():
    backup.write_text(text)
# systemd dependency lists cannot be subtracted by a drop-in reset.
# Modify only the private prototype target; field templates remain unchanged.
lines = text.splitlines()
assert sum(line.startswith('Requires=') for line in lines) == 1
path.write_text('\n'.join('Requires=ots-network.service' if line.startswith('Requires=') else line for line in lines) + '\n')
(base / 'opentakserver.target.d/93-prototype-recovery-members.conf').unlink(missing_ok=True)
subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
actual = subprocess.check_output(['systemctl', '--user', 'show', 'opentakserver.target', '-p', 'Requires', '--value'], text=True).strip()
assert actual == 'ots-network.service', actual
subprocess.run(['systemctl', '--user', 'reset-failed'], check=True)
subprocess.run(['systemctl', '--user', 'start', 'opentakserver.target', 'martin.service'], check=True)
print('Prototype target recovery membership configured')
