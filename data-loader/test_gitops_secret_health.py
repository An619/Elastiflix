"""Offline contract checks; live Argo/Sealed Secrets compatibility is unverified."""
from pathlib import Path
import unittest
import yaml

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

ROOT = Path(__file__).resolve().parent.parent

def script():
    docs = list(yaml.safe_load_all((ROOT / "kubernetes/argocd-project.yaml").read_text(encoding="utf-8")))
    config = next(doc for doc in docs if doc.get("kind") == "ConfigMap" and doc["metadata"]["name"] == "argocd-cm")
    return config["data"]["resource.customizations.health.bitnami.com_SealedSecret"]

class GitOpsSecretHealth(unittest.TestCase):
    def test_custom_health_does_not_assume_presence_means_success(self):
        source = script()
        self.assertIn('condition.type == "Synced"', source)
        self.assertIn('observed == generation', source)
        self.assertIn('status = "Degraded"', source)
        self.assertNotIn('SealedSecret present; decryption is cluster-local', source)

    @unittest.skipUnless(LuaRuntime, "optional Lua runtime not installed")
    def test_lua_health_fails_closed_for_missing_stale_and_failed_reconcile(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        def table(value):
            if isinstance(value, dict): return lua.table_from({k: table(v) for k, v in value.items()})
            if isinstance(value, list): return lua.table_from([table(v) for v in value])
            return value
        run = lua.eval("function(obj) " + script() + " end")
        def health(conditions=None, generation=2, observed=None):
            obj = {"metadata": {"generation": generation}, "status": {}}
            if conditions is not None: obj["status"]["conditions"] = conditions
            if observed is not None: obj["status"]["observedGeneration"] = observed
            return run(table(obj))["status"]
        self.assertEqual(health(), "Progressing")
        self.assertEqual(health([{"type":"Synced", "status":"True"}]), "Progressing")
        self.assertEqual(health([{"type":"Synced", "status":"True"}], observed=1), "Progressing")
        self.assertEqual(health([{"type":"Synced", "status":"True"}], observed=2), "Healthy")
        self.assertEqual(health([{"type":"Synced", "status":"True", "observedGeneration":2}]), "Healthy")
        self.assertEqual(health([{"type":"Synced", "status":"False"}], observed=2), "Degraded")
        self.assertEqual(health([{"type":"Synced", "status":"True"}, {"type":"Synced", "status":"False"}], observed=2), "Degraded")

if __name__ == "__main__": unittest.main()
