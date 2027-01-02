#!/usr/bin/env python3
"""Local-only Terraform state recovery drill using exclusively synthetic data.

Creates a temporary local backend with a builtin terraform_data resource. Never
accepts an input state path, AWS account, bucket or credential. Does not test S3,
remote locks, IAM, account compromise or recovery of real infrastructure.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

MARKER = 'elastiflix-synthetic-state-recovery-drill'
CONFIG = '''terraform { required_version = ">= 1.9.0" }
resource "terraform_data" "synthetic" {
  input = "elastiflix-synthetic-state-recovery-drill"
}
'''
MAX_STATE = 1024 * 1024


class DrillError(Exception):
    pass


def digest(data):
    if not isinstance(data, bytes) or not data or len(data) > MAX_STATE:
        raise DrillError('invalid synthetic state size')
    return hashlib.sha256(data).digest()


def verified_copy(data, expected):
    if digest(data) != expected:
        raise DrillError('synthetic integrity check failed')
    return data


def run_drill(terraform, directory, runner=subprocess.run):
    root = Path(directory)
    source = root / 'source'
    restore = root / 'restore'
    source.mkdir()
    restore.mkdir()
    (source / 'main.tf').write_text(CONFIG, encoding='utf-8')
    (restore / 'main.tf').write_text(CONFIG, encoding='utf-8')
    cli_config = root / 'terraform.rc'
    cli_config.write_text('', encoding='utf-8')
    # Exclude TF_CLI_ARGS*, TF_WORKSPACE, AWS_*, cloud credentials and proxy
    # settings. Only the builtin terraform_data provider is used; no provider
    # download, backend configuration or external data source is present.
    keep = ('PATH', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'TEMP', 'TMP')
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env.update({'HOME': str(root), 'USERPROFILE': str(root), 'TF_IN_AUTOMATION': '1',
                'TF_INPUT': '0', 'TF_CLI_CONFIG_FILE': str(cli_config)})

    def command(args, cwd):
        try:
            result = runner([terraform, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False)
        except (OSError, subprocess.SubprocessError):
            raise DrillError('Terraform command failed or timed out') from None
        if result.returncode != 0 or len(result.stdout) > MAX_STATE or len(result.stderr) > MAX_STATE:
            raise DrillError('Terraform command failed or produced oversized output')
        return result.stdout

    command(['init', '-backend=false', '-input=false', '-no-color'], source)
    command(['apply', '-auto-approve', '-input=false', '-lock=false', '-no-color'], source)
    state_path = source / 'terraform.tfstate'
    try:
        if state_path.is_symlink() or state_path.stat().st_size > MAX_STATE:
            raise DrillError('invalid synthetic state file')
        state = state_path.read_bytes()
        raw = json.loads(state)
        if not isinstance(raw, dict) or not isinstance(raw.get('lineage'), str) or not isinstance(raw.get('serial'), int):
            raise DrillError('missing synthetic state metadata')
        checksum = digest(state)
        backup = root / 'synthetic-backup.tfstate'
        backup.write_bytes(state)
        copied = backup.read_bytes()
        verified_copy(copied, checksum)
        # Verify corruption is rejected without passing corrupted content to Terraform.
        try:
            verified_copy(copied + b'!', checksum)
        except DrillError:
            pass
        else:
            raise DrillError('synthetic corruption was not rejected')
        (restore / 'terraform.tfstate').write_bytes(copied)
        restored_raw = json.loads((restore / 'terraform.tfstate').read_bytes())
        if (restored_raw.get('lineage'), restored_raw.get('serial')) != (raw['lineage'], raw['serial']):
            raise DrillError('synthetic state identity mismatch')
    except (OSError, ValueError, TypeError, AttributeError):
        raise DrillError('synthetic state verification failed') from None
    command(['init', '-backend=false', '-input=false', '-no-color'], restore)
    try:
        shown = json.loads(command(['show', '-json', '-no-color'], restore))
        resources = shown['values']['root_module']['resources']
        if not isinstance(resources, list) or len(resources) != 1:
            raise DrillError('unexpected synthetic resources')
        item = resources[0]
        if item.get('address') != 'terraform_data.synthetic' or item.get('values', {}).get('input') != MARKER:
            raise DrillError('unexpected synthetic state interpretation')
    except (ValueError, KeyError, TypeError, AttributeError):
        raise DrillError('synthetic restore interpretation failed') from None


def main():
    if len(sys.argv) != 1:
        print('This drill accepts no paths or options.', file=sys.stderr)
        return 2
    terraform = shutil.which('terraform')
    if not terraform:
        print('Terraform not found; synthetic recovery drill not run.', file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix='elastiflix-synthetic-state-') as directory:
            run_drill(terraform, directory)
    except (DrillError, OSError):
        print('Synthetic recovery drill failed; raw Terraform output suppressed.', file=sys.stderr)
        return 1
    print('PASS: local synthetic state copy, corruption detection, lineage/serial and Terraform interpretation.')
    print('LIMITS: same local filesystem only; no AWS, remote locks, IAM, real state or independent backup tested.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
