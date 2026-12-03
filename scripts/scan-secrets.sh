#!/usr/bin/env bash
# Scan the repository for committed secrets before publishing to GitHub.
# Uses Gitleaks (https://github.com/gitleaks/gitleaks).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v gitleaks >/dev/null 2>&1; then
  cat >&2 <<'EOF'
gitleaks is not installed. Install it, then re-run this script:
  - macOS:   brew install gitleaks
  - Linux:   download a release from https://github.com/gitleaks/gitleaks/releases
             (or: go install github.com/zricethezav/gitleaks/v8@latest)
EOF
  exit 2
fi

echo "== Scanning git history =="
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  gitleaks git --config .gitleaks.toml --redact --verbose .
fi

echo "== Scanning working tree (files that would be committed) =="
gitleaks dir --config .gitleaks.toml --redact --verbose .

echo "== Checking that .env is ignored =="
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  if git ls-files --error-unmatch .env >/dev/null 2>&1; then
    echo "ERROR: .env is tracked by git. Run: git rm --cached .env" >&2
    exit 1
  fi
  git check-ignore -q .env && echo ".env is ignored. OK"
fi
echo "No secrets found."
