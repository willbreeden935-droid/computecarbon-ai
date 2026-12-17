#!/usr/bin/env bash
# Build the browser extension and publish its ZIP + data bundle on the website.
set -euo pipefail
cd "$(dirname "$0")/.."
python scripts/export_extension_bundle.py
cd extension
[ -d node_modules ] || npm ci
npx wxt zip
cd ..
mkdir -p docs/extension
cp extension/.output/computecarbon-extension-*-chrome.zip "docs/extension/computecarbon-extension-$(node -p "require('./extension/package.json').version").zip"
ls -la docs/extension
