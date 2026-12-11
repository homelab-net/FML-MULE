"""Read-only final lab source/package audit."""
import json
import subprocess
from pathlib import Path

root = Path.home() / 'mule-prototype'
source = (root / 'source').resolve()
expected = '326239026b609693bb10f16291cc8e904094cd64'
actual = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
assert actual == expected
assert not subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True).strip()
installed = source / '.venv/lib/python3.13/site-packages/mule'
files = list((source / 'mule').glob('*.py'))
assert files
for path in files:
    assert path.read_bytes() == (installed / path.name).read_bytes(), path.name
print(json.dumps({'github_main': actual, 'source_clean': True,
                  'installed_module_bytes_match': True, 'modules_compared': len(files)}))
