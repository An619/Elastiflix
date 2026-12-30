"""Unit tests for the catalogue loader.

No real Elasticsearch (or even the elasticsearch/tqdm packages) is required:
the module is loaded with its heavy imports replaced by in-memory fakes.

Run locally with:
    coverage run --include="index-data.py" test_index_data.py
    coverage xml -o coverage-python.xml
"""
import gzip
import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest
import unittest.mock as mock


def fake_elasticsearch_module():
    mod = types.ModuleType("elasticsearch")

    class FakeIndices:
        def __init__(self, exists_result=False):
            self._exists = exists_result
            self.created = []
            self.deleted = []

        def exists(self, index):
            return self._exists

        def delete(self, index):
            self.deleted.append(index)

        def create(self, index, mappings):
            self.created.append((index, mappings))

    class FakeElasticsearch:
        exists_result = False
        last_instance = None

        def __init__(self, hosts, request_timeout):
            self.hosts = hosts
            self.request_timeout = request_timeout
            self.indices = FakeIndices(exists_result=FakeElasticsearch.exists_result)
            FakeElasticsearch.last_instance = self

    mod.Elasticsearch = FakeElasticsearch
    mod.helpers = types.SimpleNamespace(parallel_bulk=fake_parallel_bulk)
    return mod, FakeElasticsearch


def fake_tqdm_module():
    mod = types.ModuleType("tqdm")

    class FakeTqdm:
        def __init__(self, *args, **kwargs):
            self.total = kwargs.get("total")
            self.n = 0

        def update(self, n=1):
            self.n += n

    mod.tqdm = FakeTqdm
    return mod


parallel_bulk_calls = []


def fake_parallel_bulk(client, actions, chunk_size=500, raise_on_error=True):
    actions = list(actions)
    parallel_bulk_calls.append({"chunk_size": chunk_size, "count": len(actions), "raise_on_error": raise_on_error})
    for action in actions:
        yield True, action


_es_mod, FakeElasticsearch = fake_elasticsearch_module()
_tqdm_mod = fake_tqdm_module()


def load_module():
    spec = importlib.util.spec_from_file_location("index_data", "index-data.py")
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"elasticsearch": _es_mod, "tqdm": _tqdm_mod}):
        spec.loader.exec_module(mod)
    return mod


mod = load_module()


class LoaderSecurityOptionsTest(unittest.TestCase):
    def setUp(self):
        self.env = {"ES_SECURITY_MODE": "tls", "ES_API_KEY_FILE": mod.API_KEY_FILE, "ES_CA_FILE": mod.CA_FILE}
        self.context = mock.Mock(check_hostname=True, verify_mode=mod.ssl.CERT_REQUIRED)
        self.reader = mock.Mock(side_effect=lambda path, limit: "c3ludGhldGlj" if path == mod.API_KEY_FILE else "test-ca")

    def test_tls_config_uses_only_fixed_mounts_and_verified_context(self):
        with mock.patch.object(mod.ssl, "create_default_context", return_value=self.context) as context:
            options = mod.elasticsearch_options("https://es.example:9200", self.env, self.reader)
        self.assertEqual(options["api_key"], "c3ludGhldGlj")
        self.assertIs(options["ssl_context"], self.context)
        context.assert_called_once_with(cadata="test-ca")
        self.assertEqual(self.reader.call_args_list, [mock.call(mod.API_KEY_FILE, 4096), mock.call(mod.CA_FILE, 65536)])
        self.assertNotIn("verify_certs", options)  # no insecure override

    def test_tls_rejects_unsafe_hosts_before_reading_secrets(self):
        for host in ("http://es:9200", "https://u:p@es:9200", "https://es:99999", "https://es/a", "https://es/?x=1", "https://es/#x", "https://es:0", "https://es\n.example"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                mod.elasticsearch_options(host, self.env, self.reader)
        self.reader.assert_not_called()

    def test_tls_rejects_wrong_or_missing_mount_selection(self):
        for env in ({"ES_SECURITY_MODE": "tls"}, {**self.env, "ES_API_KEY_FILE": "/tmp/key"}, {**self.env, "ES_CA_FILE": "/tmp/ca"}, {**self.env, "ES_SECURITY_MODE": "TLS"}):
            with self.subTest(env=env), self.assertRaises(ValueError):
                mod.elasticsearch_options("https://es:9200", env, self.reader)
        self.reader.assert_not_called()

    def test_tls_rejects_missing_malformed_or_oversized_files_without_disclosing_contents(self):
        for value in ("", "abc def", "x" * 4097):
            with self.subTest(key=value[:8]), self.assertRaises(ValueError) as error:
                mod.elasticsearch_options("https://es:9200", self.env, lambda path, size: value)
            self.assertNotIn("abc def", str(error.exception))
        for error in (OSError("sensitive path"), UnicodeError("sensitive bytes")):
            with self.subTest(error=type(error)), self.assertRaisesRegex(ValueError, "mounts invalid or unavailable") as raised:
                mod.elasticsearch_options("https://es:9200", self.env, mock.Mock(side_effect=error))
            self.assertNotIn("sensitive", str(raised.exception))
        with self.assertRaisesRegex(ValueError, "mounts invalid or unavailable"):
            mod.elasticsearch_options("https://es:9200", self.env, lambda path, size: "key" if path == mod.API_KEY_FILE else "not a certificate")

    def test_tls_rejects_unverified_context_and_oversized_ca(self):
        self.context.check_hostname = False
        with mock.patch.object(mod.ssl, "create_default_context", return_value=self.context), self.assertRaises(ValueError):
            mod.elasticsearch_options("https://es:9200", self.env, self.reader)
        with self.assertRaises(ValueError):
            mod.elasticsearch_options("https://es:9200", self.env, lambda path, size: "key" if path == mod.API_KEY_FILE else "c" * 65537)

    def test_legacy_remains_explicitly_insecure_compatibility(self):
        self.assertEqual(mod.elasticsearch_options("http://example:9200", {}), {"hosts": "http://example:9200", "request_timeout": 300})



class ActionsGeneratorTest(unittest.TestCase):
    def test_derives_user_score_from_vote_average(self):
        docs = list(mod.actions_generator([{"id": 1, "title": "A", "vote_average": 6.5}], "idx"))
        self.assertEqual(docs[0]["user_score"], 6.5)

    def test_existing_user_score_is_not_overwritten(self):
        docs = list(mod.actions_generator([{"id": 1, "user_score": 9.9, "vote_average": 1.0}], "idx"))
        self.assertEqual(docs[0]["user_score"], 9.9)

    def test_missing_vote_average_stays_missing(self):
        docs = list(mod.actions_generator([{"id": 1, "title": "A"}], "idx"))
        self.assertNotIn("user_score", docs[0])

    def test_id_is_stringified_for_keyword_mapping(self):
        docs = list(mod.actions_generator([{"id": 341689}], "idx"))
        self.assertEqual(docs[0]["id"], "341689")
        self.assertIsInstance(docs[0]["id"], str)

    def test_non_numeric_vote_average_is_ignored(self):
        docs = list(mod.actions_generator([{"id": 2, "vote_average": "n/a"}], "idx"))
        self.assertNotIn("user_score", docs[0])

    def test_index_routing_fields(self):
        docs = list(mod.actions_generator([{"id": 7}], "my-index"))
        self.assertEqual(docs[0]["_index"], "my-index")
        self.assertEqual(docs[0]["_id"], "7")


def run_main(movies=None):
    """Execute index-data.py's main() inside a temp data folder; returns stdout."""
    with tempfile.TemporaryDirectory() as tmp:
        template = {"template": {"mappings": {"properties": {"title": {"type": "text"}}}}}
        template_path = os.path.join(tmp, "template.json")
        with open(template_path, "w", encoding="utf-8") as fh:
            json.dump(template, fh)
        data_dir = os.path.join(tmp, "movies")
        os.makedirs(data_dir)
        if movies is None:
            movies = [
                {"id": 1, "title": "Heat", "vote_average": 8.3},
                {"id": 2, "title": "Alien", "vote_average": 8.5},
            ]
        with gzip.open(os.path.join(data_dir, "movies.json.gz"), "wt", encoding="utf-8") as fh:
            json.dump(movies, fh)

        argv = [
            "index-data.py",
            "--es_host", "http://fake:9200",
            "--index_name", "test-index",
            "--template_path", template_path,
            "--data_folder", data_dir,
        ]
        from io import StringIO
        buf = StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch("sys.stdout", buf):
            mod.main()
        return buf.getvalue()


class MainTest(unittest.TestCase):
    def test_main_passes_security_options_to_client(self):
        options = {"hosts": "https://synthetic.example", "request_timeout": 300, "api_key": "synthetic"}
        fake = FakeElasticsearch(hosts="fake", request_timeout=300)
        with mock.patch.object(mod, "elasticsearch_options", return_value=options) as factory, \
             mock.patch.object(mod, "Elasticsearch", return_value=fake) as client:
            run_main()
        factory.assert_called_once_with("http://fake:9200")
        client.assert_called_once_with(**options)

    def test_existing_index_is_never_deleted_or_recreated(self):
        FakeElasticsearch.exists_result = True
        try:
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                run_main()
            self.assertEqual(FakeElasticsearch.last_instance.indices.deleted, [])
            self.assertEqual(FakeElasticsearch.last_instance.indices.created, [])
        finally:
            FakeElasticsearch.exists_result = False

    def test_invalid_dataset_is_rejected_before_index_creation(self):
        for movies in ([], [{"title": "missing id"}], [{"id": True}], [{"id": 1}, {"id": "1"}]):
            with self.subTest(movies=movies), self.assertRaises(ValueError):
                run_main(movies)
            self.assertEqual(FakeElasticsearch.last_instance.indices.created, [])
            self.assertEqual(FakeElasticsearch.last_instance.indices.deleted, [])

    def test_bulk_failure_and_missing_result_never_report_success(self):
        def failing_bulk(client, actions, **kwargs):
            docs = list(actions)
            yield True, docs[0]
            yield False, {"error": "sensitive content not logged"}

        def incomplete_bulk(client, actions, **kwargs):
            docs = list(actions)
            yield True, docs[0]

        for implementation in (failing_bulk, incomplete_bulk):
            with self.subTest(implementation=implementation.__name__), \
                 mock.patch.object(mod.helpers, "parallel_bulk", implementation), \
                 self.assertRaisesRegex(RuntimeError, "incomplete"):
                run_main()
            self.assertEqual(FakeElasticsearch.last_instance.indices.deleted, [])

    def test_index_created_by_another_process_is_not_deleted(self):
        indices_type = type(FakeElasticsearch(hosts="fake", request_timeout=1).indices)
        with mock.patch.object(indices_type, "create", side_effect=RuntimeError("already exists")):
            with self.assertRaisesRegex(RuntimeError, "already exists"):
                run_main()
        self.assertEqual(FakeElasticsearch.last_instance.indices.deleted, [])

    def test_main_creates_index_and_bulks_documents(self):
        out = run_main()
        self.assertIn("Creating index", out)
        self.assertIn("All tasks completed successfully.", out)
        self.assertEqual(parallel_bulk_calls[-1]["count"], 2)
        self.assertEqual(parallel_bulk_calls[-1]["chunk_size"], 500)
        self.assertFalse(parallel_bulk_calls[-1]["raise_on_error"])


if __name__ == "__main__":
    unittest.main()
