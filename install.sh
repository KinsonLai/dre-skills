#!/usr/bin/env bash
set -euo pipefail

# Portable installer for dre-skills (Claude Code, OpenAI Codex, generic SKILL.md agents).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILLS_SRC="${SCRIPT_DIR}/skills"

TARGET="all"
CUSTOM_DIR=""
PROJECT_DIR=""
MODE="symlink"
DRY_RUN=0
UNINSTALL=0
FORCE=0
NO_DEPS=0
SELECTED_SKILL=""

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --target <all|claude|codex|agents>  Target ecosystem(s) globally or with --project (default: all)
  --dir <path>                        Install into a custom skills directory
  --project <repo-path>               Install into <repo-path>/.claude/skills, .codex/skills, .agents/skills
  --skill <name>                      Install one skill (dre | dre-harvest | dre-verify); auto-includes sibling 'dre'
  --no-deps                           Skip automatic sibling-skill dependency installation
  --copy                              Copy files instead of symlinking
  --force                             Replace existing non-symlink directories
  --uninstall                         Remove installed dre skills from target dir(s)
  --dry-run                           Print actions without modifying the filesystem
  -h, --help                          Show this help message
EOF
}

require_arg() {
  if [[ $# -lt 2 || -z "${2}" ]]; then
    echo "error: option $1 requires a value" >&2
    exit 2
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      require_arg "$@"
      TARGET="$2"
      shift 2
      ;;
    --dir)
      require_arg "$@"
      CUSTOM_DIR="$2"
      shift 2
      ;;
    --project)
      require_arg "$@"
      PROJECT_DIR="$2"
      shift 2
      ;;
    --skill)
      require_arg "$@"
      SELECTED_SKILL="$2"
      shift 2
      ;;
    --no-deps)
      NO_DEPS=1
      shift
      ;;
    --copy)
      MODE="copy"
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --uninstall)
      UNINSTALL=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

declare -a DESTS=()
if [[ -n "${CUSTOM_DIR}" ]]; then
  DESTS+=("${CUSTOM_DIR}")
else
  BASE_DIR="${PROJECT_DIR:-${HOME}}"
  case "${TARGET}" in
    all)
      DESTS+=("${BASE_DIR}/.claude/skills" "${BASE_DIR}/.codex/skills" "${BASE_DIR}/.agents/skills")
      ;;
    claude)
      DESTS+=("${BASE_DIR}/.claude/skills")
      ;;
    codex)
      DESTS+=("${BASE_DIR}/.codex/skills")
      ;;
    agents)
      DESTS+=("${BASE_DIR}/.agents/skills")
      ;;
    *)
      echo "error: invalid --target: ${TARGET} (expected all|claude|codex|agents)" >&2
      exit 2
      ;;
  esac
fi

declare -a SKILLS=()
if [[ -n "${SELECTED_SKILL}" ]]; then
  if [[ ! -d "${SKILLS_SRC}/${SELECTED_SKILL}" || ! -f "${SKILLS_SRC}/${SELECTED_SKILL}/SKILL.md" ]]; then
    echo "error: skill not found: ${SELECTED_SKILL}" >&2
    exit 2
  fi
  if [[ "${SELECTED_SKILL}" != "dre" && ${NO_DEPS} -eq 0 && ${UNINSTALL} -eq 0 ]]; then
    echo "note: '${SELECTED_SKILL}' depends on sibling skill 'dre' for scripts/dre.py; installing 'dre' as well (use --no-deps to skip)."
    SKILLS+=("dre")
  fi
  SKILLS+=("${SELECTED_SKILL}")
else
  for d in "${SKILLS_SRC}"/*; do
    [[ -d "${d}" && -f "${d}/SKILL.md" ]] && SKILLS+=("$(basename "${d}")")
  done
fi

if [[ ${#SKILLS[@]} -eq 0 ]]; then
  echo "error: no skills found under ${SKILLS_SRC}" >&2
  exit 1
fi

run_or_echo() {
  if [[ ${DRY_RUN} -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

for dest in "${DESTS[@]}"; do
  if [[ ${UNINSTALL} -eq 1 ]]; then
    for s in "${SKILLS[@]}"; do
      target_path="${dest}/${s}"
      if [[ -L "${target_path}" ]]; then
        run_or_echo rm "${target_path}"
        echo "removed symlink: ${target_path}"
      elif [[ -d "${target_path}" ]]; then
        if [[ ${FORCE} -eq 1 ]]; then
          run_or_echo rm -rf "${target_path}"
          echo "removed dir: ${target_path}"
        else
          echo "skip non-symlink dir (use --force to remove): ${target_path}" >&2
        fi
      else
        echo "absent: ${target_path}"
      fi
    done
    continue
  fi

  run_or_echo mkdir -p "${dest}"
  for s in "${SKILLS[@]}"; do
    src_path="${SKILLS_SRC}/${s}"
    target_path="${dest}/${s}"
    if [[ -L "${target_path}" ]]; then
      run_or_echo rm "${target_path}"
    elif [[ -e "${target_path}" ]]; then
      if [[ ${FORCE} -eq 1 ]]; then
        run_or_echo rm -rf "${target_path}"
      else
        echo "error: ${target_path} already exists and is not a symlink (use --force)" >&2
        exit 1
      fi
    fi

    if [[ "${MODE}" == "copy" ]]; then
      run_or_echo cp -R "${src_path}" "${target_path}"
      echo "copied: ${target_path}"
    else
      run_or_echo ln -s "${src_path}" "${target_path}"
      echo "linked: ${target_path} -> ${src_path}"
    fi
  done
done

if [[ ${UNINSTALL} -eq 0 ]]; then
  if command -v python3 >/dev/null 2>&1; then
    py_ver="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    echo "python3 detected: ${py_ver} (helper CLI requires >= 3.10, stdlib only)"
  else
    echo "warning: python3 not found; SKILL.md files work, helper script dre.py needs Python 3.10+" >&2
  fi
  echo ""
  echo "60-second first win (scan + starter .dre/ scaffold on any messy module):"
  echo "  python3 \"${SKILLS_SRC}/dre/scripts/dre.py\" quickstart ./path/to/messy-module"
  echo "Or run the full before/after demo:"
  echo "  python3 \"${SCRIPT_DIR}/demo/run_demo.py\""
fi
