# JEG-2273: 60 minutes for each preview shard

GitHub stopped `preview-shard (2)` at its 45-minute limit on #2877 (run 52356063060, attempt 1). No test had failed or hung.

* The same shard took 31.1 minutes on #2878 and 44.2 on #2876 the same day, with the slow steps longer by a similar factor (1.2 to 1.8).
* The other shards took 27 to 39 minutes in those two runs, so moving tests between shards, as JEG-2226 did, gains little.

`preview-shard` now has the 60 minutes that `preview-build` has. A hung shard is stopped 15 minutes later than before.
`pages.yml` keeps 45 for its shards; no stop was looked for there.

Verified (check named): `tests.test_ci_speedup_workflows`, `tests.test_preview_workflow_matches_pages`, `tests.test_validate_shards`,
`tests.test_waivers_mutation_offline_workflow`, `tests.test_merge_pr_either_gate` pass. See the PR for the results.
