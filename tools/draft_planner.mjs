// The roster planner as the simulators import it (JEG-2288). The code is
// app/draft/draft-plan.js, the file the draft page loads, so the number on the
// card and the one tested here have one definition.
import path from "node:path";
import { createRequire } from "node:module";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
export const { planSlot, openings, bestPlan, createPlanner } = createRequire(import.meta.url)(path.join(ROOT, "app", "draft", "draft-plan.js"));
