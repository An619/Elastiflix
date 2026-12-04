# Branch and PR workflow

How changes reach `main`. Written down because the rules were previously only in
review comments.

## One branch per reviewable change

A branch is the unit of review, not the unit of work. If a change cannot be
described in one sentence and reviewed in one sitting, it should be two branches.

**Consequence:** a 45-commit branch with 146 changed files cannot be reviewed, and
not being reviewable is why it never merged. PR #32 was closed for this reason,
not for the quality of its contents.

## What counts as one change

| Type | Its own branch? | Why |
|---|---|---|
| Behaviour change | Yes | Reviewable on its own; revertable on its own |
| CI / workflow change | Yes | Alters what blocks a merge |
| Manifest change that affects a live Application | Yes | Can delete cluster resources (`prune: true`) |
| Documentation | Batch into the next code PR | No behaviour risk |
| Lint / formatting / hygiene | Batch into the next code PR | Cheap to review alongside something |
| Test fixture or assertion fix | Batch with the change it protects | Meaningless alone |

Batching is for changes that carry **no behaviour risk**. A docs edit and a
workflow edit are not batchable with each other.

## Naming

`<type>-<slug>`, where `type` matches the commit type used by the repository:

```
feat-kibana-dashboards
fix-filebeat-memory-limit
docs-branch-workflow
chore-workflow-guards
```

Lower case, hyphen separated, no leading `feat/` or `fix/` prefix. Never reuse a
merged branch name - a reused name makes `git log` and the PR list lie about
which change is which.

## Commits

`type(scope): summary`, per `CONTRIBUTING.md`:

```
fix(backend): build the Redis URL from the password secret
ci(actions): retry cosign verify on registry indexing lag
docs(security): record the frontend dev-advisory exclusion
```

One logical change per commit. A commit that touches both a workflow and a
backend file is usually two commits.

Empty commits used to re-trigger CI are noise: they survive a squash and read as
work. If CI did not run, investigate that rather than pushing again.

## Merging

**Merge commit**, not squash. The repository keeps branch history visible so that
`git log --merges` shows what landed and when. Squashing breaks that and makes a
revert of a single change impossible without a new PR.

**Delete the branch on merge.** GitHub's "Delete branch" button on the PR is part
of the merge, not a cleanup step to remember afterwards. A merged branch left on
the remote is a name that looks available and is not.

## Before you merge

- CI green on the PR, including the Sonar quality gate
- `sonar-qube` shows success, or **skipped** on a Dependabot PR (it cannot read
  repository secrets; Dependabot has a separate store)
- If the PR touches `kubernetes/application/` or `kubernetes/elastic-stack/`,
  state in the PR body what Argo CD will change - both Applications run with
  `prune: true` and `selfHeal: true`, so a removed manifest is removed from the
  cluster
- Documentation updated in the same PR, not a follow-up

## What went wrong once, and why the rules exist

- **Empty commits to re-trigger CI.** Two were pushed for a workflow that had
  never run. The cause was a platform outage, not the workflow. Both had to be
  removed before merging.
- **A 45-commit branch.** Became unmergable through age alone: 28 commits behind,
  146 files, conflicting with renames it could not know about.
- **A formatter rewrote a workflow on save.** Twice, producing whole-file diffs
  from a one-line intent. `.vscode/settings.json` now disables format-on-save for
  YAML; patch sensitive files with a script rather than opening them.
- **A merged branch that looked deleted.** `git status` said nothing useful; the
  branch was still on the remote. The GitHub API for that branch name is the only
  authority.
