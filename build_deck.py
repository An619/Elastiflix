#!/usr/bin/env python3
"""Build the Elastiflix interview deck as a .pptx with screenshots embedded.

Nothing here is published. Output: docs/decks/elastiflix-deck.pptx
"""
from __future__ import annotations


def _require_evidence_review():
    """Fail closed until every image, caption, note and redaction is reviewed."""
    raise SystemExit(
        "Deck generation is disabled: the legacy deck contains mismatched "
        "captions and potentially unredacted screenshots. See "
        "docs/decks/README.md; review and correct the builder before use."
    )


# Fail before loading optional dependencies or touching any output file.
if __name__ == "__main__":
    _require_evidence_review()

import os
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).parent
SHOTS = ROOT / "docs" / "decks" / "screenshots"
OUT = ROOT / "docs" / "decks" / "elastiflix-deck.pptx"

# Palette (matches the dark navy deck)
BG = RGBColor(0x13, 0x18, 0x20)
CREAM = RGBColor(0xEA, 0xEB, 0xEE)
GREY = RGBColor(0xB8, 0xBA, 0xC9)
CYAN = RGBColor(0x39, 0xC3, 0xE8)
DIM = RGBColor(0x8A, 0x8F, 0xA0)

TITLE_FONT = "Segoe UI Semibold"
BODY_FONT = "Segoe UI"

W, H = Inches(13.333), Inches(7.5)


def blank(prs):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = BG
    return s


def textbox(slide, x, y, w, h, text, font=BODY_FONT, size=16, color=GREY,
            bold=False, align=PP_ALIGN.LEFT, line=1.25, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ln
        p.alignment = align
        p.line_spacing = line
        for r in p.runs:
            r.font.name = font
            r.font.size = Pt(size)
            r.font.bold = bold
            r.font.color.rgb = color
    return tb


def rule(slide, x, y, w, h, color=CYAN):
    from pptx.enum.shapes import MSO_SHAPE
    sh = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = color
    sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


def title_slide(slide, title, kicker=None):
    rule(slide, Inches(0.5), Inches(0.42), Inches(1.3), Pt(4))
    y = Inches(0.62)
    if kicker:
        textbox(slide, Inches(0.5), y, Inches(12.3), Inches(0.3), kicker.upper(),
                font=TITLE_FONT, size=11, color=CYAN, bold=True)
        y = Inches(0.92)
    textbox(slide, Inches(0.5), y, Inches(12.3), Inches(0.9), title,
            font=TITLE_FONT, size=30, color=CREAM, bold=True, line=1.0)


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def page_no(slide, n, total):
    textbox(slide, Inches(12.1), Inches(7.02), Inches(0.9), Inches(0.25),
            f"{n} / {total}", font=BODY_FONT, size=9, color=DIM, align=PP_ALIGN.RIGHT)


def fit(image_path, box_x, box_y, box_w, box_h):
    """Return (x, y, w, h) fitting the image inside the box, centred, 16:9-safe."""
    with Image.open(image_path) as im:
        iw, ih = im.size
    scale = min(box_w / iw, box_h / ih)
    w, h = int(iw * scale), int(ih * scale)
    x = box_x + (box_w - w) // 2
    y = box_y + (box_h - h) // 2
    return x, y, w, h


def image_slide(prs, n, total, title, img, caption, note, kicker=None):
    s = blank(prs)
    title_slide(s, title, kicker)
    path = SHOTS / img
    assert path.exists(), f"missing screenshot: {path}"
    bx, by = Inches(0.5), Inches(1.5)
    bw, bh = Inches(12.33), Inches(4.85)
    x, y, w, h = fit(path, bx, by, bw, bh)
    s.shapes.add_picture(str(path), Emu(x), Emu(y), Emu(w), Emu(h))
    # thin frame
    from pptx.enum.shapes import MSO_SHAPE
    fr = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(x), Emu(y), Emu(w), Emu(h))
    fr.fill.background()
    fr.line.color.rgb = RGBColor(0x2A, 0x33, 0x42)
    fr.line.width = Pt(0.75)
    fr.shadow.inherit = False
    textbox(s, Inches(0.5), Inches(6.52), Inches(12.33), Inches(0.5), caption,
            font=BODY_FONT, size=10.5, color=GREY, line=1.15)
    notes(s, note)
    page_no(s, n, total)
    return s


def content_slide(prs, n, total, title, body, note, kicker=None, size=15.5):
    s = blank(prs)
    title_slide(s, title, kicker)
    textbox(s, Inches(0.5), Inches(1.55), Inches(12.33), Inches(5.2), body,
            font=BODY_FONT, size=size, color=GREY, line=1.32)
    notes(s, note)
    page_no(s, n, total)
    return s


def build():
    _require_evidence_review()
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    total = 20

    # 1 ─ title
    s = blank(prs)
    rule(s, Inches(0.9), Inches(2.05), Inches(1.6), Pt(5))
    textbox(s, Inches(0.9), Inches(2.35), Inches(11.5), Inches(1.1), "ELASTIFLIX",
            font=TITLE_FONT, size=54, color=CREAM, bold=True)
    textbox(s, Inches(0.9), Inches(3.5), Inches(11.5), Inches(0.5),
            "End-to-End DevOps, DevSecOps and GitOps Implementation",
            font=BODY_FONT, size=21, color=GREY)
    textbox(s, Inches(0.9), Inches(4.3), Inches(11.5), Inches(1.2),
            "A React + Node.js movie search application, containerised, security-scanned,\n"
            "deployed to Kubernetes by GitOps, and monitored with Prometheus and the ELK stack.",
            font=BODY_FONT, size=15, color=DIM, line=1.4)
    textbox(s, Inches(0.9), Inches(6.15), Inches(11.5), Inches(0.4),
            "github.com/An619/Elastiflix", font=BODY_FONT, size=13, color=CYAN)
    notes(s, "OPENING (30 seconds).\n\n"
             "\"Hi, I'm [name]. I've built Elastiflix: a movie search application. It looks simple - "
             "you type a film, you get results. Behind it is the whole DevOps stack: containers, "
             "Kubernetes, a reviewed pipeline with six security workflows, GitOps, infrastructure as code, "
             "and monitoring.\n\n"
             "I'll be precise about scope. The local Kubernetes path is verified end to end. "
             "The AWS infrastructure is built and destroyed cleanly. The application tier on AWS is not "
             "finished, and I'll show you exactly where that line is.\n\n"
             "So: what it does, how it's built, how it's delivered, and what's honestly still open.\"")
    page_no(s, 1, total)

    # 2 ─ problem
    content_slide(prs, 2, total, "The problem this project solves",
        "A normal database answers \"give me row ID 42\". It is poor at \"find films that feel like The Matrix\".\n"
        "Search needs ranking, partial words, facets and typo tolerance. A relational database does that slowly and badly.\n\n"
        "The real problem is not the search code. It is getting that code from a laptop to a cluster safely,\n"
        "repeatably, and without secrets in Git.\n\n"
        "So Elastiflix is really two projects: a search app, and the delivery pipeline that ships it.\n\n"
        "SAY THIS: \"The business problem is fast movie search. The engineering problem is shipping it safely - "
        "that is the DevOps half.\"",
        "WHAT TO SAY (about 60 seconds).\n\n"
        "\"The problem I picked is deliberately boring, because boring is honest.\n\n"
        "But the interesting part is not the app. If I hand a developer a laptop and say 'make this work', "
        "they will. Give it to a second developer and it will not work. That is the real problem: the work "
        "lives in someone's head, not in the repository.\n\n"
        "The goal was to take every undocumented step and turn it into a file that is committed, reviewed, "
        "and can be run again by anyone.\"\n\n"
        "TERM: DevOps = putting build, test and deploy steps into code so they run the same way every time.")

    # 3 ─ user journey
    content_slide(prs, 3, total, "What the user actually does",
        "1  User opens elastiflix.local. NGINX Ingress routes the request to the frontend pod.\n"
        "2  Frontend is React 18 served by nginx-unprivileged on port 8080 as a non-root user.\n"
        "3  User types \"matrix\". The browser calls POST /api/search on the same origin; nginx proxies /api to backend:17700.\n"
        "4  Backend (Node 22, Express) builds an Elasticsearch query and returns JSON.\n"
        "5  Redis caches the response. A search event is published to RabbitMQ.\n"
        "6  Four search modes exist: lexical (BM25), semantic (ELSER), hybrid, and rerank.\n\n"
        "SAY THIS: \"One search box. Underneath: an ingress, a React frontend, a Node backend, Redis caching, "
        "and four different search strategies.\"",
        "WHAT TO SAY (about 75 seconds). Walk left to right and point at the screen.\n\n"
        "\"The semantic route calls ELSER - Elastic's built-in machine-learning model - over the plot field. "
        "There is also a rerank route, a hybrid route, and an autocomplete endpoint. Each is its own URL, "
        "so I can test them one at a time with curl.\n\n"
        "Elasticsearch holds the index. Redis caches. RabbitMQ carries events. The data loader is a separate "
        "Python job, not part of the request path.\n\n"
        "Every service exposes metrics and a health endpoint. That matters later: the health endpoint is what "
        "Kubernetes uses to decide if a pod may receive traffic.\"\n\n"
        "HONEST NOTE: semantic and hybrid routes respond, but result quality is not measured.")

    # 4 ─ three-tier
    content_slide(prs, 4, total, "Three-tier architecture",
        "TIER 1  Presentation  -  React 18 SPA served by nginx, port 8080, non-root\n"
        "                      -> HTTP, /api proxied to the backend service\n"
        "TIER 2  Application   -  Node.js 22 + Express, port 17700\n"
        "                      exposes /api/search, /api/semantic/search, /api/hybrid/search,\n"
        "                      /api/rerank/search, /api/autocomplete, /healthz, /metrics\n"
        "                      -> Elasticsearch query DSL\n"
        "TIER 3  Data          -  Elasticsearch 9.1 (search) - Redis 7 (cache) - RabbitMQ 3 (events)\n\n"
        "WHY THIS SHAPE: each tier scales and fails independently. The frontend and backend are stateless;\n"
        "only the data tier holds state.\n\n"
        "SAY THIS: \"Classic three tiers. The important part is that tiers 2 and 3 are separate, so a slow "
        "search does not take the website down.\"",
        "WHAT TO SAY (about 60 seconds).\n\n"
        "\"Three separate container images, three separate lifecycles, three separate reasons to scale.\n\n"
        "The frontend is stateless. Throw a hundred of them at it and nothing breaks. The backend is stateless "
        "too, but it talks to stateful things. The data tier - Elasticsearch, Redis, RabbitMQ - must not lose data.\n\n"
        "That distinction drives almost every decision later. Stateless things can be rolled out ten percent at "
        "a time. Stateful things need a disk that follows them.\"\n\n"
        "TERM: stateless = nothing important kept in memory, so any copy can serve any request. "
        "Stateful = it owns data on disk.")

    # 5 ─ project architecture (image)
    image_slide(prs, 5, total, "Project architecture", "arch-eks-target.png",
        "Build & secure -> deliver by GitOps -> run on Kubernetes. The same three stages on Minikube and the AWS EKS target.\n"
        "The application tier is verified on Minikube; the AWS path is built but not verified end to end.",
        "WHAT TO SAY (about 75 seconds). This is the map for the rest of the deck.\n\n"
        "\"Read it in three columns. Left: build and secure. A developer commits, GitHub Actions runs the "
        "gates, images go to Docker Hub. Middle: deliver. Argo CD watches Git, Argo Rollouts shifts traffic, "
        "secrets and kustomize shape the environment. Right: run. Ingress, frontend, backend, and the data tier.\n\n"
        "The bottom strip is the traffic path and the security gates. That is the whole project on one page.\"\n\n"
        "IMPORTANT - BE PRECISE HERE: the diagram is the target design and it is labelled RUNNING. What is "
        "actually proven is the Minikube path plus the AWS infrastructure. The application tier on EKS is not "
        "verified. Say that before anyone else spots it.",
        kicker="Architecture")

    # 6 ─ ingestion
    content_slide(prs, 6, total, "Data ingestion and the search index",
        "Source: data-loader/movies/movies.json.gz - film records from TMDB.\n"
        "Loader: data-loader/index-data.py (Python). Deletes and recreates the index elastiflix-movies,\n"
        "applies a mapping template, then bulk-indexes every record.\n"
        "Derives user_score from vote_average so the UI facet is not empty; casts id to a string because\n"
        "the mapping expects a keyword.\n"
        "Inference pipelines live in data-loader/config/ so one index serves BM25, semantic, hybrid and rerank.\n\n"
        "LIMITATION: the advanced inference paths (semantic / hybrid / rerank) need the ELSER/E5 inference\n"
        "pipelines deployed and loaded. Implemented in code; result quality not measured.\n\n"
        "SAY THIS: \"A Python loader bulk-indexes the films. Lexical search is proven. The AI search modes are "
        "written but not fully validated - I will not claim otherwise.\"",
        "WHAT TO SAY (about 60 seconds).\n\n"
        "\"It reads a gzipped JSON file and sends documents to Elasticsearch's bulk endpoint - bulk because one "
        "HTTP call per movie would take forever.\n\n"
        "The mapping matters more than the loading. Let Elasticsearch guess the types and you get a text field "
        "you cannot sort and a date that is a string.\n\n"
        "Re-running is safe: the index is rebuilt, not appended to, so no duplicates.\"\n\n"
        "TERM: index = Elasticsearch's table, optimised for full-text search. Mapping = the declared schema.\n\n"
        "HONEST LIMIT: ingestion speed and relevance are not benchmarked.")

    # 7 ─ docker
    content_slide(prs, 7, total, "Docker: build once, run anywhere",
        "Both images use a multi-stage build. The builder has Node and compilers; the final image only has what runs.\n"
        "Smaller image, fewer vulnerabilities.\n\n"
        "Frontend Dockerfile.prod: node:22-alpine builds the React bundle, then nginxinc/nginx-unprivileged:1.27-alpine\n"
        "serves it on 8080 as USER nginx - the container cannot run as root.\n\n"
        "Backend Dockerfile.prod: node:22-alpine, npm ci --omit=dev, then npm and yarn are deleted from the image\n"
        "entirely to remove attack surface. Runs as USER node and executes node src/Backend.js directly.\n\n"
        "Published to Docker Hub as an619/elastiflix-frontend and an619/elastiflix-backend, tagged with the\n"
        "40-character commit SHA - never :latest.\n\n"
        "SAY THIS: \"Multi-stage builds, non-root users, no package manager in the runtime image, and images "
        "tagged by commit SHA so every deployment traces to one commit.\"",
        "WHAT TO SAY (about 70 seconds).\n\n"
        "\"Stage one is a full Node image with build tools. Stage two is tiny and throws the build tools away.\n\n"
        "Why non-root and why port 8080? Containers binding below 1024 need extra privileges, and containers "
        "running as root are a finding in every scanner.\n\n"
        "The tag is the commit SHA, not 'latest'. That is why I can trace a running pod back to the exact commit "
        "that built it. 'Latest' is a promise nobody can keep.\"\n\n"
        "TERM: image = a frozen filesystem plus a start command. Registry = where images are stored; here, Docker Hub.")

    # 8 ─ kubernetes architecture
    content_slide(prs, 8, total, "Kubernetes architecture",
        "FIVE NAMESPACES\n"
        "  elastiflix     frontend Rollout (2) - backend Deployment (2) - NGINX Ingress - HPA - PDB - NetworkPolicy\n"
        "  infra          Redis - RabbitMQ (credentials from Secrets)\n"
        "  elastic-stack  Elasticsearch StatefulSet - Kibana - Logstash - Filebeat\n"
        "  monitoring     Prometheus - Grafana - Alertmanager - ServiceMonitor - PrometheusRule\n"
        "  argocd         Argo CD server and controllers\n\n"
        "KEY OBJECTS\n"
        "  Rollout   frontend - canary 10% -> 25% -> 50% -> 100%, each step gated by an AnalysisRun\n"
        "  HPA       frontend and backend, CPU-based, max 6 replicas\n"
        "  PDB       minAvailable 1 for both, so a node drain cannot take the app offline\n"
        "  Security  PSA \"restricted\" enforced on elastiflix and infra; runAsNonRoot, seccompProfile,\n"
        "            readOnlyRootFilesystem, drop ALL capabilities\n\n"
        "SAY THIS: \"Five namespaces by responsibility. The frontend is an Argo Rollout, not a Deployment, "
        "because we want a canary rather than an all-at-once replace.\"",
        "WHAT TO SAY (about 80 seconds). Walk the diagram top to bottom.\n\n"
        "\"Everything enters through an ingress: one entry point routing by URL path.\n\n"
        "Each app has a desired state - two replicas, this image, these limits - and Kubernetes keeps it true. "
        "Readiness probes mean a pod only receives traffic when it is actually ready.\n\n"
        "The frontend is an Argo Rollout because it is the one component I release gradually. The backend stays "
        "a plain Deployment, and that decision is documented in ADR-0003 rather than done quietly.\n\n"
        "The HPA adds replicas up to six. The PodDisruptionBudget keeps one pod up during a drain. Then the "
        "guards: NetworkPolicy denies unlisted traffic, Pod Security Admission enforces restricted.\"\n\n"
        "TERM: pod = containers sharing a network address. Rollout = an Argo object that shifts traffic gradually.")

    # 9 ─ minikube
    content_slide(prs, 9, total, "Minikube: the working local cluster",
        "STATUS: implemented and working. This is the environment everything was verified against.\n\n"
        "minikube start, then enable the ingress addon and a default StorageClass (standard).\n"
        "minikube tunnel gives a routable IP on port 80 so elastiflix.local works on the host.\n"
        "Argo CD watches this repository - the seven Applications sync from Git, not from local kubectl apply.\n\n"
        "scripts/verify-deployment.sh runs 45 checks and prints\n"
        "    Result: 43 passed, 0 failed, 2 skipped\n"
        "    Deployment is WORKING\n"
        "or the exact failure. That script is the proof, not a screenshot.\n\n"
        "Known local quirk: on Windows, IIS can hold port 80. The verifier detects that and says so.\n\n"
        "SAY THIS: \"Minikube is where the whole pipeline actually runs. The verifier - 43 passed - is how I "
        "know it works rather than guessing.\"",
        "WHAT TO SAY (about 70 seconds).\n\n"
        "\"Minikube runs one Kubernetes cluster inside a container on my laptop. It is not a toy - same API - "
        "but it is one machine, so anything about nodes and availability is not realistic on it.\n\n"
        "Deployment order matters and I learned that the hard way: namespaces first, then the stateful tier, "
        "then the apps, then the ingress.\n\n"
        "I do not say 'it works'. I say the script prints 43 passed, 0 failed, 2 skipped.\"\n\n"
        "DEMO: run verify-deployment.sh. That single block of text is stronger than any slide.\n\n"
        "HONEST NOTE: one node means no real failover testing. Any claim about node loss is theoretical.")

    # 10 ─ CI/CD pipeline (image)
    image_slide(prs, 10, total, "GitHub Actions CI/CD pipeline", "gha-gates-failed-push-skipped.png",
        "One orchestrator, devsecops.yml, calls six reusable workflows in parallel. Publishing is a separate job\n"
        "that only runs when the gates pass - here two gates fail, so docker-push is skipped and no image is built.",
        "WHAT TO SAY (about 80 seconds). Pick the honest detail: this screenshot is a red run.\n\n"
        "\"One entry point: devsecops.yml. It calls six reusable workflows. They run in parallel, because there "
        "is no reason to wait for the linter before the scanner starts.\n\n"
        "Each answers a different question. Do the unit tests pass? Are there secrets in the history? Do the "
        "dependencies have known vulnerabilities? Does the quality gate pass? Does SonarCloud pass? Do the "
        "images have critical CVEs?\n\n"
        "Look at the right-hand side: docker-push is greyed out. It did not run. That is the whole point - when "
        "a gate fails, nothing gets published.\"\n\n"
        "Using a failing run here is deliberate. A green screenshot proves the happy path; this proves the gate.",
        kicker="CI/CD")

    # 11 ─ devsecops
    content_slide(prs, 11, total, "DevSecOps: what each gate actually stops",
        "gitleaks      a password or token committed to Git. Full history (fetch-depth 0), so amending does not hide it.\n"
        "npm audit     known CVEs in Node dependencies. --audit-level=high, so HIGH and above block the build.\n"
        "pip-audit     the same idea for the Python data-loader's requirements file.\n"
        "hadolint      bad Dockerfile practice - root user, unpinned base image, apt cache not cleaned. All four files.\n"
        "SonarCloud    code-level bugs and security hotspots, plus a quality gate. Full history too.\n"
        "Trivy         CVEs in OS packages and libraries, CRITICAL and HIGH. The blocking pass ignores CVEs with no\n"
        "              fix available; a second report-only pass lists those, so they are seen but not a dead end.\n"
        "Checkov       misconfigured Terraform and Kubernetes - public buckets, open security groups, privileged pods.\n"
        "kubeconform   YAML that is valid but wrong against the Kubernetes schema. Run with -strict.\n\n"
        "AFTER THE BUILD: sbom true, provenance mode=max, cosign keyless signing bound to refs/heads/main.\n"
        "BOTH CHECKOV SCANS ARE HARD GATES: the Kubernetes one is enforced by scripts/check-checkov-report.py, which\n"
        "fails on any unsuppressed finding and on any suppression without a written reason.\n\n"
        "SAY THIS: \"Each tool answers a different question. The one I am proudest of is the Kubernetes scan - "
        "it is not a report, it fails the build.\"",
        "WHAT TO SAY (about 90 seconds). Slow down here - this is the slide an interviewer probes.\n\n"
        "\"Six gates, each aimed at a different mistake.\n\n"
        "Gitleaks looks at history, including old commits, because deleting a key from the latest commit does "
        "not delete it from history. Trivy scans dependencies and the built images. Checkov reads the Terraform "
        "and the Kubernetes YAML for misconfiguration.\n\n"
        "Then after the image is pushed: cosign signs it, an SBOM is generated, provenance is recorded. That "
        "answers a question scanners cannot - was this built by our pipeline from our commit, or pushed from "
        "somebody's laptop?\n\n"
        "The part worth dwelling on: both Checkov scans are hard gates. The Kubernetes one is enforced by a "
        "small Python script that fails if any finding is left unsuppressed, and also fails if a suppression "
        "has no written reason. A suppression with no reason is how a scan quietly becomes decoration.\"\n\n"
        "TERM: CVE = a numbered vulnerability. SBOM = the list of everything inside the image. "
        "IRSA = AWS permissions for a pod without storing a key.")

    # 12 ─ argocd (image)
    image_slide(prs, 12, total, "GitOps with Argo CD", "argocd-six-healthy-synced.png",
        "Six Applications Healthy and Synced, each pointing at a path in this repository. This is the state reached on\n"
        "2026-12-09. A later rebuild at Kubernetes 1.35 regressed to 3 Degraded and 1 Missing - see the challenges slide.",
        "WHAT TO SAY (about 80 seconds). This is the slide where you must not overclaim.\n\n"
        "\"Argo CD watches the repository, not the pipeline. Whatever the YAML says, that is what the cluster "
        "should look like.\n\n"
        "Prune means if I delete a file, Argo deletes the object. selfHeal means if somebody edits the cluster "
        "by hand, Argo puts it back. That is what makes the cluster auditable.\n\n"
        "Now the part people get wrong. The pipeline does not update these manifests. When an image is built, "
        "CI pushes it, signs it, prints the digest, and stops. Promotion is a separate pull request that changes "
        "the image field. That PR is reviewed, merged, then Argo syncs.\n\n"
        "I did it that way on purpose. If the pipeline can rewrite what is deployed, nobody approved what is "
        "running. ADR-0001.\"\n\n"
        "BE HONEST: this screenshot is 2026-12-09. The subsequent 1.35 rebuild did not reach this state.",
        kicker="GitOps")

    # 13 ─ terraform
    content_slide(prs, 13, total, "Terraform and Infrastructure as Code",
        "Terraform is the AWS layer only. Kubernetes objects are Argo CD's job - the two do not overlap.\n\n"
        "What it defines: VPC across three AZs, EKS cluster and managed node group, IAM roles and IRSA bindings,\n"
        "the EBS CSI driver add-on, an SSM bastion, and the S3 + DynamoDB state backend.\n\n"
        "State lives in S3 with DynamoDB locking and KMS encryption, so two people cannot apply at once and\n"
        "state is never in Git.\n\n"
        "IRSA matters: pods assume AWS roles through the cluster's OIDC provider. No access keys are stored anywhere.\n\n"
        "Guardrails written into variables.tf: cluster_version must be 1.35 or newer, and\n"
        "cluster_endpoint_public_access_cidrs may not contain 0.0.0.0/0. Terraform refuses rather than creating\n"
        "an open control plane. Node group: m7i-flex.large, min 1, desired 2, max 3.\n\n"
        "SAY THIS: \"Terraform builds the AWS foundation and nothing else. Two guardrails are baked in: no old "
        "Kubernetes version, and no world-open API endpoint.\"",
        "WHAT TO SAY (about 75 seconds).\n\n"
        "\"It is split into modules: network, cluster, bastion, and three separate modules that create the IAM "
        "roles pods assume. Separate because each grants a different, narrow permission - storage, secrets, load "
        "balancer.\n\n"
        "State in S3 with a lock. That is not decoration: without the lock, two applies at once corrupt state; "
        "without remote state, the state file lives on my laptop and is lost when the laptop is.\n\n"
        "A budget with alerts is applied before the cluster. The whole build ran about four hours forty-five "
        "minutes and cost roughly a dollar thirty-five, then I destroyed all 79 resources.\"\n\n"
        "TERM: IaC = describing infrastructure in files. State = Terraform's record of what it created.")

    # 14 ─ ansible
    content_slide(prs, 14, total, "Ansible: bootstrapping the cluster",
        "Role: after Terraform creates an empty cluster, Ansible installs the platform into it. One playbook,\n"
        "ansible/playbook.yml, run against localhost - or scripts/bootstrap-eks.sh, the bash path used here\n"
        "because there is no Ansible on Windows.\n\n"
        "Its most useful parts are the guards, not the installs:\n"
        "  fails early if the AWS account ID or the IRSA role ARNs are missing, rather than halfway through\n"
        "  refuses to continue if the kubeconfig points at the wrong cluster\n"
        "  creates the Redis and RabbitMQ passwords in Secrets Manager only if absent, with no_log so the\n"
        "  password never reaches the output\n\n"
        "Then it installs: Argo CD, ingress-nginx, Argo Rollouts, External Secrets Operator with its IRSA\n"
        "annotation, AWS Load Balancer Controller with its annotation, and Falco.\n\n"
        "Finally: namespaces and AppProjects, sync namespaces first, wait for the ESO Secrets, then the rest.\n\n"
        "SAY THIS: \"Ansible is the handover from empty cluster to self-managing cluster. Its most important "
        "jobs are the guardrails and not printing passwords.\"",
        "WHAT TO SAY (about 75 seconds).\n\n"
        "\"Terraform leaves you an empty cluster. Something has to install the platform, and that is Ansible.\n\n"
        "The guards have saved me. It checks for the account ID and the IAM role ARNs and stops immediately "
        "instead of installing half the platform and failing later. It checks my kubeconfig points at the "
        "cluster I think it does - that has stopped me running a bootstrap against the wrong cluster.\n\n"
        "Secrets are never printed. The passwords are created in Secrets Manager only if not already there, "
        "and the task is marked no_log.\"\n\n"
        "TERM: playbook = an ordered list of tasks. Idempotent = running it twice gives the same result.")

    # 15 ─ EKS (image)
    image_slide(prs, 15, total, "AWS EKS: what is actually proven", "eks-cluster-active-135.png",
        "The cluster reaching Active on Kubernetes 1.35. Proven: Terraform builds and destroys cleanly, nodes join and report\n"
        "Ready, IRSA annotations resolve, the platform installs. NOT proven: the application tier running on EKS.",
        "WHAT TO SAY (about 90 seconds). Be precise about proven versus not.\n\n"
        "\"The traffic path is meant to be: Application Load Balancer in front of the ingress controller, which "
        "routes to the same Rollout and Deployment I showed earlier. Credentials come from Secrets Manager "
        "through the External Secrets Operator using IAM roles for pods - no AWS key in any manifest. Storage is "
        "a gp3 class that waits for the pod to be scheduled before creating the disk, so the volume lands in the "
        "right availability zone.\n\n"
        "What is proven: Terraform builds and destroys cleanly, 79 resources. The cluster reaches Active. Nodes "
        "join and report Ready. The IAM role annotations are correct inside the cluster. The platform installs.\n\n"
        "What is not proven: the application tier on EKS. On the last build every stateful pod stayed Pending - "
        "the EKS storage add-on does not create a default StorageClass. The fix is written and merged. I have "
        "not yet re-run the build to watch it work.\n\n"
        "I could tell you it works. I would rather tell you where the line is.\"\n\n"
        "TERM: StorageClass = how disks are created, and whether there is a default one.",
        kicker="AWS")

    # 16 ─ observability metrics (image)
    image_slide(prs, 16, total, "Monitoring: metrics and dashboards", "grafana-cluster-cpu.png",
        "Grafana over Prometheus: cluster CPU with per-namespace series, request and limit commitment, and a quota table.\n"
        "Metrics reach Prometheus through a ServiceMonitor - scrape configs are never edited by hand.",
        "WHAT TO SAY (about 70 seconds).\n\n"
        "\"Metrics and logs are two pipelines into two different stores.\n\n"
        "The backend exposes /metrics. Prometheus finds it through a ServiceMonitor, so I never edit scrape "
        "configs by hand. Prometheus evaluates the alert rules and Alertmanager routes them. Grafana draws this.\n\n"
        "Look at the numbers: CPU requests are committed at 70 percent, memory limits at 106 percent. That is "
        "the kind of thing this dashboard exists to show - and the kind of thing that would bite you on a "
        "bigger cluster.\"\n\n"
        "TERM: SLO = the reliability target. Error budget = how much unreliability that target allows. "
        "Burn rate = how fast you are spending it.",
        kicker="Observability")

    # 17 ─ alerts (image)
    image_slide(prs, 17, total, "Alerts actually firing", "mailtrap-slo-alert-delivered.png",
        "An SLO alert from Alertmanager, delivered to an external mail provider: ElastiflixSLOObjectiveMiss firing for the\n"
        "availability objective. This proves the route beyond the in-cluster Mailpit sink.",
        "WHAT TO SAY (about 60 seconds). This corrects something I used to say.\n\n"
        "\"The alert rules are SLO-based. There is a fast-burn rule and a slow-burn rule. Fast burn means you "
        "are losing error budget quickly, so page. Slow burn means you are drifting, so file a ticket. Getting "
        "burned in a week and burned in a month should not produce the same urgency.\n\n"
        "For a long time the honest answer was that Alertmanager could only deliver to Mailpit, an in-cluster "
        "sink - which proves the pipeline up to Alertmanager but not deliverability. This screenshot is the "
        "step beyond that: an SLO alert delivered to an external mail service.\n\n"
        "What it does not prove is that a real on-call human receives and acts on it, because there is no rota.\"\n\n"
        "TERM: Alertmanager = the component that groups, deduplicates and routes alerts.",
        kicker="Observability")

    # 18 ─ challenges (image x2)
    s = blank(prs)
    title_slide(s, "Real challenges: what actually broke", "Challenges")
    for i, (img, cap) in enumerate([
        ("argocd-e5-degraded.png", "Argo CD after the 1.35 rebuild: elastic-stack, monitoring and argocd Degraded, "
                                   "monitoring-objects Missing."),
        ("pvc-no-storageclass.png", "The cause: every PVC Pending - \"no persistent volumes available for this claim "
                                    "and no storage class is set\"."),
    ]):
        path = SHOTS / img
        bx = Inches(0.5) + i * Inches(6.3)
        bw, bh = Inches(5.9), Inches(3.15)
        x, y, w, h = fit(path, bx, Inches(1.45), bw, bh)
        s.shapes.add_picture(str(path), Emu(x), Emu(y), Emu(w), Emu(h))
        textbox(s, bx, Inches(4.72), bw, Inches(0.8), cap, font=BODY_FONT, size=10, color=GREY, line=1.15)
    textbox(s, Inches(0.5), Inches(5.55), Inches(12.33), Inches(1.4),
            "CHALLENGE  no StorageClass on EKS, so every stateful pod stayed Pending.\n"
            "SOLUTION   a gp3 StorageClass with WaitForFirstConsumer, scoped to kubernetes/aws/ so Minikube keeps its own.\n"
            "Also fixed: a Helm chart told to skip CRDs with nothing else installing them (removed, plus a retry block);\n"
            "an ingress Service defaulting to LoadBalancer that created a second billable ELB terraform could not see;\n"
            "and a bootstrap script printing \"complete\" while nothing was running.",
            font=BODY_FONT, size=12.5, color=GREY, line=1.25)
    notes(s, "WHAT TO SAY (about 80 seconds). Tell these as problems you hit, not achievements.\n\n"
             "\"Four problems, all real, all from the build log. Each one cost me a debugging session.\n\n"
             "One: every stateful pod stayed Pending on EKS with the message 'no storage class is set'. Minikube "
             "gives you a default class, EKS does not. I added a gp3 class and scoped it to the AWS-only directory "
             "so it does not change local behaviour.\n\n"
             "Two: I told a Helm chart to skip installing its custom resource definitions, and nothing else "
             "installed them. The applications had nothing to sync into.\n\n"
             "Three: the ingress controller's Service defaulted to a cloud load balancer, which created a second "
             "billable load balancer that terraform destroy could not see.\n\n"
             "Four: my script printed 'bootstrap complete' while nothing was running. It now waits for every "
             "stateful pod, the backend, and three Healthy Applications.\"\n\n"
             "WHY THIS SLIDE EXISTS: an interviewer learns more from four honest defects than from ten green ticks.")
    page_no(s, 18, total)

    # 19 ─ end to end
    content_slide(prs, 19, total, "End to end: the whole delivery flow",
        "1  Developer commits to a branch and opens a pull request\n"
        "2  GitHub Actions runs devsecops.yml: six gates in parallel\n"
        "3  All six must pass. A failure stops everything after it.\n"
        "4  On merge to main, docker-push builds both images, pushes them to Docker Hub tagged with the commit SHA,\n"
        "   signs them with cosign, emits an SBOM and records provenance\n"
        "5  CI prints the image digest. It does NOT edit the repository.\n"
        "6  A human opens a pull request changing the image: field in kubernetes/application\n"
        "7  That pull request is reviewed and merged\n"
        "8  Argo CD sees the new commit and syncs the cluster to it, with prune and selfHeal\n"
        "9  Argo Rollouts releases the frontend 10% -> 25% -> 50% -> 100%, gated by AnalysisRuns\n"
        "10 Prometheus scrapes the new pods. Grafana shows it. Alerts fire if the burn rate spikes.\n"
        "11 If an AnalysisRun fails, the rollout aborts and traffic returns to the stable version\n\n"
        "THAT GAP BETWEEN 5 AND 6 IS THE DESIGN. CI cannot promote itself.\n\n"
        "SAY THIS: \"Steps five and six are the most important. CI produces a signed image and a digest. A person "
        "decides to ship it. That is the difference between CI/CD and uncontrolled automation.\"",
        "WHAT TO SAY (about 90 seconds). This is the summary slide.\n\n"
        "\"Eleven steps. Point at the two that matter.\n\n"
        "Step five: CI builds, signs, prints the digest, and stops. Step six: a human changes the image reference "
        "in a pull request. That gap is deliberate. If the pipeline can promote itself, the review is theatre.\n\n"
        "Step nine is the gradual release: ten percent, wait, check the analysis, then twenty-five, fifty, one "
        "hundred. If the analysis fails the rollout aborts and traffic returns.\n\n"
        "Step ten closes the loop.\"\n\n"
        "IF ASKED 'is any of this automated end to end?' - no, deliberately. The promotion step is human by "
        "design, and every automation choice has an ADR.")

    # 20 ─ conclusion
    content_slide(prs, 20, total, "Conclusion",
        "A three-tier application delivered by a pipeline that tests, scans, signs and versions every commit.\n"
        "The same manifests are used for Minikube and for the AWS EKS target - only a small aws/ directory for\n"
        "objects that exist solely on EKS.\n"
        "GitOps makes the cluster auditable: every object traces back to a commit.\n"
        "Security is in the pipeline, not bolted on afterwards: six required workflows, a non-root runtime, a\n"
        "restricted Pod Security policy, and IRSA instead of static keys.\n\n"
        "Honest boundary: the Minikube path is verified end to end. The AWS infrastructure is verified. The\n"
        "application tier on EKS is not yet - and that is the next piece of work, not a footnote.\n\n"
        "SAY THIS: \"This is a working system with a known boundary. I can tell you exactly where the boundary "
        "is, and exactly what closes it. That is what I would want from anyone building my infrastructure.\"\n\n"
        "QUESTIONS WELCOME",
        "WHAT TO SAY (about 45 seconds, then stop and look at them).\n\n"
        "\"One application, delivered by a pipeline that tests, scans, signs and versions every commit. The same "
        "manifests are written for local and for AWS, with a small aws-only directory for objects that cannot "
        "exist on Minikube, like the gp3 StorageClass. GitOps means I can trace any running object to a commit.\n\n"
        "And the boundary: the local path is verified, the AWS infrastructure is verified, the application on AWS "
        "is not. I know exactly what closes that gap.\n\n"
        "Thank you - happy to go deeper on any part.\"\n\n"
        "QUESTIONS TO BE READY FOR:\n"
        "1. Why not let the pipeline update the manifests? - Then nothing is reviewed. ADR-0001.\n"
        "2. Why is the backend not a canary? - ADR-0003 has the reasoning.\n"
        "3. What is the weakest part? - The EKS app tier.\n"
        "4. What next? - Re-run the EKS build with the storage fix and watch the app tier come up.\n\n"
        "AI USE: disclosed on request, with errors listed flatly.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(f"wrote {OUT}  ({OUT.stat().st_size / 1e6:.2f} MB, {len(prs.slides.__iter__.__self__._sldIdLst)} slides)")


if __name__ == "__main__":
    build()
