## 2026-12-24: snake suggestions off the clock (JEG-2170)

- Weighting a score by a chance is not enough when the score's baseline assumes
  the event. The expected best left at our next pick counted stars who would be
  gone, so realistic targets scored below zero. The baseline now covers every
  rival pick from now on.
- Check the unchanged case directly: on the clock, 1,440 of 1,440 suggestions in
  mock drafts matched the old module exactly.
