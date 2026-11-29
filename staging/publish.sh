#!/usr/bin/env bash
# Publish staging/account/ to the signed-in app's own address, ddf-app/ddf-app.github.io
# (https://ddf-app.github.io, Jeremy 2026-11-28: "Free GitHub org"), and turn the old
# datadrivenfootball/ddf-staging site into redirects that keep each page, query and #fragment.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
gh repo clone ddf-app/ddf-app.github.io "$work" -- -q
rsync -a --delete --exclude .git "$here/account/" "$work/"
touch "$work/.nojekyll"
# The unpublished DDF ESPN extension, as a zip the staging page links to (load unpacked).
( cd "$here" && rm -rf "$work/.ext" && mkdir -p "$work/.ext/ddf-espn-extension" && cp extension/manifest.json extension/background.js extension/popup.html "$work/.ext/ddf-espn-extension/" \
  && cd "$work/.ext" && zip -qr -X "$work/ddf-espn-extension.zip" ddf-espn-extension ) && rm -rf "$work/.ext"
# Version-stamp the page's own files so phones never pair a new page with a cached old script.
ver="$(git -C "$here" rev-parse --short HEAD)-$(date +%s)"
sed -i.bak -e "s|src=\"app.js\"|src=\"app.js?v=$ver\"|" -e "s|href=\"connect-page.css\"|href=\"connect-page.css?v=$ver\"|" "$work/index.html" && rm "$work/index.html.bak"
cd "$work"
git add -A
if git diff --cached --quiet; then echo "staging already up to date"; exit 0; fi
git commit -q -m "Publish the DDF app from fantasy-tools $(git -C "$here" rev-parse --short HEAD) (JEG-1732)"
git push -q origin HEAD:main
echo "published: https://ddf-app.github.io/"

# Old address: one redirect page per app page (an old DDF ESPN bookmark lands on /ddf-staging/#espn=...,
# so the fragment must travel with the redirect).
old="$(mktemp -d)"
trap 'rm -rf "$work" "$old"' EXIT
gh repo clone datadrivenfootball/ddf-staging "$old" -- -q
find "$old" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
touch "$old/.nojekyll"
for f in "$work"/*.html; do
  name="$(basename "$f")"; target="https://ddf-app.github.io/${name/#index.html/}"
  printf '<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><title>DDF moved</title>\n<script>location.replace("%s"+location.search+location.hash)</script>\n<p>DDF moved to <a href="%s">%s</a>.</p>\n' "$target" "$target" "$target" > "$old/$name"
done
cd "$old"; git add -A
if ! git diff --cached --quiet; then git commit -q -m "Redirect to https://ddf-app.github.io (JEG-1732)"; git push -q origin HEAD:main; fi
echo "old address now redirects: https://datadrivenfootball.github.io/ddf-staging/"
