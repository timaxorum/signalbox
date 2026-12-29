# Quick documentation pilot

Use Quick for a small spelling or grammar correction in one existing Markdown file.
The default `signalbox launch` path stays Full. Quick is a standalone CLI preview.
It emits a reviewed patch and a receipt. It never launches Emergent or emits an
approval, creates a branch, pushes, opens a PR, merges or closes an issue.

## Try it

From a checkout of this Signalbox branch with Python 3.12+, Git and a signed-in
Claude Code CLI supporting the flags below, run the installed `signalbox` command.
For issue input also sign in to GitHub CLI. Use a trusted clean checkout. Keep
the request, patch and receipt outside that checkout. The document and issue
text are sent to Claude twice on the successful path. Use only authorized inputs.

```bash
repo=/absolute/path/to/target
out=$(mktemp -d)
signalbox quick README.md --repo-path "$repo" --issue 42 \
  >"$out/change.patch" 2>"$out/receipt"
status=$?
cat "$out/receipt"
if [ "$status" = 0 ]; then
  cat "$out/change.patch"
  git -C "$repo" apply --check --index "$out/change.patch"
fi
```

For a local request, replace `--issue 42` with `--body-file /path/to/request.txt`.
An editable install of the feature branch picks up the subcommand. To run
without installing, from the Signalbox checkout substitute
`PYTHONPATH=src python -c 'from signalbox.cli import main; raise SystemExit(main())'`
for `signalbox`.

- Exit 0 means a patch on stdout and a JSON receipt on stderr. Compare HEAD
  and the patch SHA-256 to the receipt before use. Discard on drift. This
  receipt records model review only. Human approval and all applicable signed
  commit, branch, PR review and CI rules remain required.
- Exit 3 means `requires_full`. No patch. Narrow the task or hand the original
  issue to the operator for a fresh Full run. No automatic relaunch.
- Exit 1 or 2 means an input, dependency, model or Git failure. Discard outputs
  and inspect stderr. A retry can incur new model costs.

## Boundaries

One tracked 100644 UTF-8 LF file up to 64 KB. Only README.md or simple .md
paths under docs. The author returns at most five line replacements. The CLI
constructs the diff from the pinned blob, restricts prose characters and edit
size, declines fences and common embedded markup, and checks applicability
before and after review. Markdown dialects vary. Restrict the pilot to ordinary
prose documents, never operational instructions or executable docs.

Sonnet drafts and a separate Opus process reviews the exact diff. This is
same-vendor review, unlike Full. Each process runs in a temporary directory
with safe mode, no built-in tools, strict MCP config, MCP tools denied and no
session persistence. These switches do not create OS isolation. Use an isolated
account without promotion credentials or access to the control plane. This
pilot neither fixes nor validates the existing host approval boundary.

## Offline verification

```bash
PYTHONPATH=src python -m unittest discover -s tests -p test_quick.py -v
```

The tests use disposable Git repositories and simulated CLI responses. Before
expanding scope, replay eligible historical issues on pinned inputs, record
elapsed time, spend and review misses, and compare with Full through the same
milestone. Do not compare a patch-only run to the cost of a merged PR.
