"""Offline rehearsal of the extracted server package inside an isolated Debian container."""
import json, os, sys
from pathlib import Path
assert os.getuid() and Path('/etc/debian_version').read_text().startswith('13')
assert sys.version_info[:2] == (3, 13)
sys.path.insert(0, '/payload')
import release
wheels = Path('/payload/wheels')
base = Path('/tmp/test')
pins = json.loads(Path('/payload/pins.json').read_text())
assert len(pins) == 21 and set(pins) == {p.name for p in wheels.iterdir()}
def stage(pins):
    return release.stage_debian(base, wheels, pins, Path(sys.executable))
try:
    stage(dict(pins, **{next(iter(pins)): '0' * 64}))
except ValueError:
    assert not base.exists()
else:
    sys.exit('Corrupted wheel pin accepted')
target = stage(pins)
approved = release.tree_id(target)
assert stage(pins) == target and release.tree_id(target) == approved
release.switch_debian(base, target, None, approved)
assert (base / 'current').resolve() == target
try:
    release.switch_debian(base, target, target, '0' * 64)
except ValueError:
    assert (base / 'current').resolve() == target
else:
    sys.exit('Corrupted target pin accepted')
print('PASS Debian 13 amd64', sys.version.split()[0], 'offline stage, pip check, imports, reuse, isolated switch, 2 negative checks')
