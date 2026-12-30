#!/usr/bin/env python3
"""Generate or check synthetic security-lab ConfigMaps, without cluster access."""
import argparse
import json
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "kubernetes/security-lab/configmaps.yaml"
NAMESPACE = "elastiflix-secure-lab"


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def configmap(name, data):
    return {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NAMESPACE}, "data": data}


def render():
    config = yaml.safe_load(read("kubernetes/elastic-stack/logstash-cm-config.yaml"))
    if not isinstance(config, dict) or not isinstance(config.get("data"), dict):
        raise ValueError("invalid source Logstash configuration")
    movies = {"id": "synthetic-lab-1", "title": "Synthetic Lab Movie", "vote_average": 7.5, "release_date": "2020-01-02"}
    resources = [
        configmap("security-lab-probe", {"readiness.sh": read("scripts/elasticsearch-secure-readiness.sh")}),
        configmap("security-lab-pipelines", {kind + ".conf": read("elk/logstash/pipeline-secure/" + kind + ".conf") for kind in ("movies", "logs")}),
        configmap("security-lab-logstash-config", {key: config["data"][key] for key in ("pipelines.yml", "logstash.yml")}),
        configmap("security-lab-templates", {kind + "-template.json": read("elk/logstash/templates/" + kind + "-template.json") for kind in ("movies", "logs")}),
        configmap("security-lab-synthetic-data", {"movies.ndjson": json.dumps(movies, separators=(",", ":")) + "\n"}),
    ]
    return "# GENERATED SECURITY-LAB CANDIDATE: synthetic data only, not deployment approval.\n" + yaml.safe_dump_all(
        resources, explicit_start=True, sort_keys=False, allow_unicode=True, width=1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the checked-in file differs; do not write")
    args = parser.parse_args()
    result = render()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != result:
            print("Security-lab ConfigMaps are missing or stale.", file=sys.stderr)
            return 1
        print("Security-lab ConfigMaps match local source files; no cluster was contacted.")
    else:
        with OUTPUT.open("w", encoding="utf-8", newline="\n") as file:
            file.write(result)
        print("Generated synthetic security-lab ConfigMaps; no cluster was contacted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
