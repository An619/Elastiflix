import contextlib
import importlib.util
import io
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("rabbit_drill", ROOT / "integration-rabbitmq-docker.py")
drill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drill)


class DrillTests(unittest.TestCase):
    def test_only_created_labeled_resources_are_removed_and_node_receives_loopback_port(self):
        calls = []
        cid, network = "a" * 64, "b" * 64
        state = {}
        def fake_docker(args, timeout=60):
            calls.append(args)
            if args[0] == "version": return "28.0.0"
            if args[:2] == ["network", "create"]:
                state["suffix"] = args[args.index("--label") + 1].split("=")[1]
                return network
            if args[0] == "create":
                state["name"] = args[args.index("--name") + 1]
                self.assertIn("127.0.0.1::5672", args)
                self.assertEqual(args[args.index("--network") + 1], network)
                return cid
            if args[:2] == ["start", cid] or args[:2] == ["restart", cid]: return ""
            if args == ["inspect", cid]:
                return json.dumps([{"Id": cid, "Name": "/" + state["name"], "Config": {"Labels": {drill.LABEL: state["suffix"]}},
                    "NetworkSettings": {"Ports": {"5672/tcp": [{"HostIp": "127.0.0.1", "HostPort": "12345"}]}}}])
            if args[:2] == ["inspect", "--format"] or args[:3] == ["network", "inspect", "--format"]: return state["suffix"]
            if args == ["rm", "--force", cid] or args == ["network", "rm", network]: return ""
            self.fail(f"unexpected docker operation: {args[0:2]}")
        phases = []
        def fake_node(args, **kwargs):
            config = json.loads(kwargs["input"])
            phases.append(config["phase"])
            self.assertEqual(config["port"], 12345)
            self.assertRegex(config["username"], r"^test_[0-9a-f]{32}$")
            self.assertRegex(config["password"], r"^[0-9a-f]{64}$")
            return subprocess.CompletedProcess(args, 0, "PASS synthetic\n", "")
        with patch.object(drill.local, "require_local_docker"), patch.object(drill, "docker", side_effect=fake_docker), \
                patch.object(drill.subprocess, "run", side_effect=fake_node), contextlib.redirect_stdout(io.StringIO()):
            drill.main()
        self.assertEqual(phases, ["before", "after"])
        self.assertIn(["restart", cid], calls)
        self.assertIn(["rm", "--force", cid], calls)
        self.assertIn(["network", "rm", network], calls)

    def test_failed_before_phase_never_restarts_and_still_cleans_only_created_resources(self):
        calls, state = [], {}
        cid, network = "a" * 64, "b" * 64
        def fake_docker(args, timeout=60):
            calls.append(args)
            if args[0] == "version": return "28.0.0"
            if args[:2] == ["network", "create"]:
                state["suffix"] = args[args.index("--label") + 1].split("=")[1]
                return network
            if args[0] == "create":
                state["name"] = args[args.index("--name") + 1]
                return cid
            if args == ["start", cid]: return ""
            if args == ["inspect", cid]:
                return json.dumps([{"Id": cid, "Name": "/" + state["name"], "Config": {"Labels": {drill.LABEL: state["suffix"]}},
                    "NetworkSettings": {"Ports": {"5672/tcp": [{"HostIp": "127.0.0.1", "HostPort": "12345"}]}}}])
            if args[:2] == ["inspect", "--format"] or args[:3] == ["network", "inspect", "--format"]: return state["suffix"]
            if args == ["rm", "--force", cid] or args == ["network", "rm", network]: return ""
            self.fail("unexpected Docker operation")
        with patch.object(drill.local, "require_local_docker"), patch.object(drill, "docker", side_effect=fake_docker), \
                patch.object(drill.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "private", "private")), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "Node drill failed"):
                drill.main()
        self.assertNotIn(["restart", cid], calls)
        self.assertIn(["rm", "--force", cid], calls)
        self.assertIn(["network", "rm", network], calls)

    def test_id_validation(self):
        self.assertEqual(drill.validate_id("a" * 64), "a" * 64)
        for bad in ("x" * 64, "a" * 12, ""):
            with self.assertRaises(RuntimeError): drill.validate_id(bad)


if __name__ == "__main__":
    unittest.main()
