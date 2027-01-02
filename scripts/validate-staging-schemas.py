#!/usr/bin/env python3
"""Validate synthetic staging core resources against bundled Kubernetes 1.36 schemas.

No kubectl, cluster, AWS, external schema download or writes. This is not an API
server admission, CRD, network policy enforcement or deployment readiness test.
"""
from pathlib import Path
import sys

import yaml
from kubernetes_validate import validate

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.36.0'
NAMESPACE = 'elastiflix-secure-staging'
FILES = {
    'kubernetes/security-staging/configmaps.yaml': {'ConfigMap'},
    'kubernetes/security-staging/network-policy.yaml': {'NetworkPolicy'},
    'kubernetes/security-staging/workloads.yaml': {'Deployment', 'StatefulSet', 'Service', 'ServiceAccount', 'Job'},
    'kubernetes/security-staging-autoscaling-candidate/autoscaling.yaml': {'HorizontalPodAutoscaler', 'PodDisruptionBudget'},
}


def validate_document(document, allowed_kinds):
    if not isinstance(document, dict) or document.get('kind') not in allowed_kinds:
        raise ValueError('unexpected resource kind')
    metadata = document.get('metadata')
    if not isinstance(metadata, dict) or metadata.get('namespace') != NAMESPACE or not metadata.get('name'):
        raise ValueError('unexpected resource identity')
    # Require the bundled 1.36 schema, rather than accepting a silent fallback.
    if validate(document, VERSION, strict=True) != '1.36':
        raise ValueError('unexpected schema version')


def check_files(root=ROOT):
    count = 0
    errors = []
    for relative, allowed in FILES.items():
        try:
            with (root / relative).open(encoding='utf-8') as stream:
                documents = list(yaml.safe_load_all(stream))
        except (OSError, UnicodeError, yaml.YAMLError):
            errors.append(f'{relative}: cannot read or parse')
            continue
        if not documents:
            errors.append(f'{relative}: no documents')
        for number, document in enumerate(documents, 1):
            try:
                validate_document(document, allowed)
                count += 1
            except Exception:
                # Never echo resource contents, arbitrary exception text or values.
                errors.append(f'{relative}: document {number} failed schema or scope validation')
    return count, errors


def main():
    count, errors = check_files()
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print(f'Validated {count} synthetic staging core resources against bundled strict Kubernetes 1.36 schemas; no cluster contacted.')
    print('Not tested: custom resources, admission policies, controllers, runtime, networking, credentials, costs or AWS.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
