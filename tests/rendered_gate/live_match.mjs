// How live.mjs decides that two build tags, or two addresses, are the same (JEG-1604). Pure, so node can test it alone.

const TAG = /^(tv-\d{8}-\d{4})-([0-9a-f]{7,40})$/;

// git shortens a commit id to 7 characters in a shallow clone and to 9 in a full one, so the workflow's tag and the
// publisher's tag for one commit differ in length. Same commit time, and one id starts with the other: same build.
export function sameBuild(a, b) {
  const x = TAG.exec(a || ""), y = TAG.exec(b || "");
  if (!x || !y) return a === b;
  return x[1] === y[1] && (x[2].startsWith(y[2]) || y[2].startsWith(x[2]));
}

// Cloudflare Pages serves values.html at /values and redirects the old address there: one page, two spellings.
export function samePage(a, b) {
  const page = (u) => { const x = new URL(String(u)); return x.origin + x.pathname.replace(/\.html$/, ""); };
  return page(a) === page(b);
}
