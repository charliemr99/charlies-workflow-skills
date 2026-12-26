#!/usr/bin/env bash
set -euo pipefail

# Archive only the committed distribution. Keep manifest digests and legacy
# receipt identities identical to the source checkout.
if [[ $# != 1 || -e "$1" || -L "$1" ]]; then
  echo "Usage: bash scripts/package-codex.sh NEW_ARCHIVE.tar.gz" >&2
  exit 2
fi
output="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cd "$(dirname "$0")/.."
git archive --format=tar.gz --prefix=charlies-stack/ \
  --add-virtual-file=charlies-stack/CODEX_ONLY:codex \
  --output="$output" HEAD -- \
  README.md LICENSE THIRD_PARTY_NOTICES.md assets docs manifest.json \
  profiles packages skills workflows evals/stack-baseline.json \
  scripts/{install,update,doctor,uninstall}.sh \
  scripts/{skill-package,skill_relationships,stack_doctor,stack_mode,stack_selection,stack_state}.py
