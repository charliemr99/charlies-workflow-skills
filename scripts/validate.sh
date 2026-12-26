#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILLS_DIR=""
PYTHON_BIN="${PYTHON:-python3}"
CODEX_VALIDATOR="${VALIDATOR:-$ROOT_DIR/scripts/vendor/openai-skill-creator/quick_validate.py}"
UVX_BIN="${UVX:-uvx}"
REFERENCE_VALIDATOR="${REFERENCE_VALIDATOR:-skills-ref==0.1.1}"

usage() {
  cat <<'USAGE'
Usage: scripts/validate.sh [options]

Options:
  --skills-dir PATH
      Check strict, flat Agent Skills copies (e.g. Codex). Use doctor.sh
      for installed Claude Code or Cursor invocation extensions.
  --validator PATH
      Path to the commit-pinned Codex quick_validate.py.
  --python PATH
      Python executable for package checks and the Codex validator.
  --uvx PATH
      uvx executable used for the pinned Agent Skills reference validator.
  -h, --help
      Show this help.
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skills-dir)
      SKILLS_DIR="${2:?Missing value for --skills-dir}"
      shift 2
      ;;
    --validator)
      CODEX_VALIDATOR="${2:?Missing value for --validator}"
      shift 2
      ;;
    --python)
      PYTHON_BIN="${2:?Missing value for --python}"
      shift 2
      ;;
    --uvx)
      UVX_BIN="${2:?Missing value for --uvx}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! -f "$CODEX_VALIDATOR" ]]; then
  echo "Codex validator not found: $CODEX_VALIDATOR" >&2
  exit 1
fi
if [[ -n "$SKILLS_DIR" && ! -d "$SKILLS_DIR" ]]; then
  echo "Skills directory not found: $SKILLS_DIR" >&2
  exit 1
fi
if ! command -v "$UVX_BIN" >/dev/null 2>&1; then
  echo "uvx is required for the pinned Agent Skills reference validator." >&2
  exit 1
fi

if [[ -z "$SKILLS_DIR" ]]; then
  for script in "$ROOT_DIR"/scripts/*.sh "$ROOT_DIR"/skills/*/scripts/*.sh; do
    bash -n "$script"
  done
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_check_skill_relationships.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_skill_package.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_baseline.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_media.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_state.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_selection.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_matrix.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_doctor.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_routes.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_eval_stack.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/eval-stack.py" --check-readme
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_mode.py"
  "$PYTHON_BIN" -B "$ROOT_DIR/packages/pstack/tests/test_run_state.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_stack_publishing.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_check_lifecycle_proof.py"
  # Project installs check for shadowing skills under HOME. Keep fixtures isolated.
  (
    fixture_home="$(mktemp -d)"
    trap 'rm -rf -- "$fixture_home"' EXIT
    export HOME="$fixture_home"
    "$PYTHON_BIN" "$ROOT_DIR/scripts/test_eval_workflow.py"
    "$PYTHON_BIN" "$ROOT_DIR/scripts/test_eval_full_lifecycle.py"
  )
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_check_workflow_contract.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/test_check_content_workflow_contract.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/check-skill-relationships.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/check-lifecycle-proof.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/check-workflow-contract.py"
  "$PYTHON_BIN" "$ROOT_DIR/scripts/check-content-workflow-contract.py"
  echo "Validating strict source metadata (adapter copies tested separately)"
  sources=("$ROOT_DIR/skills"/* "$ROOT_DIR/workflows"/*)
else
  echo "Validating strict flat copies; use doctor.sh for harness-specific metadata"
  sources=("$SKILLS_DIR"/*)
fi

for skill_dir in "${sources[@]}"; do
  [[ -d "$skill_dir" ]] || continue
  if [[ ! -f "$skill_dir/SKILL.md" ]]; then
    echo "Skipping non-skill directory: $skill_dir"
    continue
  fi
  skill_name="$(basename "$skill_dir")"
  echo "Validating with Codex validator: $skill_name"
  "$PYTHON_BIN" "$CODEX_VALIDATOR" "$skill_dir"
  echo "Validating with Agent Skills reference: $skill_name"
  "$UVX_BIN" --from "$REFERENCE_VALIDATOR" agentskills validate "$skill_dir"
done

if [[ -z "$SKILLS_DIR" ]]; then
  echo "All bundled skills and package contracts are valid."
else
  echo "Flat skill metadata validation complete."
fi
