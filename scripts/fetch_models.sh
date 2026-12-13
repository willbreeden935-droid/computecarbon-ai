#!/usr/bin/env bash
# Download the four open-weight GGUF models used in the published benchmark run from Docker Hub's ai/ namespace
# and verify their sha256 digests. Usage: bash scripts/fetch_models.sh [dest_dir]   (about 4.2 GB)
set -euo pipefail
DEST=${1:-models}; mkdir -p "$DEST"
fetch() { repo=$1; tag=$2; out=$3; sha=$4
  tok=$(curl -s "https://auth.docker.io/token?service=registry.docker.io&scope=repository:ai/$repo:pull" | python3 -c "import sys,json;print(json.load(sys.stdin)['token'])")
  curl -fSL -o "$DEST/$out.gguf" -H "Authorization: Bearer $tok" "https://registry-1.docker.io/v2/ai/$repo/blobs/sha256:$sha"
  echo "$sha  $DEST/$out.gguf" | sha256sum -c -; }
fetch smollm2 360m-q4_K_M smollm2-360m 16c7f1667fea34bacad196a57b548effcb37614db4ab5677a20c8c7b823b9e63
fetch gemma3 1b-q4_K_M gemma3-1b 8270790f3ab69fdfe860b7b64008d9a19986d8df7e407bb018184caa08798ebd
fetch qwen3 1.7b-q4_K_M qwen3-1.7b b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897
fetch llama3.2 3B-Q4_K_M llama3.2-3b 91651317fc958f8e6b4f1414cd71e2529ad335b4a6af9c3add2f5f09c822fba0
