#!/usr/bin/env bash
# super-board installer.
# Copies skills/, scripts/, workflows/ and the guard hooks once into the target
# project's shared .agents/ tree, links them into each agent host's folder, and
# merges the hook settings into .claude/settings.json (backed up first, never duplicated).
#
# Usage:
#   ./install.sh [--no-hooks] [--protect-main] [--hosts claude,codex,opencode] [target-project-dir]
#   ./install.sh --remove-emil-skills [target-project-dir]
# Defaults to the current working directory. --no-hooks skips the guard hooks
# and leaves settings.json untouched. --protect-main also wires the opt-in
# guard that blocks direct and force pushes to main/master/base_branch; with
# --no-hooks it installs that one guard alone. --hosts (or --hosts=…) adds host
# folders to link; .claude/ is always linked. The installer asks nothing:
# super-board onboard asks the questions (protect main is one of them).
#
# Layout: .agents/{skills/<skill>,bin,workflows,hooks} hold the files. Each host
# folder (.claude/ always; .codex/ and .opencode/ when that folder already exists,
# a config "host" key names it, super-board-host.sh reports it, or --hosts asks)
# gets one link per skill under skills/ and one link per file under bin/,
# workflows/ and hooks/. Nothing that is not super-board's is touched. Where a
# link cannot be made (Windows without symlink rights) the file is copied.
# Settings and run state (.claude/settings.json, .claude/super-board/) stay put.
#
# Output is grouped with emojis, one line per group of files (failures still name
# the file). Environment: SUPER_BOARD_QUIET_NEXT=1 prints only the "🔧 installing"
# group — get.sh sets it and prints its own header and summary around it.
#
# An older super-board already in the target (a different skills/super-board/VERSION,
# or one with no VERSION) is recorded in .claude/super-board/upgrade.json
# {from, to, added_skills}; onboard's 🔍 Checks finishes the upgrade and lists it.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOKS=1
PROTECT=0
REMOVE_EMIL=0
TARGET=""
ASKED_HOSTS=""
want_hosts=0
for arg in "$@"; do
  if [ "$want_hosts" -eq 1 ]; then ASKED_HOSTS="$ASKED_HOSTS,$arg"; want_hosts=0; continue; fi
  case "$arg" in
    --no-hooks) HOOKS=0 ;;
    --protect-main) PROTECT=1 ;;
    --remove-emil-skills) REMOVE_EMIL=1 ;;
    --hosts) want_hosts=1 ;;
    --hosts=*) ASKED_HOSTS="$ASKED_HOSTS,${arg#--hosts=}" ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    -*) echo "unknown option: $arg" >&2; exit 64 ;;
    *) TARGET="$arg" ;;
  esac
done
[ "$want_hosts" -eq 0 ] || { echo "--hosts needs a list, e.g. --hosts claude,codex" >&2; exit 64; }
TARGET="${TARGET:-$PWD}"

# Primary: the board and its lanes. Secondary: standalone helpers the lanes
# can call (visual, git-sync, ui-refine-loop, pr-security-review). Worktree cleanup (cleanup-wt) is a
# hook, not a skill: it ships with the guard hooks below.
PRIMARY_SKILLS="super-board super-build super-qa super-review super-collect"
SECONDARY_SKILLS="visual git-sync ui-refine-loop pr-security-review full-stop babysit-pr file-pr leaving-pr-comments retro"
EMIL_SKILLS="emil-design-eng ui-research animation-vocabulary"
ALL_SKILLS="$PRIMARY_SKILLS $SECONDARY_SKILLS"

if [ ! -d "$TARGET" ]; then
  echo "target directory not found: $TARGET" >&2
  exit 64
fi
TARGET="$(cd "$TARGET" && pwd -P)"
EMIL_INSTALLER="$REPO_ROOT/scripts/super-board-emil-skills.py"
if [ "$REMOVE_EMIL" -eq 1 ]; then
  exec python3 "$EMIL_INSTALLER" remove "$TARGET"
fi

# Hosts: claude always; codex/opencode when asked, configured or detected.
HOSTS="claude"
add_host() { case " $HOSTS " in *" $1 "*) ;; *) HOSTS="$HOSTS $1" ;; esac; }
for h in $(echo "$ASKED_HOSTS" | tr ',' ' '); do
  case "$h" in
    claude|codex|opencode) add_host "$h" ;;
    *) echo "unknown host: $h (use claude, codex or opencode)" >&2; exit 64 ;;
  esac
done
for h in codex opencode; do [ ! -d "$TARGET/.$h" ] || add_host "$h"; done
for h in $(python3 - "$TARGET/.claude/super-board/configs" <<'PY'
import glob, json, os, sys
for p in sorted(glob.glob(os.path.join(sys.argv[1], "*.json"))):
    try:
        h = json.load(open(p)).get("host")
    except Exception:
        continue
    if h in ("codex", "opencode"):
        print(h)
PY
); do add_host "$h"; done
[ "$(bash "$REPO_ROOT/scripts/super-board-host.sh" 2>/dev/null || true)" != codex ] || add_host codex

QUIET="${SUPER_BOARD_QUIET_NEXT:-}"
PACK_VERSION="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION" 2>/dev/null || echo '?')"
SHARED="$TARGET/.agents"
project_path() { python3 "$REPO_ROOT/scripts/super-board-install-paths.py" "$TARGET" "$@"; }
shared_paths_inside() { project_path "$SHARED" "$SHARED/skills" "$SHARED/bin" "$SHARED/workflows" "$SHARED/hooks"; }
if ! shared_paths_inside; then
  SHARED="$TARGET/.claude/super-board/pack"
  if ! shared_paths_inside; then
    echo "   ! installation skipped: shared pack destinations resolve outside the project" >&2
    exit 1
  fi
  echo "   ! .agents/ resolves outside the project — using .claude/super-board/pack/" >&2
fi

# Closeout state also exists on projects that skipped onboard or used an
# earlier installer. Keep it out of the clean-checkout check on the next run.
for state in pr-wait retro-locks; do
  state_dir="$TARGET/.claude/super-board/$state"
  if project_path "$state_dir" "$state_dir/.gitignore"; then
    mkdir -p "$state_dir"
    if [ ! -e "$state_dir/.gitignore" ]; then
      (set -C; printf '*\n' > "$state_dir/.gitignore") || [ -f "$state_dir/.gitignore" ]
    fi
  fi
done

# Read the previous version before the copy overwrites VERSION. An install made
# before .agents/ existed keeps its VERSION under .claude/skills/super-board.
PREV_VERSION=""
for d in "$SHARED/skills/super-board" "$TARGET/.claude/skills/super-board"; do
  if [ -d "$d" ]; then
    PREV_VERSION="$(tr -d '[:space:]' < "$d/VERSION" 2>/dev/null || echo 'older')"
    [ -n "$PREV_VERSION" ] || PREV_VERSION="older"
    break
  fi
done
ADDED_SKILLS=""
if [ -n "$PREV_VERSION" ]; then
  for skill in $ALL_SKILLS $EMIL_SKILLS; do
    [ -e "$SHARED/skills/$skill" ] || [ -e "$TARGET/.claude/skills/$skill" ] || ADDED_SKILLS="$ADDED_SKILLS $skill"
  done
fi

[ -n "$QUIET" ] || echo "🧩 super-board $PACK_VERSION → $TARGET"
echo "🔧 installing"

# Resolve all skill paths before replacing anything. A destination can contain
# the pack (or a linked source skill); clearing it would destroy our input.
# A destination inside its source would instead recursively copy into itself.
SKILL_SOURCES=()
for skill in $ALL_SKILLS; do SKILL_SOURCES+=("$REPO_ROOT/skills/$skill"); done
python3 - "$REPO_ROOT" "$TARGET" "$HOSTS" "$SHARED" "${SKILL_SOURCES[@]}" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
target = Path(sys.argv[2])
folders = [Path(sys.argv[4])] + [target / ("." + h) for h in sys.argv[3].split()]
for source in map(Path, sys.argv[5:]):
    skill = source.name
    src = source.resolve()
    for folder in folders:
        try:
            dest = (folder / "skills" / skill).resolve()
        except (OSError, RuntimeError):
            continue
        if not dest.is_relative_to(target):
            continue
        if src == dest:
            continue
        if dest == root or dest in root.parents or dest in src.parents or src in dest.parents:
            sys.exit(f"    ✗ refusing to install {skill}: source and destination overlap ({dest})")
PY

# Keep a pending migration before replacing VERSION. A failed install must not
# rewrite a record that was already waiting for onboard.
UPGRADE_FILE="$TARGET/.claude/super-board/upgrade.json"
record_upgrade() {
  project_path "$UPGRADE_FILE" || {
    echo "    ✗ cannot record upgrade: $UPGRADE_FILE resolves outside the project" >&2
    return 1
  }
  python3 - "$UPGRADE_FILE" "$1" "$PREV_VERSION" "$PACK_VERSION" $ADDED_SKILLS <<'PY'
import json, os, sys, tempfile, time
from pathlib import Path

path, phase, previous, version, *added = sys.argv[1:]
record = Path(path).resolve()
try:
    old = json.loads(record.read_text(encoding="utf-8"))
    if not isinstance(old, dict) or not old.get("from") or not isinstance(old.get("added_skills", []), list):
        sys.exit(f"    ✗ cannot record upgrade: invalid record at {path}")
    if phase == "prepare":
        sys.exit(0)
except FileNotFoundError:
    if phase == "finish":
        sys.exit(0)
    old = {}
except (OSError, ValueError) as error:
    sys.exit(f"    ✗ cannot read upgrade record at {path}: {error}")

updated = {**old, "from": old.get("from", previous), "to": version,
           "added_skills": sorted(set(old.get("added_skills", []) + added))}
if updated == old:
    sys.exit(0)
updated["at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
record.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=record.parent, delete=False) as stream:
    json.dump(updated, stream, indent=2)
temp = Path(stream.name)
try:
    if phase == "prepare":
        try:
            os.link(temp, record)
        except FileExistsError:
            pass
    else:
        temp.replace(record)
finally:
    temp.unlink(missing_ok=True)
PY
}
if [ -n "$PREV_VERSION" ] && [ "$PREV_VERSION" != "$PACK_VERSION" ]; then
  record_upgrade prepare
  echo "   ⬆️  upgrade from $PREV_VERSION — onboard finishes it (config, labels, columns)"
fi

mkdir -p "$SHARED/skills" "$SHARED/bin" "$SHARED/workflows"

# Copy one skill into dest. A project may keep the real skill directories
# elsewhere and symlink them in — a layout some repos use to share one tree
# between agent hosts. `cp -R src dest/` fails outright on such a target ("Not a
# directory"), so resolve the link and write to where it actually points. That
# keeps the project's chosen layout instead of replacing it with a plain copy.
# Returns 1 when the skill was skipped.
install_skill() {
  local skill="$1" dest="$2" src="$3" note="" resolved
  if [ -L "$dest" ]; then
    # `cd -P` walks the link to its physical target in one step. Do NOT rebuild
    # the path from `readlink` output: `cd ""` SUCCEEDS in bash, so an empty
    # readlink silently leaves you in the parent, and the rm below then empties
    # the skills folder instead of one skill. That is not hypothetical — it deleted
    # 190 entries on a real repo on 2026-08-20 before this comment existed.
    resolved=$(cd -P "$dest" 2>/dev/null && pwd) || resolved=""
    if [ -z "$resolved" ]; then
      echo "    ✗ $skill is a symlink pointing nowhere — skipping rather than replacing it" >&2
      return 1
    fi
    if ! project_path "$dest"; then
      echo "    ! $dest resolves outside the project — left untouched" >&2
      return 1
    fi
    dest="$resolved"
    note=" (via symlink → ${resolved#$TARGET/})"
  fi

  # Belt and braces: whatever the resolution produced, it must be a path ENDING
  # in this skill's own name. Anything else is a bug in the line above, and the
  # blast radius of being wrong here is the user's entire skills tree.
  case "$dest" in
    */"$skill") : ;;
    *) echo "    ✗ refusing to write $skill: resolved to '$dest', which is not a $skill directory" >&2
       return 1 ;;
  esac

  # A self-vendored project can expose this very source through one or more
  # links. There is nothing to copy in that case; clearing dest erases src too.
  if [ "$src" -ef "$dest" ]; then
    echo "   ✓ $skill already uses the source directory"
    return 0
  fi

  # Replace the contents, not the directory itself, so a symlink stays a symlink.
  mkdir -p "$dest"
  rm -rf "${dest:?}/"* 2>/dev/null || true
  cp -R "$src/." "$dest/"
  [ -z "$note" ] || echo "   ✓ $skill$note"
}

# File destinations can be links into the pack too. -ef follows symlinks and
# also recognizes hard links, so cp never tries to overwrite its own input.
copy_file() {
  if [ -L "$2" ] && ! project_path "$2"; then
    echo "    ! $2 resolves outside the project — left untouched" >&2
    return 1
  fi
  if [ ! "$1" -ef "$2" ]; then
    cp "$1" "$2"
  fi
}

# Relative path from a host folder (physical) to the shared folder, so links
# survive a moved or freshly cloned project. Prints e.g. ../../.agents/skills.
relpath() {
  python3 - "$1" "$2" <<'PY'
import os, sys
print(os.path.relpath(os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])))
PY
}

COPIED=0
# Point <host>/<group>/<name> at .agents/<group>/<name>. Already resolving there
# (a link, or a whole folder linked into .agents/) → nothing to do. A user's own
# link elsewhere → keep it and write through it, as before .agents/ existed.
# super-board's own real file or directory → replaced by the link.
link_entry() {
  local host="$1" group="$2" name="$3" src_in_pack="$4" kind="$5" rel="$6"
  local shared="$SHARED/$group/$name" dest="$TARGET/.$host/$group/$name"
  [ -e "$shared" ] || return 0
  if [ -L "$shared" ] && ! project_path "$shared"; then return 0; fi
  [ "$dest" -ef "$shared" ] && return 0
  if [ -L "$dest" ]; then
    if [ "$kind" = dir ]; then install_skill "$name" "$dest" "$src_in_pack" || true
    elif [ ! "$dest" -ef "$src_in_pack" ]; then copy_file "$src_in_pack" "$dest" || true
    fi
    return 0
  fi
  case "$dest" in "$TARGET/.$host/$group/$name") : ;; *) return 0 ;; esac
  rm -rf "${dest:?}"
  ln -s "$rel/$name" "$dest" 2>/dev/null && return 0
  COPIED=1
  if [ "$kind" = dir ]; then mkdir -p "$dest" && cp -R "$shared/." "$dest/"; else cp "$shared" "$dest"; fi
}

for skill in $ALL_SKILLS; do
  source="$REPO_ROOT/skills/$skill"
  if [ ! -d "$source" ]; then
    echo "    ✗ missing $skill in repo — skipping" >&2
    continue
  fi
  install_skill "$skill" "$SHARED/skills/$skill" "$source" || true
done

SCRIPTS="super-board-project-verifier.py super-board-skills-ready.py super-board-calibration.py super-board-verification-ready.py super-board-gitlab.py super-board-github-read.py super-board-retro.py super-board-collect-state.py super-board-run.sh super-board-gh-guard.sh super-board-card.sh super-board-status.py super-board-wave-plan.sh super-board-lane.sh super-board-codex-lane.sh super-board-codex-wave.sh super-board-deps.sh super-board-preflight.sh super-board-merge-gate.sh super-board-merge-policy.py super-board-approval.py super-board-env-check.sh super-board-agents-md.py super-board-settings.py super-board-setup.py super-board-usage.sh super-board-throttle.sh super-board-host.sh super-board-pr-body.sh super-review-file-refactor.sh super-qa-file-bug.sh super-board-stop.sh"
for script in $SCRIPTS; do
  if [ -f "$REPO_ROOT/scripts/$script" ]; then
    if copy_file "$REPO_ROOT/scripts/$script" "$SHARED/bin/$script"; then chmod +x "$SHARED/bin/$script"; fi
  fi
done
WORKFLOWS="super-board-wave.js ui-refine-loop.js"
for wf in $WORKFLOWS; do
  if [ -f "$REPO_ROOT/workflows/$wf" ]; then
    copy_file "$REPO_ROOT/workflows/$wf" "$SHARED/workflows/$wf" || true
  fi
done

HOOK_FILES=""
if [ "$HOOKS" -eq 1 ]; then
  # hooks/*.py only: hooks/dev/ holds gates for repos that author skills, never installed.
  for h in "$REPO_ROOT"/hooks/*.py; do [ -f "$h" ] && HOOK_FILES="$HOOK_FILES $(basename "$h")"; done
elif [ "$PROTECT" -eq 1 ]; then
  HOOK_FILES="guard-protected-push.py"
fi
if [ -n "$HOOK_FILES" ]; then
  mkdir -p "$SHARED/hooks"
  for h in $HOOK_FILES; do
    if copy_file "$REPO_ROOT/hooks/$h" "$SHARED/hooks/$h"; then chmod +x "$SHARED/hooks/$h"; fi
  done
fi

GROUPS_="skills bin workflows"
[ -z "$HOOK_FILES" ] || GROUPS_="$GROUPS_ hooks"
LINKED=""
for host in $HOSTS; do
  LINKED="${LINKED:+$LINKED, }.$host"
  for group in $GROUPS_; do
    if ! project_path "$TARGET/.$host/$group"; then
      echo "   ! .$host/$group resolves outside the project — left untouched" >&2
      continue
    fi
    mkdir -p "$TARGET/.$host/$group"
    rel=$(relpath "$SHARED/$group" "$TARGET/.$host/$group")
    case "$group" in
      skills) for skill in $ALL_SKILLS; do
                link_entry "$host" skills "$skill" "$REPO_ROOT/skills/$skill" dir "$rel"; done ;;
      bin) for script in $SCRIPTS; do link_entry "$host" bin "$script" "$REPO_ROOT/scripts/$script" file "$rel"; done ;;
      workflows) for wf in $WORKFLOWS; do link_entry "$host" workflows "$wf" "$REPO_ROOT/workflows/$wf" file "$rel"; done ;;
      hooks) for h in $HOOK_FILES; do link_entry "$host" hooks "$h" "$REPO_ROOT/hooks/$h" file "$rel"; done ;;
    esac
  done
done
EMIL_RC=0
python3 "$EMIL_INSTALLER" install "$TARGET" $HOSTS || EMIL_RC=$?
if [ "$COPIED" -eq 1 ]; then
  echo "   ✓ skills, scripts and workflows → ${SHARED#$TARGET/}/ (copied into $LINKED: no symlinks here)"
else
  echo "   ✓ skills, scripts and workflows → ${SHARED#$TARGET/}/ (linked from $LINKED)"
fi

SETTINGS_PY="$REPO_ROOT/scripts/super-board-settings.py"
# Stdlib-only merge (scripts/super-board-settings.py): keeps every existing key
# and hook, adds each guard command once per event + matcher, backs the file up
# before writing, and leaves an invalid settings.json untouched (exit 2).
# Prints one summary word for the settings line; the helper's own lines (an
# invalid-JSON refusal) go to stderr untouched.
merge_settings() {
  local had=0 res rc=0
  [ -f "$TARGET/.claude/settings.json" ] && had=1
  res=$(python3 "$SETTINGS_PY" hooks "$TARGET/.claude/settings.json" "$@" 2>&1) || rc=$?
  if [ "$rc" -eq 2 ]; then printf '%s\n' "$res" >&2; echo "not valid JSON — left untouched"
  elif echo "$res" | grep -q "already present"; then echo "already present"
  elif [ "$had" -eq 1 ]; then echo "backup kept"
  else echo "new file"; fi
}

if { [ "$HOOKS" -eq 1 ] || [ "$PROTECT" -eq 1 ]; } &&
   ! project_path "$TARGET/.claude/settings.json" "$TARGET/.claude/hooks"; then
  echo "   ! Claude hooks skipped: settings or hook directory is outside the project" >&2
elif [ "$HOOKS" -eq 1 ]; then
  set -- $HOOK_FILES; n=$#
  SNIPPETS=("$REPO_ROOT/hooks/settings-snippet.json")
  if ! python3 "$REPO_ROOT/hooks/guard-animation.py" --skill-available "$TARGET" ||
     ! project_path "$TARGET/.claude/hooks/guard-animation.py" ||
     [ ! -f "$TARGET/.claude/hooks/guard-animation.py" ]; then
    echo "   ! animation guard skipped: emil-design-eng or its hook is unavailable" >&2
    SNIPPETS+=(--skip-animation)
    n=$((n - 1))
  fi
  if [ "$PROTECT" -eq 1 ]; then SNIPPETS+=("$REPO_ROOT/hooks/settings-protect-main.json"); fi
  echo "   🛡️  $n guard hooks → .claude/settings.json ($(merge_settings "${SNIPPETS[@]}"))"
elif [ "$PROTECT" -eq 1 ]; then
  # --no-hooks --protect-main: the one guard asked for, nothing else. This is the
  # command onboard names when its protect-main question finds no guard script.
  echo "   🛡️  --no-hooks: only the push guard → .claude/settings.json ($(merge_settings "$REPO_ROOT/hooks/settings-protect-main.json"))"
else
  echo "   ⏭️  guard hooks skipped (--no-hooks)"
fi

# Skipped links can leave a readable shared copy but no usable Claude install.
# Check the host paths even when the external helper skills were already present.
python3 - "$REPO_ROOT/scripts/super-board-skills-ready.py" "$TARGET/.claude" $SCRIPTS <<'PY'
from pathlib import Path
from runpy import run_path
import sys

readable = run_path(sys.argv[1])["readable"]
host = Path(sys.argv[2])
paths = [host / "skills/super-board/SKILL.md", *(host / "bin" / name for name in sys.argv[3:])]
missing = [str(path) for path in paths if not readable(path)]
if missing:
    sys.exit("    ✗ super-board installation incomplete: missing or unreadable\n        " + "\n        ".join(missing))
PY
[ "$EMIL_RC" -eq 0 ] || exit "$EMIL_RC"

# AGENTS.md: a re-install refreshes the managed super-board block and touches
# nothing outside its markers. No block yet → onboard writes it (with consent).
if [ -f "$TARGET/AGENTS.md" ] && project_path "$TARGET/AGENTS.md" && grep -q '^<!-- super-board:begin' "$TARGET/AGENTS.md"; then
  python3 "$REPO_ROOT/scripts/super-board-agents-md.py" block --root "$TARGET" \
    --template "$REPO_ROOT/skills/super-board/references/agents-md-block.md" \
    --version "$PACK_VERSION" >/dev/null 2>&1 \
    && echo "   📜 AGENTS.md: super-board block refreshed" \
    || echo "   ! AGENTS.md: couldn't refresh the super-board block — onboard repairs it"
fi
if [ -f "$TARGET/CLAUDE.md" ] && ! grep -m1 -v '^[[:space:]]*$' "$TARGET/CLAUDE.md" | grep -qx '@AGENTS.md'; then
  echo "   ! CLAUDE.md holds its own rules — onboard offers a merge"
fi

# A retry can succeed after VERSION changed but before a pending migration ran.
if [ -f "$UPGRADE_FILE" ] && project_path "$UPGRADE_FILE"; then
  record_upgrade finish
fi

if [ -z "$QUIET" ]; then
  echo "🎉 super-board $PACK_VERSION is installed"
  echo "👉 next: open Claude Code here and run /super-board onboard"
fi
