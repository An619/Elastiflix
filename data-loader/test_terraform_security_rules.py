"""Static guardrails for security-sensitive Terraform rules."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TerraformSecurityRuleTests(unittest.TestCase):
    def test_prometheus_api_proxy_ingress_is_cluster_sg_scoped(self):
        source = (ROOT / "terraform" / "main.tf").read_text(encoding="utf-8")
        match = re.search(
            r"(?ms)^\s*ingress_prometheus_api_server_proxy\s*=\s*\{(?P<body>.*?)^\s*\}",
            source,
        )
        self.assertIsNotNone(match, "Prometheus proxy SG rule is missing")
        body = match.group("body")
        for expected in (
            r'(?m)^\s*protocol\s*=\s*"tcp"\s*$',
            r"(?m)^\s*from_port\s*=\s*9090\s*$",
            r"(?m)^\s*to_port\s*=\s*9090\s*$",
            r"(?m)^\s*type\s*=\s*\"ingress\"\s*$",
            r"(?m)^\s*source_cluster_security_group\s*=\s*true\s*$",
        ):
            self.assertRegex(body, expected)
        self.assertNotRegex(
            body,
            r"(?m)^\s*(cidr_blocks|ipv6_cidr_blocks|source_security_group_id)\s*=",
        )
        self.assertNotIn("0.0.0.0/0", body)


if __name__ == "__main__":
    unittest.main()
