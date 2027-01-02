"""Static synthetic checks only; this is not runtime or cloud validation."""
import importlib.util
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parent.parent
STAGING = ROOT / "kubernetes/security-staging"
spec = importlib.util.spec_from_file_location("security_staging", ROOT / "scripts/generate-security-staging.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)


def docs(name):
    return list(yaml.safe_load_all((STAGING / name).read_text(encoding="utf-8")))


def resource(objects, kind, name):
    found=[x for x in objects if x.get("kind")==kind and x.get("metadata",{}).get("name")==name]
    if len(found)!=1: raise AssertionError("ambiguous resource")
    return found[0]


class SecureStagingCandidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workloads=docs("workloads.yaml");cls.configmaps=docs("configmaps.yaml");cls.policies=docs("network-policy.yaml")

    def test_generated_content_matches_reviewed_source(self):
        for name, data in generator.render().items():
            self.assertEqual((STAGING / name).read_text(encoding="utf-8"),data)

    def test_scoped_unwired_and_no_public_resources_or_secret_values(self):
        self.assertEqual(docs("kustomization.yaml")[0]["resources"],["workloads.yaml","configmaps.yaml","network-policy.yaml"])
        for item in self.workloads+self.configmaps+self.policies:
            self.assertEqual(item["metadata"]["namespace"],"elastiflix-secure-staging")
            self.assertIn(item["kind"],{"Deployment","StatefulSet","Service","ServiceAccount","ConfigMap","NetworkPolicy","Job"})
            if item["kind"]=="Service":
                self.assertNotIn(item["spec"].get("type"), ("NodePort","LoadBalancer","ExternalName"))
                self.assertNotIn("externalIPs",item["spec"])
        for argo in (ROOT/"kubernetes").glob("argocd*.yaml"):
            self.assertNotIn("security-staging",argo.read_text(encoding="utf-8"))

    def test_secure_stateful_es_isolated_with_retained_synthetic_claim(self):
        es=resource(self.workloads,"StatefulSet","elasticsearch"); spec=es["spec"]
        self.assertEqual(spec["serviceName"],"elasticsearch-peers")
        self.assertEqual(spec["persistentVolumeClaimRetentionPolicy"],{"whenDeleted":"Retain","whenScaled":"Retain"})
        self.assertEqual(spec["volumeClaimTemplates"][0]["metadata"]["name"],"data")
        self.assertFalse(any(v["name"]=="data" for v in spec["template"]["spec"]["volumes"]))
        env={x["name"]:x.get("value") for x in spec["template"]["spec"]["containers"][0]["env"]}
        for key in ("xpack.security.enabled","xpack.security.http.ssl.enabled","xpack.security.transport.ssl.enabled"):
            self.assertEqual(env[key],"true")
        self.assertEqual(env["discovery.type"],"single-node")
        self.assertEqual(resource(self.workloads,"Service","elasticsearch-peers")["spec"]["clusterIP"],"None")

    def test_clients_are_https_and_images_block_execution_until_reviewed(self):
        for name in ("frontend","backend"):
            obj=resource(self.workloads,"Deployment",name)
            image=obj["spec"]["template"]["spec"]["containers"][0]["image"]
            self.assertEqual(image,f"invalid.invalid/elastiflix/{name}:review-required")
        for name, variable in (("backend","ES_HOST"),("kibana","ELASTICSEARCH_HOSTS"),("logstash","ES_HOST")):
            pod=resource(self.workloads,"Deployment",name)["spec"]["template"]["spec"]
            self.assertFalse(pod["automountServiceAccountToken"])
            env={x["name"]:x.get("value") for x in pod["containers"][0]["env"]}
            self.assertEqual(env[variable],"https://elasticsearch:9200")
        backend=resource(self.workloads,"Deployment","backend")["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(backend["readinessProbe"]["httpGet"]["path"],"/readyz")
        self.assertEqual(backend["livenessProbe"]["httpGet"]["path"],"/healthz")

    def test_workers_are_dormant_with_dedicated_service_accounts_and_no_credentials(self):
        for name, enabled, command in (("event-consumer", "EVENT_CONSUMER_ENABLED", "src/eventConsumerMain.js"),
                                       ("event-replay", "EVENT_REPLAY_ENABLED", "src/eventReplayMain.js")):
            job=resource(self.workloads,"Job",name)
            self.assertEqual(job["apiVersion"],"batch/v1")
            self.assertTrue(job["spec"]["suspend"])
            self.assertEqual(job["spec"]["backoffLimit"],0)
            self.assertEqual(job["spec"]["parallelism"],1)
            self.assertEqual(job["spec"]["completions"],1)
            pod=job["spec"]["template"]["spec"]
            self.assertEqual(pod["restartPolicy"],"Never")
            self.assertEqual(pod["serviceAccountName"],"secure-staging-"+name)
            self.assertFalse(pod["automountServiceAccountToken"])
            account=resource(self.workloads,"ServiceAccount","secure-staging-"+name)
            self.assertFalse(account["automountServiceAccountToken"])
            self.assertNotIn("annotations",account["metadata"])
            container=pod["containers"][0]
            self.assertEqual(container["image"],"invalid.invalid/elastiflix/backend:review-required")
            self.assertEqual(container["command"],["node",command])
            env={entry["name"]:entry["value"] for entry in container["env"]}
            self.assertEqual(env[enabled],"false")
            self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
            self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
            self.assertEqual(container["volumeMounts"][0]["mountPath"],"/run/secrets/elastiflix")
            self.assertTrue(container["volumeMounts"][0]["readOnly"])
            sources=pod["volumes"][0]["projected"]["sources"]
            self.assertTrue(all("secret" in source for source in sources))
        consumer=resource(self.workloads,"Job","event-consumer")["spec"]["template"]["spec"]
        projected={item["path"] for source in consumer["volumes"][0]["projected"]["sources"] for item in source["secret"]["items"]}
        self.assertEqual(projected,{"event-consumer-es-api-key","event-consumer-rabbitmq-password",
                                    "elasticsearch-http-ca.crt","rabbitmq-ca.crt"})
        replay=resource(self.workloads,"Job","event-replay")["spec"]["template"]["spec"]
        projected={item["path"] for source in replay["volumes"][0]["projected"]["sources"] for item in source["secret"]["items"]}
        self.assertEqual(projected,{"event-replay-rabbitmq-password","rabbitmq-ca.crt"})
        self.assertIn("secure-staging-consumer-to-es",{p["metadata"]["name"] for p in self.policies})
        self.assertIn("secure-staging-es-from-consumer",{p["metadata"]["name"] for p in self.policies})

    def test_smoke_frontend_backend_flow_is_explicitly_scoped(self):
        policies={x["metadata"]["name"]:x for x in self.policies}
        for name in ("secure-staging-default-deny","secure-staging-frontend-from-smoke",
                     "secure-staging-smoke-to-frontend","secure-staging-frontend-to-backend",
                     "secure-staging-backend-from-frontend"):
            self.assertIn(name,policies)
        ingress=policies["secure-staging-frontend-from-smoke"]["spec"]["ingress"][0]
        self.assertEqual(ingress["from"][0]["podSelector"]["matchLabels"],{"app":"staging-smoke"})
        self.assertEqual(ingress["ports"][0]["port"],8080)

if __name__=="__main__":unittest.main()
