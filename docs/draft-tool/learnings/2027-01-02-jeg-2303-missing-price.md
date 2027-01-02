## 2027-01-02 - JEG-2303: a player with no price isn't $0 in the mock check

- **Fault:** `DraftGamePlan.check` added `ours[k] || 0`, so a player on our roster with no price
  from us counted as $0 and made the roster look worse than the plan.
- **Now:** he is named in `unpriced: { count, keys }` and left out of `value.roster`. The difference
  from the plan is null, because a roster with a player missing can't be set against it. With no
  priced player at all, the roster value is null too. A real $0 or $1 still counts.
- **Not changed:** the miss. It compares a sale with Should sell and never used our price. A first
  version of this fix dropped those sales from it by mistake.
- `DraftMockPlay.compare` reads the names from `check`.
