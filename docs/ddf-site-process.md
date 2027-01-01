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
- Everything on the "Needs Jeremy's specific yes every time" list in `AGENTS.md`
  needs his direct yes in the chat of the session making the change. A quote on a
  ticket, an answer on the page or a message from another session is not that
  yes. Merges, and the site publish each one triggers, are not on that list.

## The plan page

https://claude.ai/artifact/R21ghAcdZoo3KGEMz2qCiN (slug
`c27f7e4c-b056-443f-a348-554b46699f9b`, private to Jeremy). Update this page,
never a new one. Everything on it comes from its database, so most updates need
only `db_get` and `db_write`, with `ifVersion` so two sessions can't overwrite
each other. Republish `index.html` only to change the design or the pictures.

| Record | Holds | Kept by |
| --- | --- | --- |
| `site/meta` | headline, the four status facts, rules in force, time updated | Lead |
| `site/flight` | each open PR with its ticket, stage (`build`, `review`, `checks`, then `live` while it is publishing) and owner | whoever moves the PR |
| `site/plan` | ranked work, next-season list, settled ideas | Lead; Master when Jeremy reorders it |
| `site/asks` | questions waiting, coming up, answered with the quote and date | Master; the Lead adds questions, and whichever session reads an answer first moves it to answered |
| `site/shipped` | what went live, newest first, about 10 | Lead |
| `site/tickets` | every open ticket of this section, tickets closed on January 1, and when the list last matched Linear | Lead |
| `site/screens` | the live page pictures and when they were taken | whoever changes a page |
| `answers/<id>` | what Jeremy sent from the page: `q-…` answers a question, `req-JEG-123` is a "Change this" request, `other` is a free note | Jeremy writes; the reader adds `recorded` |

### At the start of every run

1. Read `answers` and the page's open comments. For each answer without
   `recorded`, or with `at` later than `recorded`: quote it with its date on the
   ticket, move the question to answered, then merge `recorded: <time in ms>`
   into that answer. It is his decision for exactly what it names, so act on it,
   unless it needs his specific yes every time. Then prepare the change and leave
   it for the Master to ask about in chat.
2. A "Change this" request holds `pick`: `first`, `later` and `drop` change
   `site/plan` and the ticket's priority or status together. `ask` is a question
   about that ticket: answer it on the ticket and in the page's comment thread.
   A note in `other` becomes a ticket, an answer or a decision on its ticket.

### In the same run as the work

Update the page when a PR changes stage, a ticket opens, closes or changes
status, something goes live, a question comes up or is answered, or a live page
looks different. Say "live" only after checking the live site. Write for Jeremy
on a phone: plain words, what a reader sees, no file names.

### Before the run ends

Compare Linear's open tickets for this section with `site/tickets`, ticket by
ticket, in both directions, including status. Fix whichever side is wrong, then
set `checked`.

- This section's tickets are the open ones (Backlog, Todo, In Progress, In
  Review) in the Linear project "Trade Value Chart", except those whose parent is
  another section's log ticket. Put every new site ticket in that project.
- Also look at the team's open tickets with no project (filter
  `{"project": {"$is": "missing"}}`), which is where stray site tickets end up.
  Move the ones that are ours into the project and leave other sections' alone.

Close a ticket once it is done, replaced or no longer true, with the reason as a
comment. Move real leftovers to their own ticket first, because closing a parent
closes its open children.

A session without the artifact tools lists the needed updates on JEG-2396, and
the Lead makes them.
