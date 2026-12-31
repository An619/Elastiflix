"""Mocked harness tests; no Docker or TLS connection is made."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import zipfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("tls_drill",HERE/"integration-rabbitmq-tls-docker.py")
drill=importlib.util.module_from_spec(spec);spec.loader.exec_module(drill)

class RabbitTLSDrill(unittest.TestCase):
    def run_fake(self, fail_node=False, wrong_ip=False):
        ids={"cert":"a"*64,"broker":"b"*64,"net":"c"*64}; state={};calls=[]
        def docker(args,timeout=60):
            calls.append(args)
            if args[0]=="version": return "28.0.0"
            if args[0]=="create":
                name=args[args.index("--name")+1];suffix=name[-32:];state["suffix"]=suffix
                if "--entrypoint" in args:
                    self.assertEqual(args[args.index("--network")+1],"none");return ids["cert"]
                state["broker_name"]=name
                self.assertIn("127.0.0.1::5671",args);self.assertEqual(args[args.index("--network")+1],ids["net"])
                return ids["broker"]
            if args[:2]==["network","create"]: return ids["net"]
            if args[:2]==["start","-a"] or args[:2]==["start",ids["broker"]]: return ""
            if args[0]=="cp" and args[1]==ids["cert"]+":/tmp/broker.zip":
                with zipfile.ZipFile(args[2],"w") as archive:
                    archive.writestr("synthetic-broker/synthetic-broker.crt","-----BEGIN CERTIFICATE-----\nsynthetic")
                    archive.writestr("synthetic-broker/synthetic-broker.key","synthetic-key")
                return ""
            if args[0]=="cp": return ""
            if args==["inspect",ids["broker"]]:
                return json.dumps([{"Id":ids["broker"],"Name":"/"+state["broker_name"],"Config":{"Labels":{drill.LABEL:state["suffix"]}},
                    "NetworkSettings":{"Ports":{"5671/tcp":[{"HostIp":"0.0.0.0" if wrong_ip else "127.0.0.1","HostPort":"12345"}]}}}])
            if args[:2]==["inspect","--format"] or args[:3]==["network","inspect","--format"]: return state["suffix"]
            if args[:2]==["rm","--force"] or args[:2]==["network","rm"]: return ""
            self.fail("unexpected Docker operation")
        def node(args,**kwargs):
            payload=json.loads(kwargs["input"])
            self.assertEqual(payload["port"],12345);self.assertRegex(payload["user"],r"^test_[0-9a-f]{32}$")
            self.assertRegex(payload["password"],r"^[0-9a-f]{64}$");self.assertIn("BEGIN CERTIFICATE",payload["ca"])
            return subprocess.CompletedProcess(args,1 if fail_node else 0,"synthetic output","private detail")
        out=io.StringIO()
        with patch.object(drill.base.local,"require_local_docker"),patch.object(drill.base,"docker",side_effect=docker), \
             patch.object(drill.subprocess,"run",side_effect=node),contextlib.redirect_stdout(out):
            if fail_node or wrong_ip:
                with self.assertRaises(RuntimeError):drill.main()
            else:drill.main()
        for key in ("cert","broker"):
            self.assertIn(["rm","--force",ids[key]],calls)
        self.assertIn(["network","rm",ids["net"]],calls)
        self.assertNotIn("private detail",out.getvalue())
        return calls
    def test_only_created_resources_are_used_and_cleaned(self):self.run_fake()
    def test_failed_client_still_cleans(self):self.run_fake(fail_node=True)
    def test_nonloopback_binding_refused_and_cleaned(self):self.run_fake(wrong_ip=True)

if __name__=="__main__":unittest.main()
