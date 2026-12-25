## 2026-12-25 - JEG-2054 content age check

**What:** draft_pull_health.mjs checked only pull recency, not whether the
source had actually published new content. fantasypros_ecr source_updated_at
has been stuck at 2026-09-10 (off-season; ECR not updated), but pulls were
appearing healthy.

**Source date availability (verified 2026-12-25 via GET on draft_pulls and draft_adp):**
- `fantasypros_ecr`: `draft_pulls.source_updated_at` populated; currently 2026-09-10.
- `espn`: column exists in `draft_pulls` but always null — the pull script
  does not capture ESPN's source date.
- `ffc_adp`: `draft_adp` has no `source_updated_at` column at all.

**Window design:** fail only when drafts are approaching or active.
Jun 1 – Jul 31: 7-day limit; Aug 1 – Sep 9: 3-day limit; Sep 10 – May 31: informational.

**SOURCES_WITH_DATE policy:** fantasypros_ecr is the only source that records
a date. If its source_updated_at is null, absent, or unparseable in the window,
the check FAILs ("content date missing") — a fresh pull losing its source date
is a data-collection regression worth catching. espn and ffc_adp have never
recorded a date so null is a schema constraint, not a signal; they show
"content unknown" year-round but never fail.

**Null/unknown display:** "content unknown" appears year-round for all sources
without a date, so a bare "ok" is never read as confirming fresh content.

**Comparison:** content age is compared in raw milliseconds to avoid rounding
7 days + 1 hour to 7.0d and passing a 7-day limit.

**Unparseable date:** an invalid source_updated_at (NaN after Date parse) is
treated as absent — same as null.
