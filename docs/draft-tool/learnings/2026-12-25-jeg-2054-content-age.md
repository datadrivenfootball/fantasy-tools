## 2026-12-25 - JEG-2054 content age check

**What:** draft_pull_health.mjs checked only pull recency, not whether the
source had actually published new content. fantasypros_ecr source_updated_at
has been stuck at 2026-09-10 (off-season; ECR not updated), but pulls were
appearing healthy.

**Source date availability (verified via GET, 2026-12-25):**
- `fantasypros_ecr`: `draft_pulls.source_updated_at` populated; currently 2026-09-10.
- `espn`: column exists in `draft_pulls` but always null — the pull script
  does not capture ESPN's source date.
- `ffc_adp`: `draft_adp` has no `source_updated_at` column at all.

**Window design:** fail only when drafts are approaching or active, not in
the off-season where staleness is expected. Exact limits in the file header.
Jun 1 – Jul 31 (7-day); Aug 1 – Sep 9 (3-day); Sep 10 – May 31 informational.

**Null policy:** null/missing dates show as "content unknown" in-window but
do not fail. espn and ffc_adp have never recorded a source date so a null is
a schema limitation, not a signal. If fantasypros_ecr ever starts returning
null, that is odd but the existing stale-pull check still fires if pulls stop.
