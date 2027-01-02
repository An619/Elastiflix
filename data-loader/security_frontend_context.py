"""Copy only clean, tracked production frontend build inputs; no Docker or AWS."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent


def prepare_frontend(work):
    fixed = ['frontend/Dockerfile.prod', 'frontend/Dockerfile.prod.dockerignore', 'frontend/package.json',
             'frontend/package-lock.json', 'frontend/index.html', 'frontend/vite.config.mjs', 'frontend/nginx.conf']
    paths = [*fixed, 'frontend/src', 'frontend/public']
    try:
        diff = subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', *paths], cwd=ROOT, capture_output=True, timeout=30)
        tracked = subprocess.run(['git', 'ls-files', '-z', '--', *paths], cwd=ROOT,
                                 capture_output=True, timeout=30, check=True).stdout.decode('utf-8').split('\0')
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        raise RuntimeError('Unable to inspect tracked frontend inputs.') from None
    if diff.returncode:
        raise RuntimeError('Tracked frontend build inputs differ from HEAD.')
    files = set(filter(None, tracked))
    if not set(fixed).issubset(files) or 'frontend/src/index.jsx' not in files or 'frontend/public/manifest.json' not in files:
        raise RuntimeError('Tracked frontend build input is missing.')
    allowed = sorted(name for name in files if name.startswith(('frontend/src/', 'frontend/public/')))
    destination = Path(work)
    frontend = (ROOT / 'frontend').resolve()
    for name in fixed + allowed:
        source = ROOT / name
        if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(frontend):
            raise RuntimeError('Frontend build input is invalid or escapes the source directory.')
        target = destination / Path(name).relative_to('frontend')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

