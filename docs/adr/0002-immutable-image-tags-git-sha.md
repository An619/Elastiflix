# ADR 0002: Short commit tags and digest-pinned promotion

- **Status:** Accepted; updated for seven-character publish tags
- **Date:** 2026-11-25
- **Deciders:** Project maintainer

## Context

Floating deployment references make it difficult to determine what is running or
roll back reliably. Docker Hub tags are mutable, including tags derived from Git
commits. Seven hexadecimal characters are convenient to read but are not
necessarily unique across the repository's history.

## Decision

On eligible pushes to `main`, `.github/workflows/docker-push.yml` tags the
frontend and backend images with the **first seven characters** of the full Git
commit SHA, for example `an619/elastiflix-backend:0123456`. It reports that tag,
the full source commit and the image digest in the workflow summary. Images also
carry an SBOM, provenance and a cosign signature verified by the job.

The workflow does **not** modify the manifests. Promote an image using its
`image@sha256:…` digest in a reviewed GitOps change; Argo CD then deploys that
exact image (ADR-0001). The digest, not the short tag, is the authoritative
artifact reference.

## Consequences

- Short tags are easier to recognize, but may collide. A push can move an
  existing tag, including when two full commits have the same seven-character
  prefix. The workflow does not currently prevent tag overwrites or detect
  collisions. Do not use the tag alone as a unique identity or for rollback.
- Record the full commit and image digest from the workflow summary and verify
  provenance when traceability is needed. A digest uniquely identifies the image
  content; it does not itself assert which source commit built it.
- Rebuilding a commit may produce a different digest, so promote the verified
  digest for that particular build.
- Docker Hub tags published by older runs are not renamed or deleted.

## Alternatives considered

- **Full commit SHA tags:** longer, but less prone to prefix collisions; these
  still remain mutable registry tags and are not a substitute for digests.
- **`latest`:** rejected as an ambiguous deployment reference.
- **CI self-committing a tag bump:** rejected because it bypasses review and
  requires granting the workflow write access to `main`.
