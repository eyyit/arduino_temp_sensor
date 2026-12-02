"""Single-source-of-truth loader for the pinned ESPHome container image."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCKFILE_RELPATH = Path('toolchain') / 'esphome-image.lock'
PIN_PATTERN = re.compile(
    r'^[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)+@sha256:[0-9a-f]{64}$'
)


class ToolchainPinError(ValueError):
    """Raised when the ESPHome image lockfile is missing, malformed, or overridden."""


def resolve_lockfile_path(source_dir: Path | None = None, *, lockfile: Path | None = None) -> Path:
    if lockfile is not None:
        return Path(lockfile)
    base = Path(source_dir) if source_dir is not None else REPO_ROOT
    return base / LOCKFILE_RELPATH


def validate_image_ref(ref: str) -> str:
    if not isinstance(ref, str) or not PIN_PATTERN.fullmatch(ref):
        raise ToolchainPinError(
            f'Invalid digest-qualified ESPHome image reference: {ref!r} '
            '(expected repo@sha256:<64-lowercase-hex> without a mutable tag)'
        )
    return ref


def load_esphome_image(
    source_dir: Path | None = None,
    *,
    lockfile: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> str:
    path = resolve_lockfile_path(source_dir, lockfile=lockfile)
    if not path.is_file():
        raise ToolchainPinError(f'Missing ESPHome image lockfile: {path}')
    try:
        text = path.read_bytes().decode('utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        raise ToolchainPinError(f'Unable to read ESPHome image lockfile {path}: {exc}') from exc
    if not text.endswith('\n') or text.endswith('\r\n') or text.count('\n') != 1:
        raise ToolchainPinError(
            f'ESPHome image lockfile {path} must contain exactly one LF-terminated image reference'
        )
    pin = validate_image_ref(text[:-1])
    environ = os.environ if env is None else env
    if 'ESPHOME_IMAGE' in environ and environ['ESPHOME_IMAGE'] != pin:
        raise ToolchainPinError(
            f'Conflicting ESPHOME_IMAGE override {environ["ESPHOME_IMAGE"]!r} '
            f'does not match lockfile pin {pin!r} ({path})'
        )
    return pin


def toolchain_metadata(
    source_dir: Path | None = None,
    *,
    lockfile: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    path = resolve_lockfile_path(source_dir, lockfile=lockfile)
    image = load_esphome_image(source_dir, lockfile=lockfile, env=env)
    return {
        'image': image,
        'digest': image.split('@', 1)[1],
        'lockfile_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def sync_workspace_lockfile(
    source_dir: Path,
    work_dir: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    meta = toolchain_metadata(source_dir, env=env)
    src = resolve_lockfile_path(source_dir)
    dst = resolve_lockfile_path(work_dir)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dst.resolve():
        shutil.copyfile(src, dst)
    return meta


def verify_workspace_lockfile(
    work_dir: Path,
    expected_image: str | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> str:
    actual = load_esphome_image(work_dir, env=env)
    if expected_image is not None and actual != expected_image:
        raise ToolchainPinError(
            f'Workspace lockfile pin {actual!r} does not match expected {expected_image!r}'
        )
    return actual


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    source_dir = Path(args[0]) if args else None
    try:
        print(load_esphome_image(source_dir))
    except ToolchainPinError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
