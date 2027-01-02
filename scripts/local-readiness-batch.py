#!/usr/bin/env python3
"""Run the non-AWS readiness checks together; no deployment or cloud API calls.

Run from any directory with a Python environment containing scripts/requirements.txt
and with backend/frontend dependencies already installed via npm ci. Terraform
validation uses disposable copies of Terraform modules and roots and may download
providers and registry modules. This is not a substitute for an AWS plan or a real
integration/recovery test. Results are printed to the terminal, not persisted.
"""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent


def execute(label, command, cwd, timeout):
    print(f"\n=== {label} ===", flush=True)
    try:
        completed = subprocess.run(command, cwd=cwd, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        print(f"{label}: TIMEOUT after {timeout}s", flush=True)
        return False
    except OSError:
        print(f"{label}: could not start command", flush=True)
        return False
    print(f"{label}: {'PASS' if completed.returncode == 0 else 'FAIL'}", flush=True)
    return completed.returncode == 0


def copy_terraform_root(source, destination):
    """Copy only configuration inputs; never copy state, credentials or caches."""
    source, destination = Path(source), Path(destination)
    for pattern, directory in (('*.tf', Path('.')), ('*.json', Path('policies')),
                               ('*.tf', Path('modules/bastion')),
                               ('*.tf', Path('modules/cluster-autoscaler-identity'))):
        target = destination / directory
        target.mkdir(parents=True, exist_ok=True)
        for file in (source / directory).glob(pattern):
            if file.is_file() and not file.is_symlink():
                shutil.copy2(file, target / file.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-terraform', action='store_true',
                        help='Skip Terraform validation; makes this a partial run.')
    args = parser.parse_args()
    npm = shutil.which('npm.cmd' if sys.platform == 'win32' else 'npm')
    terraform = shutil.which('terraform')
    missing = []
    if not npm:
        missing.append('npm')
    if not terraform and not args.skip_terraform:
        missing.append('terraform')
    for module in ('yaml', 'promql_parser', 'kubernetes_validate'):
        if importlib.util.find_spec(module) is None:
            missing.append(module)
    for app in ('backend', 'frontend'):
        if not (ROOT / app / 'node_modules').is_dir():
            missing.append(f'{app}/node_modules')
    if missing:
        print('Prerequisites missing: ' + ', '.join(missing), file=sys.stderr)
        print('Install scripts/requirements.txt and run npm ci in backend and frontend; install Terraform.', file=sys.stderr)
        print('No checks were started.', file=sys.stderr)
        return 2

    print('Offline/local checks only: no AWS state, resources or credentials are read intentionally.', flush=True)
    results = []
    checks = [
        ('Backend tests', [npm, 'test'], ROOT / 'backend', 600),
        ('Frontend tests', [npm, 'test'], ROOT / 'frontend', 600),
        ('Frontend build', [npm, 'run', 'build'], ROOT / 'frontend', 600),
        # The verifier harness starts many Git Bash subprocesses; native Windows
        # can take substantially longer than POSIX. Verbose mode shows the
        # current test so a slow test is not mistaken for a silent hang.
        ('Python suite', [sys.executable, '-m', 'unittest', 'discover', '-v', '-p', 'test*.py'],
         ROOT / 'data-loader', 1800 if sys.platform == 'win32' else 600),
        ('Security lab generated files', [sys.executable, str(ROOT / 'scripts/generate-security-lab-configmaps.py'), '--check'], ROOT, 60),
        ('Security staging generated files', [sys.executable, str(ROOT / 'scripts/generate-security-staging.py'), '--check'], ROOT, 60),
        ('Synthetic staging Kubernetes schemas', [sys.executable, str(ROOT / 'scripts/validate-staging-schemas.py')], ROOT, 120),
    ]
    for label, command, cwd, timeout in checks:
        results.append((label, execute(label, command, cwd, timeout)))

    if args.skip_terraform:
        print('\nTerraform validation: SKIPPED (partial run)', flush=True)
    else:
        results.append(('Terraform root input guards', execute('Terraform root input guards (provider-free)',
                       [sys.executable, str(ROOT / 'scripts/test-terraform-root-variables.py')], ROOT, 600)))
        # Copy source only: never initialize an existing backend or touch a
        # workspace's Terraform state/lock files. No Terraform plan or apply.
        candidates = (
            ('cost-inventory', ROOT / 'terraform/modules/cost-inventory'),
            ('cluster-autoscaler-identity', ROOT / 'terraform/modules/cluster-autoscaler-identity'),
            ('event-archive', ROOT / 'terraform/modules/event-archive'),
            ('event-archive-identity', ROOT / 'terraform/modules/event-archive-identity'),
            ('movie-snapshot-repository', ROOT / 'terraform/modules/movie-snapshot-repository'),
            ('snapshot-irsa', ROOT / 'terraform/modules/snapshot-irsa'),
            ('staging-state-recovery', ROOT / 'terraform/modules/staging-state-recovery'),
            ('finops root', ROOT / 'terraform/finops'),
            ('staging-state-bootstrap root', ROOT / 'terraform/staging-state-bootstrap'),
        )
        for candidate, source in candidates:
            with tempfile.TemporaryDirectory(prefix='elastiflix-terraform-') as temp:
                for file in source.glob('*.tf'):
                    if file.is_file() and not file.is_symlink():
                        shutil.copy2(file, Path(temp) / file.name)
                label = f'Terraform {candidate}'
                initialized = execute(f'{label} init (backend disabled)',
                                      [terraform, 'init', '-backend=false', '-input=false', '-no-color'], temp, 600)
                results.append((f'{label} init', initialized))
                if initialized:
                    results.append((f'{label} validate', execute(f'{label} validate',
                                   [terraform, 'validate', '-no-color'], temp, 120)))
                else:
                    results.append((f'{label} validate', False))
                    print(f'{label} validate: NOT RUN because init failed', flush=True)

        with tempfile.TemporaryDirectory(prefix='elastiflix-eks-root-') as temp:
            copy_terraform_root(ROOT / 'terraform', temp)
            label = 'Terraform EKS root'
            initialized = execute(f'{label} init (backend disabled)',
                                  [terraform, 'init', '-backend=false', '-input=false', '-no-color'], temp, 600)
            results.append((f'{label} init', initialized))
            if initialized:
                results.append((f'{label} validate', execute(f'{label} validate',
                               [terraform, 'validate', '-no-color'], temp, 120)))
            else:
                results.append((f'{label} validate', False))
                print(f'{label} validate: NOT RUN because init failed', flush=True)

    print('\n=== Summary ===', flush=True)
    for label, passed in results:
        print(f"{label}: {'PASS' if passed else 'FAIL / NOT RUN'}", flush=True)
    if args.skip_terraform:
        print('Terraform validation: SKIPPED', flush=True)
    print('Not tested: real Docker services, Kubernetes, AWS IAM/networking, TLS origin, retention, recovery, costs or alert delivery.', flush=True)
    if args.skip_terraform or not all(passed for _, passed in results):
        print('Result: INCOMPLETE or FAILED; not production readiness evidence.', flush=True)
        return 1
    print('Result: LOCAL CHECKS PASSED; not production readiness evidence.', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
