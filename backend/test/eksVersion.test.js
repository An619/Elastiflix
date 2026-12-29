import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Static regression check only; this is not a Terraform plan or an EKS test.
const variables = readFileSync(new URL("../../terraform/variables.tf", import.meta.url), "utf8");
const production = readFileSync(new URL("../../terraform/environments/production.tfvars.example", import.meta.url), "utf8");

test("EKS default and production example select Kubernetes 1.36", () => {
  const block = variables.split('variable "cluster_version" {')[1]?.split("\n  validation {")[0];
  assert.ok(block, "cluster_version variable must exist");
  assert.match(block, /^\s*default\s*=\s*"1\.36"\s*$/m);
  assert.match(production, /^\s*cluster_version\s*=\s*"1\.36"\s*$/m);
});
