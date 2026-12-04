#!/usr/bin/env node
// tools/package_unlisted_draft.mjs
// Packages the DDF draft tool from a git ref into an output directory suitable
// for deployment as a Cloudflare Pages project at /draft/.
//
// Usage:
//   node tools/package_unlisted_draft.mjs [ref] [outdir]
//
//   ref    git ref to read files from (default: origin/claude/draft-phase1)
//   outdir output directory (default: .unlisted/draft-site)
//
// Rules:
//   - Reads all files with `git show <ref>:<path>`; never checks out or modifies the branch.
//   - Copies app/draft/* to outdir/draft/
//   - Copies app/trade-value-chart/assets/lineup-parameters.json to outdir/draft/lineup-parameters.json
//   - Rewrites the EXACT one occurrence of "../trade-value-chart/assets/lineup-parameters.json"
//     in draft-app.js to "lineup-parameters.json"; fails if not exactly one.
//   - Every HTML file gets a robots noindex meta if missing.
//   - Writes _headers, draft/start-here.txt, draft/unlisted-manifest.json.
//   - No robots.txt or sitemap.

import { execSync } from "node:child_process";
import { mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(__dirname, "..");

const ref = process.argv[2] || "origin/claude/draft-phase1";
const outDir = process.argv[3] || join(REPO_ROOT, ".unlisted", "draft-site");

function gitShow(refPath) {
  return execSync(`git show "${refPath}"`, { cwd: REPO_ROOT });
}

function gitRevParse(r) {
  return execSync(`git rev-parse "${r}"`, { cwd: REPO_ROOT }).toString().trim();
}

function gitLsTree(r, path) {
  return execSync(`git ls-tree --name-only "${r}" "${path}"`, { cwd: REPO_ROOT })
    .toString()
    .trim()
    .split("\n")
    .filter(Boolean);
}

function write(filePath, data) {
  mkdirSync(dirname(filePath), { recursive: true });
  if (typeof data === "string") {
    writeFileSync(filePath, data, "utf8");
  } else {
    writeFileSync(filePath, data);
  }
}

function ensureNoindexMeta(html) {
  if (/<meta[^>]+noindex/i.test(html)) return html;
  // Insert after <head> tag or before </head>
  if (/<\/head>/i.test(html)) {
    return html.replace(/<\/head>/i, '    <meta name="robots" content="noindex, nofollow">\n</head>');
  }
  // Fallback: prepend
  return '<meta name="robots" content="noindex, nofollow">\n' + html;
}

// ---- Main ------------------------------------------------------------------

console.log(`[package_unlisted_draft] ref=${ref} outDir=${outDir}`);

// Resolve sha
let sha;
try {
  sha = gitRevParse(ref);
} catch (e) {
  console.error(`[package_unlisted_draft] ERROR: cannot resolve ref "${ref}": ${e.message}`);
  process.exit(1);
}
console.log(`[package_unlisted_draft] resolved ${ref} → ${sha}`);

// List draft app files
const draftFiles = gitLsTree(ref, "app/draft/");
if (!draftFiles.length) {
  console.error("[package_unlisted_draft] ERROR: no files found at app/draft/ in ref");
  process.exit(1);
}
console.log(`[package_unlisted_draft] found ${draftFiles.length} draft files`);

// Browser scripts the draft page loads from outside app/draft/, bundled under draft/vendor/.
// Under /draft/ their original ../ paths would resolve outside the tool and 404 on the live site.
const VENDOR = {
  "../trade-value-chart/assets/value-model.js": { src: "app/trade-value-chart/assets/value-model.js", dest: "vendor/value-model.js" },
  "../v2/roster-paste.js": { src: "app/v2/roster-paste.js", dest: "vendor/roster-paste.js" },
  "../next/rosterparse.js": { src: "app/next/rosterparse.js", dest: "vendor/rosterparse.js" },
  "../next/league-paste.js": { src: "app/next/league-paste.js", dest: "vendor/league-paste.js" },
};
const vendorUsed = new Set();

// Copy draft files
const manifest = { ref, sha, files: [] };

for (const fullPath of draftFiles) {
  // gitLsTree returns full paths like "app/draft/foo.js"; strip the prefix.
  const filename = fullPath.replace(/^app\/draft\//, "");
  const refPath = `${ref}:${fullPath}`;
  const destPath = join(outDir, "draft", filename);
  let content = gitShow(refPath);

  if (filename === "draft-app.js") {
    // Rewrite the lineup-parameters path: exactly one occurrence required.
    const src = content.toString("utf8");
    const target = "../trade-value-chart/assets/lineup-parameters.json";
    const occurrences = src.split(target).length - 1;
    if (occurrences !== 1) {
      console.error(
        `[package_unlisted_draft] ERROR: expected exactly 1 occurrence of "${target}" in draft-app.js, found ${occurrences}`
      );
      process.exit(1);
    }
    const rewritten = src.replace(target, "lineup-parameters.json");
    write(destPath, rewritten);
    console.log(`[package_unlisted_draft] rewrote lineup-parameters path in draft-app.js`);
  } else if (filename.endsWith(".html")) {
    let html = ensureNoindexMeta(content.toString("utf8"));
    for (const [from, vendor] of Object.entries(VENDOR)) {
      const attr = `src="${from}"`;
      const count = html.split(attr).length - 1;
      if (count === 0) continue;
      if (count !== 1) {
        console.error(`[package_unlisted_draft] ERROR: expected at most 1 ${attr} in ${filename}, found ${count}`);
        process.exit(1);
      }
      html = html.replace(attr, `src="${vendor.dest}"`);
      vendorUsed.add(from);
    }
    const outside = html.match(/(?:src|href)="\.\.\/[^"]*"/g);
    if (outside) {
      console.error(`[package_unlisted_draft] ERROR: ${filename} still references paths outside /draft/: ${outside.join(", ")}`);
      process.exit(1);
    }
    write(destPath, html);
  } else {
    write(destPath, content);
  }

  const bytes = Buffer.isBuffer(content) ? content.length : Buffer.byteLength(content, "utf8");
  manifest.files.push({ path: `draft/${filename}`, bytes });
}

// Copy lineup-parameters.json
const lpRefPath = `${ref}:app/trade-value-chart/assets/lineup-parameters.json`;
let lpContent;
try {
  lpContent = gitShow(lpRefPath);
} catch (e) {
  console.error(`[package_unlisted_draft] ERROR: cannot read lineup-parameters.json: ${e.message}`);
  process.exit(1);
}
const lpDest = join(outDir, "draft", "lineup-parameters.json");
write(lpDest, lpContent);
manifest.files.push({ path: "draft/lineup-parameters.json", bytes: lpContent.length });
console.log(`[package_unlisted_draft] copied lineup-parameters.json (${lpContent.length} bytes)`);

// Copy the vendored scripts the packaged pages now point at.
for (const from of vendorUsed) {
  const { src, dest } = VENDOR[from];
  let body;
  try {
    body = gitShow(`${ref}:${src}`);
  } catch (e) {
    console.error(`[package_unlisted_draft] ERROR: cannot read ${src}: ${e.message}`);
    process.exit(1);
  }
  write(join(outDir, "draft", dest), body);
  manifest.files.push({ path: `draft/${dest}`, bytes: body.length, source: src });
  console.log(`[package_unlisted_draft] bundled ${src} as draft/${dest}`);
}

// Write _headers (at the outDir root so it covers all paths served by this Pages project)
const headersContent = `/*
  X-Robots-Tag: noindex, nofollow, noarchive
  Referrer-Policy: no-referrer
  Access-Control-Allow-Origin: *
  X-Content-Type-Options: nosniff
`;
write(join(outDir, "_headers"), headersContent);
manifest.files.push({ path: "_headers", bytes: Buffer.byteLength(headersContent, "utf8") });

// Write start-here.txt
// List what the package actually holds (draft files, bundled data, vendor scripts, _headers),
// at their served paths, plus the two files written below.
const draftFileList = manifest.files
  .map((f) => `  ${f.path}${f.source ? ` (bundled from ${f.source})` : ""}`)
  .concat(["  draft/start-here.txt", "  draft/unlisted-manifest.json"])
  .join("\n");
const startHereContent = `DDF Draft Tool — Unlisted Package
===================================
What it is:
  A static fantasy football draft assistant app.
  Deployed to Cloudflare Pages as a separate unlisted project.
  Served under /draft/ via the ddf Pages project forwarding function.

Pages:
  draft/index.html   — main draft tool UI

Data loaded and from where:
  draft/lineup-parameters.json — league scoring parameters (bundled at package time)
    source: app/trade-value-chart/assets/lineup-parameters.json @ ${ref}
    (original path ../trade-value-chart/assets/lineup-parameters.json was rewritten)

  Supabase (read-only via publishable key in draft-data.js):
    - Player trade values, projections, and draft-day data
    - RLS enforces read-only access

Source ref: ${ref}
Commit sha: ${sha}

Files:
${draftFileList}

Built: ${new Date().toISOString()}
`;
write(join(outDir, "draft", "start-here.txt"), startHereContent);
manifest.files.push({
  path: "draft/start-here.txt",
  bytes: Buffer.byteLength(startHereContent, "utf8"),
});

// Write unlisted-manifest.json
const manifestJson = JSON.stringify(manifest, null, 2);
write(join(outDir, "draft", "unlisted-manifest.json"), manifestJson);
manifest.files.push({
  path: "draft/unlisted-manifest.json",
  bytes: Buffer.byteLength(manifestJson, "utf8"),
});

console.log(`[package_unlisted_draft] done. Output in ${outDir}`);
console.log(`[package_unlisted_draft] total files: ${manifest.files.length}`);
// Wrangler bundles any functions/ folder in the directory it runs from. Run from the repo
// root, it would ship the /arc and /draft forwarders into the draft project, which would
// then answer every request with 503. Always serve or deploy from inside the package.
console.log(`[package_unlisted_draft] serve or deploy ONLY from inside the package (needs Jeremy's yes to deploy):`);
console.log(`  cd ${outDir} && npx wrangler@3 pages deploy . --project-name <draft-project> --branch main`);
