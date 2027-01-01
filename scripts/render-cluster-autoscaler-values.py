#!/usr/bin/env python3
"""Render reviewed Helm values only. No cluster, Helm or AWS calls."""
import argparse
import json
import re
import sys

CLUSTER = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$')
ACCOUNT = re.compile(r'^[0-9]{12}$')
ROLE = re.compile(r'^arn:aws:iam::([0-9]{12}):role/([A-Za-z0-9_-]{1,40}-cluster-autoscaler)$')
DIGEST = re.compile(r'^sha256:[0-9a-f]{64}$')


def render(cluster, account, role, digest, enable_scale_down=False):
    if not isinstance(cluster, str) or not CLUSTER.fullmatch(cluster):
        raise ValueError('invalid cluster name')
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        raise ValueError('invalid expected account')
    match = ROLE.fullmatch(role) if isinstance(role, str) else None
    if not match or match.group(1) != account:
        raise ValueError('role must be a matching-account autoscaler role ARN')
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise ValueError('provide the independently verified 1.36.2 image SHA-256 digest')
    if not isinstance(enable_scale_down, bool):
        raise ValueError('invalid scale-down option')
    return {
        'cloudProvider': 'aws',
        'awsRegion': 'us-east-2',
        'autoDiscovery': {'clusterName': cluster},
        'image': {'repository': 'registry.k8s.io/autoscaling/cluster-autoscaler',
                  'tag': 'v1.36.2@' + digest},
        'rbac': {'create': True, 'serviceAccount': {'create': True, 'name': 'cluster-autoscaler',
                 'annotations': {'eks.amazonaws.com/role-arn': role}}},
        'replicaCount': 1,
        'extraArgs': {'scale-down-enabled': str(enable_scale_down).lower(),
                      'balance-similar-node-groups': 'true'},
        'resources': {'requests': {'cpu': '100m', 'memory': '300Mi'},
                      'limits': {'memory': '600Mi'}},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cluster', required=True)
    parser.add_argument('--account', required=True)
    parser.add_argument('--role-arn', required=True)
    parser.add_argument('--image-digest', required=True)
    parser.add_argument('--enable-scale-down', action='store_true')
    args = parser.parse_args()
    try:
        values = render(args.cluster, args.account, args.role_arn, args.image_digest, args.enable_scale_down)
    except ValueError as error:
        print(f'Invalid input: {error}', file=sys.stderr)
        return 2
    print(json.dumps(values, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
