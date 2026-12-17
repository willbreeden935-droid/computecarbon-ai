#!/usr/bin/env bash
# Build the browser extension and publish its ZIP + data bundle on the website.
set -euo pipefail
cd "$(dirname "$0")/.."
python scripts/export_extension_bundle.py
python scripts/export_openwebui_filter.py
mkdir -p docs/integrations/openwebui && cp integrations/openwebui/computecarbon_filter.py docs/integrations/openwebui/
cd extension
[ -d node_modules ] || npm ci
npx wxt zip
cd ..
mkdir -p docs/extension
V=$(node -p "require('./extension/package.json').version")
cp "extension/.output/computecarbon-extension-$V-chrome.zip" "docs/extension/computecarbon-extension-$(node -p "require('./extension/package.json').version").zip"
ls -la docs/extension
