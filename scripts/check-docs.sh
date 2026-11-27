#!/usr/bin/env bash
# Documentation checks:
#   1. every relative link and #anchor in the Markdown files resolves (Python, no extra packages)
#   2. every Mermaid diagram parses (Node.js; pinned mermaid + jsdom are installed into
#      .tools/mermaid-check/ on first use, which needs internet access once)
# Step 2 is skipped with a warning when node/npm are not installed.
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
cd "$REPO_ROOT"

MERMAID_VERSION="11.17.2"
JSDOM_VERSION="26.1.0"
mapfile -t docs < <(find . -maxdepth 2 -name '*.md' -not -path './.*' -not -path './results/*' | sort)

python3 scripts/check_links.py

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  warn "SKIPPED: Mermaid check (node/npm not installed)"
  exit 0
fi
dir="${TOOLS_DIR}/mermaid-check"
if [[ ! -f "${dir}/node_modules/mermaid/package.json" ]] \
  || [[ "$(node -p "require('${dir}/node_modules/mermaid/package.json').version")" != "$MERMAID_VERSION" ]]; then
  log "Installing mermaid@${MERMAID_VERSION} and jsdom@${JSDOM_VERSION} into ${dir}"
  mkdir -p "$dir"
  [[ -f "${dir}/package.json" ]] || printf '{"name": "mermaid-check", "private": true}\n' > "${dir}/package.json"
  npm install --prefix "$dir" --no-audit --no-fund --silent "mermaid@${MERMAID_VERSION}" "jsdom@${JSDOM_VERSION}"
fi
cp scripts/check-mermaid.mjs "${dir}/check-mermaid.mjs"
node "${dir}/check-mermaid.mjs" "${docs[@]}"
