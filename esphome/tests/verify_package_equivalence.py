"""Compare resolved configuration trees for exact type, value and list-order equivalence."""
from pathlib import Path
import subprocess

import yaml

from release_checks import ConfigLoader, load, validate_config

FILES = ('sensor-office.yaml', 'sensor-bedroom.yaml', 'sensor-kid.yaml',
         'sensor-livingroom.yaml', 'sensor-outside.yaml')


def same_tree(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            same_tree(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(
            same_tree(a, b) for a, b in zip(left, right))
    return left == right


def verify(root, baseline_ref=None):
    root = Path(root).resolve()
    for name in FILES:
        after = load(root / name, True, root=root)
        validate_config(after)
        if baseline_ref:
            baseline = subprocess.run(
                ['git', '-c', f'safe.directory={root}', '-C', str(root),
                 'show', f'{baseline_ref}:{name}'],
                check=True, capture_output=True, text=True).stdout
            before = yaml.load(baseline, Loader=ConfigLoader)
            if not same_tree(before, after):
                raise AssertionError(f'Semantic configuration mismatch: {name}')
        print(f'PASS: {name} (validated)')


if __name__ == '__main__':
    verify(Path(__file__).resolve().parents[1])
