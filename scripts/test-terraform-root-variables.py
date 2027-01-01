#!/usr/bin/env python3
"""Test root input guards in a disposable, provider-free Terraform module.

No backend, state, modules, providers, AWS API or credentials are used. This is
not validation of the full EKS configuration and never authorizes a deployment.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CIDR_ERROR = 'Each public endpoint CIDR must be a valid IPv4 CIDR'
BASTION_ERROR = 'Disabling the bastion AND the public endpoint'
CASES = (
    ('default private endpoint', [], None),
    ('specific public IPv4', ['-var=cluster_endpoint_public_access_cidrs=["203.0.113.7/32"]', '-var=enable_bastion=false'], None),
    ('literal world-open CIDR', ['-var=cluster_endpoint_public_access_cidrs=["0.0.0.0/0"]'], CIDR_ERROR),
    ('noncanonical world-open CIDR', ['-var=cluster_endpoint_public_access_cidrs=["0.0.0.1/0"]'], CIDR_ERROR),
    ('invalid octet', ['-var=cluster_endpoint_public_access_cidrs=["999.1.1.1/24"]'], CIDR_ERROR),
    ('invalid prefix', ['-var=cluster_endpoint_public_access_cidrs=["203.0.113.7/33"]'], CIDR_ERROR),
    ('IPv6 not supported', ['-var=cluster_endpoint_public_access_cidrs=["::/0"]'], CIDR_ERROR),
    ('no administrative route', ['-var=enable_bastion=false'], BASTION_ERROR),
)


def main():
    terraform = shutil.which('terraform')
    if not terraform:
        print('Terraform is required; input guard checks were not run.', file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix='elastiflix-tf-variables-') as temp:
        directory = Path(temp)
        shutil.copyfile(ROOT / 'terraform/variables.tf', directory / 'variables.tf')
        # Do not inherit TF_VAR_*, TF_CLI_ARGS*, AWS credentials or CLI config.
        env = {'PATH': os.environ.get('PATH', ''), 'HOME': temp,
               'TF_IN_AUTOMATION': '1', 'CHECKPOINT_DISABLE': '1'}
        if 'SystemRoot' in os.environ:
            env['SystemRoot'] = os.environ['SystemRoot']
        def run(args):
            return subprocess.run([terraform, *args], cwd=directory, env=env,
                                  text=True, capture_output=True, timeout=120)
        try:
            init = run(['init', '-backend=false', '-input=false', '-no-color'])
            if init.returncode:
                print('Provider-free Terraform init failed; cases not run.', file=sys.stderr)
                print(init.stdout + init.stderr, file=sys.stderr)
                return 1
            passed = True
            for name, variables, error in CASES:
                result = run(['plan', '-input=false', '-lock=false', '-refresh=false', '-no-color', *variables])
                output = result.stdout + result.stderr
                ok = result.returncode == 0 if error is None else result.returncode != 0 and error in output
                print(f'{name}: {"PASS" if ok else "FAIL"}')
                if not ok:
                    print(output, file=sys.stderr)
                    passed = False
            return 0 if passed else 1
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f'Terraform guard check could not complete: {type(exc).__name__}', file=sys.stderr)
            return 1


if __name__ == '__main__':
    raise SystemExit(main())
