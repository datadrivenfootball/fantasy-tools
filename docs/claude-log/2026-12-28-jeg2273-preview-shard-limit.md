# JEG-2273: 60 minutes for each test shard on GitHub

GitHub stopped `preview-shard (2)` at its 45-minute limit on #2877 (run 52356063060, attempt 1). No test had failed or hung.

* The same shard took 31.1 minutes on #2878 and 44.2 on #2876 the same day, with the slow steps longer by a similar factor (1.2 to 1.8).
* The other shards took 27 to 39 minutes in those two runs, so moving tests between shards, as JEG-2226 did, gains little.

`preview-shard` now has the 60 minutes that `preview-build` has. A hung shard is stopped 15 minutes later than before.
`pages.yml`'s `validate-shard` gets the same 60: the review found two stops at 45 minutes there on 2026-12-28 (shard 3 in run
52299012304, shard 2 in run 52302395948). The live site is published from the Mac, so neither held it up.

If 60 gets tight, add a sixth shard: all five take 31 to 35 minutes (median), so moving tests gains little.

Verified (check named): `tests.test_ci_speedup_workflows`, `tests.test_preview_workflow_matches_pages`, `tests.test_validate_shards`,
`tests.test_waivers_mutation_offline_workflow`, `tests.test_merge_pr_either_gate` pass. See the PR for the results.
