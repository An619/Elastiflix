"""Synthetic local tests only; no AWS requests or cloud IAM validation."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("cost_inventory_handler", ROOT / "lambda/cost_inventory/handler.py")
handler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(handler)

class FakeClient:
    def __init__(self, pages=None): self.pages = pages or {}; self.calls = []; self.published = []
    def get_paginator(self, operation):
        self.calls.append(operation)
        return SimpleNamespace(paginate=lambda **kwargs: self.pages.get(operation, []))
    def describe_addresses(self): self.calls.append("describe_addresses"); return {"Addresses":[{}, {"AssociationId":"a"}]}
    def get_caller_identity(self): return {"Account":"123456789012"}
    def publish(self, **kwargs): self.published.append(kwargs); return {"MessageId":"synthetic"}

class CostInventoryTests(unittest.TestCase):
    def clients(self):
        eks=FakeClient({"list_clusters":[{"clusters":["a"]},{"clusters":["b"]}]})
        ec2=FakeClient({"describe_nat_gateways":[{"NatGateways":[{}]}],"describe_volumes":[{"Volumes":[{},{}]}],
                        "describe_instances":[{"Reservations":[{"Instances":[{},{}]}]}]})
        elb=FakeClient({"describe_load_balancers":[{"LoadBalancers":[{}]}]})
        classic=FakeClient({"describe_load_balancers":[{"LoadBalancerDescriptions":[{}]},{"LoadBalancerDescriptions":[{}]}]})
        return eks,ec2,elb,classic

    def test_counts_all_pages_without_resource_identifiers(self):
        result=handler.inventory(*self.clients())
        self.assertEqual(result,{"eks_clusters":2,"nat_gateways":1,"load_balancers":1,
                                 "classic_load_balancers":2,"ec2_instances":2,"unattached_elastic_ips":1,"available_ebs_volumes":2})

    def test_malformed_response_is_not_reported_as_zero(self):
        eks, ec2, elb, classic = self.clients()
        eks.pages["list_clusters"] = [{}]
        with self.assertRaises(ValueError): handler.inventory(eks, ec2, elb, classic)

    def test_notification_is_counts_only_and_cannot_take_event_commands(self):
        eks,ec2,elb,classic=self.clients(); sns=FakeClient(); sts=FakeClient()
        clients={"eks":eks,"ec2":ec2,"elbv2":elb,"elb":classic,"sns":sns,"sts":sts}
        def client(name,region_name):
            self.assertEqual(region_name,"us-east-2");return clients[name]
        env={"EXPECTED_ACCOUNT_ID":"123456789012","NOTIFICATION_TOPIC_ARN":"arn:aws:sns:us-east-2:123456789012:synthetic"}
        with patch.dict(os.environ,env,clear=True),patch.dict(sys.modules,{"boto3":SimpleNamespace(client=client)}):
            result=handler.lambda_handler({"delete":"private synthetic"},None)
        self.assertEqual(result,{"status":"sent","region":"us-east-2"})
        self.assertEqual(len(sns.published),1)
        self.assertNotIn("private synthetic",sns.published[0]["Message"])
        self.assertIn("not a bill",sns.published[0]["Message"])
        self.assertTrue(set(ec2.calls) <= {"describe_nat_gateways","describe_volumes","describe_instances","describe_addresses"})

    def test_account_mismatch_or_api_failure_never_sends_partial_report(self):
        eks,ec2,elb,classic=self.clients();sns=FakeClient()
        class Wrong(FakeClient):
            def get_caller_identity(self): return {"Account":"999999999999"}
        for sts, broken in ((Wrong(),False),(FakeClient(),True)):
            with self.subTest(broken=broken):
                if broken: eks.get_paginator=lambda *_: (_ for _ in ()).throw(ValueError("private"))
                clients={"eks":eks,"ec2":ec2,"elbv2":elb,"elb":classic,"sns":sns,"sts":sts}
                env={"EXPECTED_ACCOUNT_ID":"123456789012","NOTIFICATION_TOPIC_ARN":"arn:aws:sns:us-east-2:123456789012:synthetic"}
                with patch.dict(os.environ,env,clear=True),patch.dict(sys.modules,{"boto3":SimpleNamespace(client=lambda name,region_name:clients[name])}):
                    with self.assertRaisesRegex(RuntimeError,"Cost inventory failed") as error:handler.lambda_handler({},None)
                self.assertNotIn("private",str(error.exception));self.assertFalse(sns.published)

    def test_module_is_unwired_disabled_and_read_only(self):
        module=(ROOT / "terraform/modules/cost-inventory/main.tf").read_text(encoding="utf-8")
        variables=(ROOT / "terraform/modules/cost-inventory/variables.tf").read_text(encoding="utf-8")
        root=(ROOT / "terraform/main.tf").read_text(encoding="utf-8")
        self.assertNotIn("modules/cost-inventory",root)
        self.assertIn('state               = var.enable_schedule ? "ENABLED" : "DISABLED"',module)
        self.assertIn('default     = false',variables)
        for forbidden in ("ec2:TerminateInstances","ec2:StopInstances","ec2:DeleteVolume","eks:DeleteCluster","s3:DeleteObject"):
            self.assertNotIn(forbidden,module)

if __name__ == "__main__": unittest.main()
