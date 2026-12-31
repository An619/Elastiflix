import contextlib
import io
import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import security_event_replay_drill as replay


class ReplayDrillTests(unittest.TestCase):
    def fake_adapter(self, bad_label=False):
        calls=[]; state={}; cid="a"*64
        def docker(args, timeout=60):
            calls.append(args)
            if args[0]=="create":
                state["name"]=args[args.index("--name")+1]
                state["suffix"]=args[args.index("--label")+1].split("=")[1]
                self.assertEqual(args[args.index("--network")+1],"network-id")
                self.assertIn("127.0.0.1::5672",args)
                return cid
            if args==["start",cid] or args==["rm","--force",cid]: return ""
            if args==["inspect",cid]:
                return json.dumps([{"Id":cid,"Name":"/"+state["name"],"Config":{"Labels":{replay.LABEL:state["suffix"]}},
                    "NetworkSettings":{"Ports":{"5672/tcp":[{"HostIp":"127.0.0.1","HostPort":"12346"}]}}}])
            if args[:2]==["inspect","--format"]: return "wrong" if bad_label else state["suffix"]
            self.fail("unexpected Docker command")
        def loopback(bindings):
            self.assertEqual(bindings[0]["HostIp"],"127.0.0.1");return 12346
        return SimpleNamespace(docker=docker,identifier=lambda x:x,local=SimpleNamespace(loopback_port=loopback)),calls,cid

    def test_combined_drill_uses_only_created_broker_and_synthetic_stdin(self):
        adapter,calls,cid=self.fake_adapter(); suffix="b"*32; index="elastiflix-search-events-v1-"+suffix
        def node(args,**kwargs):
            config=json.loads(kwargs["input"])
            self.assertEqual(config["index"],index);self.assertEqual(config["esPort"],12345);self.assertEqual(config["rabbitPort"],12346)
            self.assertEqual(config["apiKey"],"synthetic-key");self.assertNotIn(config["password"],str(args))
            return subprocess.CompletedProcess(args,0,"PASS synthetic\n","")
        with patch.object(replay.event_index,"prepare",return_value=(index,"synthetic-key")) as prep, \
                patch.object(replay.event_index,"verify_count") as count, patch.object(replay.subprocess,"run",side_effect=node), contextlib.redirect_stdout(io.StringIO()):
            replay.run(adapter,b"synthetic-ca",12345,"network-id",suffix,"https://127.0.0.1:12345",None,"admin")
        prep.assert_called_once();self.assertEqual(count.call_args.args[-1],1)
        self.assertIn(["rm","--force",cid],calls)

    def test_failed_client_still_cleans_broker_and_hides_error(self):
        adapter,calls,cid=self.fake_adapter(); suffix="b"*32
        with patch.object(replay.event_index,"prepare",return_value=("elastiflix-search-events-v1-"+suffix,"synthetic-key")), \
                patch.object(replay.subprocess,"run",return_value=subprocess.CompletedProcess([],1,"private","private")), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError) as error:
                replay.run(adapter,b"synthetic-ca",12345,"network-id",suffix,"https://127.0.0.1:12345",None,"admin")
        self.assertNotIn("private",str(error.exception));self.assertIn(["rm","--force",cid],calls)

    def test_label_mismatch_refuses_cleanup(self):
        adapter,calls,cid=self.fake_adapter(True);suffix="b"*32
        with patch.object(replay.event_index,"prepare",return_value=("elastiflix-search-events-v1-"+suffix,"synthetic-key")), \
                patch.object(replay.subprocess,"run",return_value=subprocess.CompletedProcess([],1,"","")), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError,"cleanup failed"):
                replay.run(adapter,b"synthetic-ca",12345,"network-id",suffix,"https://127.0.0.1:12345",None,"admin")
        self.assertNotIn(["rm","--force",cid],calls)

    def test_invalid_suffix_is_rejected_before_any_setup(self):
        with patch.object(replay.event_index,"prepare") as prepare:
            with self.assertRaises(RuntimeError): replay.run(None,b"x",12345,"net","../private","base",None,"admin")
            prepare.assert_not_called()


if __name__=="__main__":unittest.main()
