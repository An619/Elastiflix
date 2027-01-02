#!/usr/bin/env python3
"""Disposable local-only production image build checks; no AWS or real secrets.

Builds uniquely tagged images from clean tracked source copies, runs offline
containers and removes only uniquely labeled resources created by this script.
Image/package downloads may use the network and consume local disk/bandwidth.
"""
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

from security_backend_drill import prepare_context as prepare_backend

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('loader_harness', ROOT / 'data-loader/integration-loader-docker.py')
local = importlib.util.module_from_spec(spec)
spec.loader.exec_module(local)
spec = importlib.util.spec_from_file_location('catalog_harness', ROOT / 'data-loader/integration-catalog-docker.py')
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)
LABEL = 'elastiflix.disposable-production-images'


def docker(args, timeout=60):
    try:
        result = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError('Docker operation failed or timed out; raw output suppressed.') from None
    return result.stdout.strip()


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


def identifier(value):
    if not re.fullmatch(r'[0-9a-f]{64}', value):
        raise RuntimeError('Unexpected Docker resource ID; inspect printed disposable names.')
    return value


def add_probe(path):
    if path.exists() or path.is_symlink():
        raise RuntimeError('Synthetic probe path already exists; refusing to overwrite.')
    path.write_text('synthetic-do-not-copy', encoding='utf-8')


def run():
    local.require_local_docker()
    catalog.check_docker_version(docker(['version', '--format', '{{.Server.Version}}'], 15))
    suffix = uuid.uuid4().hex
    images = {kind: f'elastiflix-prod-image-check-{kind}:{suffix}' for kind in ('backend', 'frontend')}
    names = {kind: f'elastiflix-prod-image-check-{kind}-{suffix}' for kind in images}
    label = LABEL + '=' + suffix
    print('Disposable image tags: ' + ', '.join(images.values()), flush=True)
    print('Disposable container names: ' + ', '.join(names.values()), flush=True)
    created_images, containers = [], []
    try:
        with tempfile.TemporaryDirectory(prefix='elastiflix-prod-images-') as folder:
            root = Path(folder)
            for kind in ('backend', 'frontend'):
                work = root / kind
                work.mkdir()
                (prepare_backend if kind == 'backend' else prepare_frontend)(work)
                add_probe(work / '.env.synthetic-test')
                probe = work / ('src' if kind == 'backend' else 'public') / 'synthetic-private.pem'
                add_probe(probe)
                existing = docker(['image', 'ls', '--filter', 'reference=' + images[kind],
                                   '--format', '{{.Repository}}:{{.Tag}}'], 30).splitlines()
                if images[kind] in existing:
                    raise RuntimeError('Disposable image tag already exists; refusing to overwrite.')
                print('Building disposable ' + kind + ' production image...', flush=True)
                docker(['build', '--tag', images[kind], '--label', label, '--file', str(work / 'Dockerfile.prod'), str(work)], 900)
                created_images.append(images[kind])
                found = docker(['image', 'inspect', '--format', '{{ index .Config.Labels "' + LABEL + '" }}', images[kind]], 30)
                if found != suffix:
                    raise RuntimeError('Disposable image label mismatch.')
                if kind == 'backend':
                    command = ['--entrypoint', 'node', images[kind], '-e',
                        "const fs=require('fs');if(process.getuid()!==1000||fs.existsSync('/app/.env.synthetic-test')||fs.existsSync('/app/src/synthetic-private.pem'))process.exit(1);require('express');require('@aws-sdk/client-s3');"]
                else:
                    command = ['--entrypoint', '/bin/sh', images[kind], '-c',
                        'test "$(id -u)" = 101 && test -f /usr/share/nginx/html/index.html && test ! -e /usr/share/nginx/html/synthetic-private.pem']
                cid = identifier(docker(['create', '--network', 'none', '--name', names[kind], '--label', label, *command], 60))
                containers.append(cid)
                actual = docker(['inspect', '--format', '{{ index .Config.Labels "' + LABEL + '" }}', cid], 30)
                if actual != suffix:
                    raise RuntimeError('Disposable container label mismatch.')
                docker(['start', '-a', cid], 120)
                state = docker(['inspect', '--format', '{{.State.Status}} {{.State.ExitCode}}', cid], 30)
                if state != 'exited 0':
                    raise RuntimeError('Disposable container check did not exit successfully.')
                print('PASS: ' + kind + ' image built, non-root check and synthetic secret exclusion.', flush=True)
    finally:
        failures = []
        for cid in reversed(containers):
            try:
                actual = docker(['inspect', '--format', '{{ index .Config.Labels "' + LABEL + '" }}', cid], 30)
                if actual != suffix:
                    raise RuntimeError('label mismatch')
                docker(['rm', '--force', cid], 60)
            except RuntimeError:
                failures.append('container')
        for tag in reversed(created_images):
            try:
                actual = docker(['image', 'inspect', '--format', '{{ index .Config.Labels "' + LABEL + '" }}', tag], 30)
                if actual != suffix:
                    raise RuntimeError('label mismatch')
                docker(['image', 'rm', tag], 60)
            except RuntimeError:
                failures.append('image')
        if failures:
            raise RuntimeError('Cleanup incomplete; inspect only the printed disposable names/tags.')
        print('Removed confirmed disposable containers and image tags.', flush=True)


if __name__ == '__main__':
    try:
        run()
    except (RuntimeError, OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        print('FAIL: production image drill failed; inspect printed disposable names if needed.', file=sys.stderr)
        sys.exit(1)
