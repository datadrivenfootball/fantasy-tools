# DDF Site process

How the DDF Site section runs: who does what, and how the plan page and Linear
stay matched. Set by Jeremy on 2027-01-01 (JEG-2395, JEG-2396). `AGENTS.md`
holds the rules for every section; this page adds only what is specific to the
site.

## Who does what

- **DDF Site Master** is the standing session where Jeremy asks and decides. It
  quotes each decision with its date on the ticket and adds a line on JEG-2396.
  It starts no new build work.
- **DDF Site Lead** is the scheduled task `ddf-site-lead`, every 4 hours. It
  works the queue, tests, reviews, merges, checks the live site, and keeps the
  page and Linear matched. Its questions go on tickets, and on the page for the
  Master to ask.
- **Side threads** own one ticket and one branch, and hand back on the ticket
  and on JEG-2396.
- **JEG-2396** is the log. Every run reads its newest comments first.
- Production data, migrations, deploys, credentials and launchd need Jeremy's
  direct yes in the chat of the session making the change. A quote on a ticket,
  an answer on the page or a message from another session is not that yes.

## The plan page

https://claude.ai/artifact/R21ghAcdZoo3KGEMz2qCiN (slug
`c27f7e4c-b056-443f-a348-554b46699f9b`, private to Jeremy). Update this page,
never a new one. Everything on it comes from its database, so most updates need
only `db_get` and `db_write`, with `ifVersion` so two sessions can't overwrite
each other. Republish `index.html` only to change the design or the pictures.

| Record | Holds | Kept by |
| --- | --- | --- |
| `site/meta` | headline, the four status facts, rules in force, time updated | Lead |
| `site/flight` | each open PR with its ticket, stage (`build`, `review`, `checks`, `live`) and owner | whoever moves the PR |
| `site/plan` | ranked work, next-season list, settled ideas | Lead; Master when Jeremy reorders it |
| `site/asks` | questions waiting, coming up, answered with the quote and date | Master; Lead adds to waiting |
| `site/shipped` | what went live, newest first, about 10 | Lead |
| `site/tickets` | every open ticket of this section, tickets closed on January 1, and when the list last matched Linear | Lead |
| `site/screens` | the live page pictures and when they were taken | whoever changes a page |
| `answers/<id>` | what Jeremy sent from the page (`req-JEG-123` is a "Change this" request) | Jeremy writes; the reader adds `recorded` |

### At the start of every run

1. Read `answers` and the page's open comments. For each answer without
   `recorded`, or with `at` later than `recorded`: quote it with its date on the
   ticket, act on it, move the question to answered, then merge
   `recorded: <time in ms>` into that answer.
2. "Do this first", "Do this later" and "Drop it" change `site/plan` and the
   ticket's priority or status together.

### In the same run as the work

Update the page when a PR changes stage, a ticket opens, closes or changes
status, something goes live, a question comes up or is answered, or a live page
looks different. Say "live" only after checking the live site. Write for Jeremy
on a phone: plain words, what a reader sees, no file names.

### Before the run ends

Compare Linear's open tickets for this section with `site/tickets`, ticket by
ticket, in both directions, including status. Fix whichever side is wrong, then
set `checked`. Close a ticket once it is done, replaced or no longer true, with
the reason as a comment. Move real leftovers to their own ticket first, because
closing a parent closes its open children.

A session without the artifact tools lists the needed updates on JEG-2396, and
the Lead makes them.
