# Test registry

Add new deploy-gate tests here (one file per test), not to the Makefile.
Parallel PRs that both append to the Makefile always conflict; files in this
directory never do.

## Adding a test

1. Create `tests/registry/<descriptive_name>.txt` (lowercase, underscores).
2. Set `shard:` to the **shortest** shard by current timing (see the
   per-shard timing comments near each `test-core-shard-N:` target in the
   Makefile, updated after each rebalance).
3. Add one or more `run:` lines — the same shell commands you would have
   appended to the Makefile.
4. Run `python3 tests/registry/run.py --shard N` locally to confirm the
   command passes before opening a PR.

## Entry file format

```
# Optional comments (ignored)
shard: 2
run: python3 -m unittest tests.test_my_new_feature
```

Blank lines are ignored. `shard:` must be an integer 1-5; `run:` must be a
non-empty shell command. Any unrecognized line is an error.

## Rules

- One `shard:` line per file.
- One or more `run:` lines per file (a multi-step test sequence).
- Do **not** duplicate a command that is already in the Makefile directly;
  the runner detects this and exits non-zero.
- Do **not** put the registry runner lines themselves in a `.txt` file.

## How CI runs these

`make test-core-shard-N` ends with `python3 tests/registry/run.py --shard N`.
`make test-core` ends with `python3 tests/registry/run.py --all`.

With an empty registry (no `.txt` files) both commands exit 0 and run nothing.

A failing command does not stop the runner (JEG-1791): every selected command
runs, the failures are listed at the end, and the exit code is the first
failure's.

## Runner reference

```
python3 tests/registry/run.py --shard N   # shard N only
python3 tests/registry/run.py --all        # all shards, shard then filename order
```
