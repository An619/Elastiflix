#!/usr/bin/env python3
"""Disposable synthetic RabbitMQ TLS test. No AWS, live broker or existing data."""
import importlib.util
import json
import re
import secrets
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location("rabbit_drill",ROOT/"data-loader/integration-rabbitmq-docker.py")
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
LABEL="elastiflix.disposable-rabbitmq-tls-test"
ES_IMAGE="docker.elastic.co/elasticsearch/elasticsearch:9.1.0"
RABBIT_IMAGE="rabbitmq:4.1"
# Only these fixed, payload-free child messages may be surfaced.
PASS_LINES = frozenset({
    "PASS: private-CA AMQPS confirmed a synthetic event; wrong CA, hostname and credentials were rejected.",
    "PASS: replay and consumer used AMQPS; a synthetic live event and replay produced one fake-index record.",
})
STAGES = frozenset({"input", "broker_connection", "publisher_setup", "publish_confirm", "wrong_ca", "wrong_hostname",
                    "wrong_credentials", "replay_configuration", "archive", "replay_scan", "replay_drain",
                    "consumer_configuration", "consumer_startup", "consumer_processing", "consumer_shutdown", "consumer_verification"})


def report_client(result):
    """Expose only fixed messages and an allowlisted stage, never raw output."""
    passed = {line for line in result.stdout.splitlines() if line in PASS_LINES}
    for line in sorted(passed):
        print(line, flush=True)
    if result.returncode:
        stage = "unknown"
        for line in result.stderr.splitlines():
            match = re.fullmatch(r"FAIL: AMQPS_STAGE=([a-z_]+); credentials and error details suppressed\.", line)
            if match and match.group(1) in STAGES:
                stage = match.group(1)
                break
        raise RuntimeError("Synthetic AMQPS test failed at stage " + stage + "; raw errors and credentials suppressed.")
    if passed != PASS_LINES:
        raise RuntimeError("Synthetic AMQPS test did not report both expected checks; raw output suppressed.")


def main():
    base.local.require_local_docker()
    base.catalog.check_docker_version(base.docker(["version","--format","{{.Server.Version}}"],15))
    if not (ROOT/"backend/node_modules/amqplib").is_dir(): raise RuntimeError("Install backend dependencies with npm ci first.")
    suffix=uuid.uuid4().hex
    names={k:"elastiflix-rabbitmq-tls-"+k+"-"+suffix for k in ("cert","broker","net")}
    label=LABEL+"="+suffix
    certgen=broker=network=None
    user,password="test_"+suffix,secrets.token_hex(32)
    print("Disposable resources: "+", ".join(names.values()),flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix="elastiflix-rabbitmq-tls-") as directory:
            temp=Path(directory)
            certgen=base.validate_id(base.docker(["create","--name",names["cert"],"--label",label,"--network","none",
                "--entrypoint","/usr/share/elasticsearch/bin/elasticsearch-certutil",ES_IMAGE,"cert","--self-signed","--pem",
                "--name","synthetic-broker","--ip","127.0.0.1","--dns","broker.test","--days","2","--out","/tmp/broker.zip"],600))
            base.docker(["start","-a",certgen],180)
            base.docker(["cp",certgen+":/tmp/broker.zip",str(temp/"certs.zip")])
            with zipfile.ZipFile(temp/"certs.zip") as archive:
                cert=archive.read("synthetic-broker/synthetic-broker.crt")
                key=archive.read("synthetic-broker/synthetic-broker.key")
            certdir=temp/"security-certs";certdir.mkdir()
            (certdir/"server.crt").write_bytes(cert);(certdir/"server.key").write_bytes(key)
            # Only this synthetic short-lived key is made container-readable.
            (certdir/"server.key").chmod(0o644)
            config=temp/"rabbitmq.conf"
            config.write_text("listeners.tcp = none\nlisteners.ssl.default = 5671\n"
                "ssl_options.certfile = /etc/rabbitmq/security-certs/server.crt\n"
                "ssl_options.keyfile = /etc/rabbitmq/security-certs/server.key\n"
                "ssl_options.verify = verify_none\nssl_options.fail_if_no_peer_cert = false\n",encoding="utf-8",newline="\n")
            network=base.validate_id(base.docker(["network","create","--driver","bridge","--label",label,names["net"]]))
            broker=base.validate_id(base.docker(["create","--name",names["broker"],"--label",label,"--network",network,
                "--publish","127.0.0.1::5671","--env","RABBITMQ_DEFAULT_USER="+user,
                "--env","RABBITMQ_DEFAULT_PASS="+password,RABBIT_IMAGE],600))
            base.docker(["cp",str(certdir),broker+":/etc/rabbitmq/"],60)
            base.docker(["cp",str(config),broker+":/etc/rabbitmq/rabbitmq.conf"],60)
            base.docker(["start",broker],60)
            info=json.loads(base.docker(["inspect",broker],15))[0]
            if info.get("Id")!=broker or info.get("Name")!="/"+names["broker"] or info.get("Config",{}).get("Labels",{}).get(LABEL)!=suffix:
                raise RuntimeError("Disposable broker identity mismatch.")
            port=base.local.loopback_port(info["NetworkSettings"]["Ports"]["5671/tcp"])
            payload=json.dumps({"port":port,"user":user,"password":password,"ca":cert.decode("ascii")})
            try:
                result=subprocess.run(["node",str(ROOT/"backend/test-support/rabbitmq-tls-local-drill.js")],
                    input=payload,capture_output=True,text=True,timeout=180,cwd=ROOT/"backend")
            except (OSError,subprocess.SubprocessError):
                raise RuntimeError("Synthetic AMQPS client failed or timed out.") from None
            report_client(result)
            print("LIMITS: single-node broker, in-memory fake S3 and ES only; no client certificates, real S3/ES, Kubernetes, AWS or retention proof.",flush=True)
    finally:
        failures=[]
        for cid,name in ((broker,"broker"),(certgen,"cert")):
            if cid:
                try:
                    actual=base.docker(["inspect","--format",'{{ index .Config.Labels "'+LABEL+'" }}',cid],15)
                    if actual!=suffix: raise RuntimeError("label mismatch")
                    base.docker(["rm","--force",cid],60)
                except RuntimeError: failures.append(name)
        if network:
            try:
                actual=base.docker(["network","inspect","--format",'{{ index .Labels "'+LABEL+'" }}',network],15)
                if actual!=suffix: raise RuntimeError("label mismatch")
                base.docker(["network","rm",network],60)
            except RuntimeError: failures.append("network")
        if failures: raise RuntimeError("CLEANUP FAILED: inspect printed disposable resources: "+", ".join(failures))
        print("Removed created disposable resources.",flush=True)


if __name__=="__main__":
    try: main()
    except (RuntimeError,KeyError,ValueError,IndexError,OSError,zipfile.BadZipFile) as error:
        print("FAIL: "+str(error),file=sys.stderr);sys.exit(1)
