"""Restricted, offline model of synthetic NetworkPolicies, NOT CNI evidence.

Only the selector/peer/port subset used by this candidate is supported. Unknown
constructs fail the test rather than being interpreted as safe. Kubernetes
service NAT, host networking, node traffic and actual policy enforcement remain
out of scope.
"""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = 'elastiflix-secure-staging'


def selected(selector, labels):
    if set(selector) - {'matchLabels', 'matchExpressions'}:
        raise ValueError('unsupported selector')
    for key, value in selector.get('matchLabels', {}).items():
        if labels.get(key) != value:
            return False
    for expr in selector.get('matchExpressions', []):
        if set(expr) != {'key', 'operator', 'values'} or expr['operator'] != 'In':
            raise ValueError('unsupported selector expression')
        if labels.get(expr['key']) not in expr['values']:
            return False
    return True


def peer_matches(peer, labels, namespace, policy_namespace):
    if not peer:
        return True  # an empty NetworkPolicyPeer matches all namespaces and pods
    if set(peer) - {'podSelector', 'namespaceSelector'}:
        raise ValueError('unsupported peer')
    if 'namespaceSelector' in peer:
        if not selected(peer['namespaceSelector'], {'kubernetes.io/metadata.name': namespace}):
            return False
    elif namespace != policy_namespace:
        return False
    return selected(peer.get('podSelector', {}), labels)


def rule_matches(rule, peer_key, labels, namespace, policy_namespace, port, protocol):
    if set(rule) - {peer_key, 'ports'}:
        raise ValueError('unsupported rule')
    peers = rule.get(peer_key, [])
    # Empty or absent peer/port lists are unrestricted in Kubernetes.
    if peers and not any(peer_matches(p, labels, namespace, policy_namespace) for p in peers):
        return False
    ports = rule.get('ports', [])
    if not ports:
        return True
    for item in ports:
        if set(item) - {'port', 'protocol'} or not isinstance(item.get('port'), int):
            raise ValueError('unsupported port')
        if item['port'] == port and item.get('protocol', 'TCP') == protocol:
            return True
    return False


def audit_supported(policies):
    """Inspect every rule up front, even rules skipped by short-circuiting."""
    def selector(value):
        if not isinstance(value, dict) or set(value) - {'matchLabels', 'matchExpressions'}:
            raise ValueError('unsupported selector')
        if not isinstance(value.get('matchLabels', {}), dict):
            raise ValueError('unsupported labels')
        for expr in value.get('matchExpressions', []):
            if set(expr) != {'key', 'operator', 'values'} or expr['operator'] != 'In' or not isinstance(expr['values'], list):
                raise ValueError('unsupported selector expression')
    for obj in policies:
        if obj.get('kind') != 'NetworkPolicy' or obj.get('metadata', {}).get('namespace') != NAMESPACE:
            raise ValueError('unexpected policy')
        spec = obj['spec']
        if set(spec) - {'podSelector', 'policyTypes', 'ingress', 'egress'} or not spec.get('policyTypes'):
            raise ValueError('unsupported policy specification')
        if set(spec['policyTypes']) - {'Ingress', 'Egress'}:
            raise ValueError('unsupported policy type')
        selector(spec['podSelector'])
        for direction, peer_key in (('ingress', 'from'), ('egress', 'to')):
            for rule in spec.get(direction, []):
                if set(rule) - {peer_key, 'ports'}:
                    raise ValueError('unsupported rule')
                for peer in rule.get(peer_key, []):
                    if set(peer) - {'podSelector', 'namespaceSelector'}:
                        raise ValueError('unsupported peer')
                    for key in ('podSelector', 'namespaceSelector'):
                        if key in peer:
                            selector(peer[key])
                for port in rule.get('ports', []):
                    if set(port) - {'port', 'protocol'} or not isinstance(port.get('port'), int):
                        raise ValueError('unsupported port')


def allowed_direction(policies, direction, subject, subject_ns, peer, peer_ns, port, protocol='TCP'):
    policy_type = 'Egress' if direction == 'egress' else 'Ingress'
    peer_key = 'to' if direction == 'egress' else 'from'
    applicable = []
    for obj in policies:
        spec = obj['spec']
        if set(spec) - {'podSelector', 'policyTypes', 'ingress', 'egress'}:
            raise ValueError('unsupported policy specification')
        if 'policyTypes' not in spec:
            raise ValueError('implicit policy types are outside this model')
        if obj['metadata']['namespace'] == subject_ns and policy_type in spec['policyTypes'] and selected(spec['podSelector'], subject):
            applicable.append(obj)
    if not applicable:
        return True
    return any(rule_matches(rule, peer_key, peer, peer_ns, obj['metadata']['namespace'], port, protocol)
               for obj in applicable for rule in obj['spec'].get(direction, []))


def connected(policies, source, destination, port):
    src, dst = {'app': source}, {'app': destination}
    return (allowed_direction(policies, 'egress', src, NAMESPACE, dst, NAMESPACE, port) and
            allowed_direction(policies, 'ingress', dst, NAMESPACE, src, NAMESPACE, port))


class SyntheticNetworkModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / 'kubernetes/security-staging/network-policy.yaml').open(encoding='utf-8') as stream:
            cls.policies = list(yaml.safe_load_all(stream))
        audit_supported(cls.policies)

    def test_modeled_workload_labels_match_generated_pod_templates(self):
        with (ROOT / 'kubernetes/security-staging/workloads.yaml').open(encoding='utf-8') as stream:
            workloads = list(yaml.safe_load_all(stream))
        expected = {'frontend','backend','kibana','logstash','elasticsearch','event-consumer','event-replay'}
        actual = {}
        for obj in workloads:
            if obj['kind'] in {'Deployment','StatefulSet','Job'} and obj['metadata']['name'] in expected:
                name = obj['metadata']['name']
                self.assertNotIn(name, actual)
                actual[name] = obj['spec']['template']['metadata']['labels'].get('app')
        self.assertEqual(actual, {name:name for name in expected})

    def test_expected_same_namespace_pod_flows_and_denials(self):
        pods = ('staging-smoke', 'frontend', 'backend', 'kibana', 'logstash',
                'elasticsearch', 'event-consumer', 'event-replay', 'unrelated')
        allowed = {('staging-smoke','frontend',8080), ('frontend','backend',17700)}
        allowed.update((source,'elasticsearch',9200) for source in ('backend','kibana','logstash','event-consumer'))
        for source in pods:
            for destination in pods:
                if source == destination:
                    continue  # loopback/node behavior is outside this model
                for port in (8080, 17700, 9200, 9300, 5671):
                    with self.subTest(source=source, destination=destination, port=port):
                        self.assertEqual(connected(self.policies, source, destination, port),
                                         (source,destination,port) in allowed)

    def test_dns_egress_is_scoped_by_namespace_pod_and_port(self):
        subject = {'app':'backend'}
        dns = {'k8s-app':'kube-dns'}
        for protocol in ('UDP','TCP'):
            self.assertTrue(allowed_direction(self.policies,'egress',subject,NAMESPACE,dns,'kube-system',53,protocol))
        self.assertFalse(allowed_direction(self.policies,'egress',subject,NAMESPACE,dns,'other',53,'UDP'))
        self.assertFalse(allowed_direction(self.policies,'egress',subject,NAMESPACE,{'k8s-app':'other'},'kube-system',53,'UDP'))
        self.assertFalse(allowed_direction(self.policies,'egress',subject,NAMESPACE,dns,'kube-system',54,'UDP'))

    def test_empty_peer_and_rule_represent_unrestricted_access(self):
        self.assertTrue(peer_matches({}, {'app':'x'}, 'other', NAMESPACE))
        self.assertTrue(rule_matches({}, 'to', {'app':'x'}, 'other', NAMESPACE, 9999, 'TCP'))
        self.assertFalse(connected(self.policies, 'unrelated', 'frontend', 8080))
        additions = [
            {'kind':'NetworkPolicy','metadata':{'namespace':NAMESPACE},'spec':{
                'podSelector':{'matchLabels':{'app':'unrelated'}},'policyTypes':['Egress'],'egress':[{}]}},
            {'kind':'NetworkPolicy','metadata':{'namespace':NAMESPACE},'spec':{
                'podSelector':{'matchLabels':{'app':'frontend'}},'policyTypes':['Ingress'],'ingress':[{}]}},
        ]
        audit_supported(self.policies + additions)
        self.assertTrue(connected(self.policies + additions, 'unrelated', 'frontend', 8080))

    def test_unknown_constructs_are_not_treated_as_safe(self):
        with self.assertRaises(ValueError):
            peer_matches({'ipBlock':{'cidr':'0.0.0.0/0'}},{'app':'x'},NAMESPACE,NAMESPACE)
        with self.assertRaises(ValueError):
            selected({'matchExpressions':[{'key':'app','operator':'NotIn','values':['x']}]},{'app':'y'})
        invalid = {'kind':'NetworkPolicy','metadata':{'namespace':NAMESPACE},'spec':{
            'podSelector':{},'policyTypes':['Egress'],
            'egress':[{'to':[{'ipBlock':{'cidr':'0.0.0.0/0'}}]}]}}
        with self.assertRaises(ValueError):
            audit_supported(self.policies + [invalid])


if __name__ == '__main__': unittest.main()
