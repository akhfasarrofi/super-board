#!/usr/bin/env bash
# Tests get.sh, the one-line installer, offline: the pack is served as a local
# file:// tarball (SUPER_BOARD_TARBALL), and npx is a stub on PATH that logs its
# arguments instead of reaching the network. Each case installs into a fresh
# temp target and checks what landed.
set -euo pipefail
cd "$(dirname "$0")/.."
PACK="$PWD"
GET="$PACK/get.sh"

fail() { echo "FAIL: $1" >&2; exit 1; }
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
export SUPER_BOARD_EMIL_TARBALL="$WORK/emil.tgz"
python3 tests/emil_fixture.py "$SUPER_BOARD_EMIL_TARBALL"

# A tarball shaped like GitHub's: one top-level folder holding the pack.
mkdir -p "$WORK/src/super-board-test"
tar -cf - --exclude ./.git --exclude ./evals --exclude ./docs . | tar -xf - -C "$WORK/src/super-board-test"
tar -czf "$WORK/pack.tgz" -C "$WORK/src" super-board-test
export SUPER_BOARD_TARBALL="file://$WORK/pack.tgz"

# Stubs: npx records its argv; gh and jq exist so no warnings fire.
mkdir -p "$WORK/bin"
cat > "$WORK/bin/npx" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "$NPX_LOG"
[ "${4:-}" = addyosmani/agent-skills ] || exit 0
[ "${ADDY_INSTALL_MODE:-}" != no-files ] || exit 0
shift 5
while [ "$1" != -a ]; do
  mkdir -p ".agents/skills/$1" .claude/skills
  printf 'upstream fixture\n' > ".agents/skills/$1/SKILL.md"
  ln -s "../../.agents/skills/$1" ".claude/skills/$1"
  shift
done
EOF
printf '#!/bin/sh\nexit 0\n' > "$WORK/bin/gh"
printf '#!/bin/sh\nexit 0\n' > "$WORK/bin/jq"
chmod +x "$WORK/bin/"*
export PATH="$WORK/bin:$PATH"
export NPX_LOG="$WORK/npx.log"
export HOME="$WORK/home"; mkdir -p "$HOME"   # keep the real ~/.claude/skills out of the "already present" check

unset CODEX_HOME SUPER_BOARD_SKILLS_HOME SUPER_BOARD_SKILLS_CATALOG
export SUPER_BOARD_HOST=claude

bash -n "$GET" || fail "get.sh has a syntax error"

# 1 — default install into --target: pack lands, hooks wired, helper skills called.
T="$WORK/t1"; mkdir -p "$T"; : > "$NPX_LOG"
out=$(bash "$GET" --target "$T" 2>&1) || fail "default install exited non-zero: $out"
for s in super-board super-build super-qa super-review super-collect visual git-sync ui-refine-loop pr-security-review; do
  [ -f "$T/.claude/skills/$s/SKILL.md" ] || fail "skill $s not installed"
done
[ -x "$T/.claude/bin/super-board-run.sh" ] || fail "dispatcher script not installed"
[ -f "$T/.claude/workflows/super-board-wave.js" ] || fail "workflow not installed"
[ -f "$T/.claude/settings.json" ] || fail "hooks were not merged into settings.json"
ADDY_SKILLS="api-and-interface-design code-review-and-quality debugging-and-error-recovery documentation-and-adrs git-workflow-and-versioning incremental-implementation planning-and-task-breakdown spec-driven-development test-driven-development"
grep -Fxq -- "-y skills@latest add addyosmani/agent-skills --skill $ADDY_SKILLS -a claude-code codex opencode -y" "$NPX_LOG" \
  || fail "get.sh should fetch the nine Addy skills from upstream"
for skill in $ADDY_SKILLS; do
  grep -qx 'upstream fixture' "$T/.claude/skills/$skill/SKILL.md" || fail "missing upstream skill $skill"
done
! grep -q 'add mattpocock/skills' "$NPX_LOG" || fail "get.sh fetched Matt's plugin"
grep -q 'add cloudflare/security-audit-skill --skill security-audit -a claude-code -y' "$NPX_LOG" \
  || fail "security-audit step not called (npx log: $(cat "$NPX_LOG"))"
echo "$out" | grep -q '/super-board onboard' || fail "summary is missing the next step"
n=$(printf '%s\n' "$out" | grep -c '/super-board onboard' || true)
[ "$n" -eq 1 ] || fail "the next step should be printed once, got $n times: $out"

# 2 — flags pass through to install.sh, positional target works from piped stdin.
T="$WORK/t2"; mkdir -p "$T"; : > "$NPX_LOG"
bash -s -- --protect-main --no-helper-skills "$T" < "$GET" >/dev/null 2>&1 || fail "piped install with --protect-main failed"
grep -q 'guard-protected-push' "$T/.claude/settings.json" || fail "--protect-main was not passed through to install.sh"
[ ! -s "$NPX_LOG" ] || fail "--no-helper-skills still called npx (security-audit included)"

# 3 — --no-hooks passes through: no settings.json, no hooks dir.
T="$WORK/t3"; mkdir -p "$T"
bash "$GET" --no-hooks --no-helper-skills --target "$T" >/dev/null 2>&1 || fail "--no-hooks install failed"
[ ! -e "$T/.claude/settings.json" ] || fail "--no-hooks still wrote settings.json"
[ -f "$T/.claude/skills/super-board/SKILL.md" ] || fail "--no-hooks install skipped the skills"

# 4 — Addy files already present and security-audit in the lockfile: npx is not called.
T="$WORK/t4"; mkdir -p "$T"; : > "$NPX_LOG"
mkdir -p "$T/.claude/skills"
for skill in $ADDY_SKILLS; do
  cp -R "$WORK/t1/.agents/skills/$skill" "$T/.claude/skills/"
done
printf '{"skills":{"security-audit":{"source":"cloudflare/security-audit-skill"}}}\n' > "$T/skills-lock.json"
out=$(bash "$GET" --target "$T" 2>&1) || fail "install with helpers present failed"
[ ! -s "$NPX_LOG" ] || fail "helper skills already present, but npx was called"
echo "$out" | grep -q '^🧠 helper skills: already installed$' || fail "summary should say helper skills are already installed"
echo "$out" | grep -q '^🔒 security-audit: already installed$' || fail "summary should say security-audit is already installed"

# 4b — a stale lockfile must not hide missing Addy files.
T="$WORK/t4b"; mkdir -p "$T"; : > "$NPX_LOG"
printf '{"skills":{"test-driven-development":{"source":"addyosmani/agent-skills"}}}\n' > "$T/skills-lock.json"
out=$(bash "$GET" --target "$T" 2>&1) || fail "install with stale lockfile failed"
grep -q 'add addyosmani/agent-skills' "$NPX_LOG" || fail "stale lockfile prevented Addy install"
grep -q 'cloudflare/security-audit-skill' "$NPX_LOG" || fail "security-audit missing, but npx did not fetch it"
echo "$out" | grep -q '^🔒 security-audit: installed$' || fail "security-audit line wrong: $out"

# 4c — an installer that exits zero without files should report an Addy failure.
T="$WORK/t4c"; mkdir -p "$T"
out=$(ADDY_INSTALL_MODE=no-files bash "$GET" --target "$T" 2>&1) || fail "pack install should finish: $out"
echo "$out" | grep -q '^🧠 helper skills: failed — 🔍 Checks retries it$' || fail "missing Addy files reported as installed"

# 5 — a target that isn't a directory is refused, and nothing is written.
: > "$WORK/a-file"
if bash "$GET" --target "$WORK/a-file" >/dev/null 2>&1; then fail "a file as target was accepted"; fi
if bash "$GET" --target "$WORK/missing" >/dev/null 2>&1; then fail "a missing target was accepted"; fi
[ ! -e "$WORK/missing" ] || fail "a refused target was created"

# 6 — an unknown flag reaches install.sh, which rejects it; get.sh fails.
T="$WORK/t6"; mkdir -p "$T"
if bash "$GET" --bogus --no-helper-skills --target "$T" >/dev/null 2>&1; then fail "unknown flag was swallowed"; fi

# 7 — a bad tarball URL fails cleanly and leaves no temp folder behind.
T="$WORK/t7"; mkdir -p "$T"
mkdir -p "$WORK/tmp7"
if TMPDIR="$WORK/tmp7" SUPER_BOARD_TARBALL="file://$WORK/nope.tgz" bash "$GET" --no-helper-skills --target "$T" >/dev/null 2>&1; then
  fail "missing tarball was accepted"
fi
[ -z "$(ls -A "$WORK/tmp7")" ] || fail "temp folder was left behind after a failed download"

# 8 — grouped output, in the spec's order: header · checks · download · installing ·
#     helper skills · security-audit · 🎉 · 👉. One line per group of files, no per-file list.
T="$WORK/t8"; mkdir -p "$T"; printf '# Rules\n- pnpm\n' > "$T/CLAUDE.md"; : > "$NPX_LOG"
out=$(bash "$GET" --target "$T" 2>&1) || fail "grouped-output install failed: $out"
order=$(printf '%s\n' "$out" | grep -oE '^(🧩|🔍|📦|🔧|🧠|🔒|🎉|👉)' | tr -d '\n')
[ "$order" = "🧩🔍📦🔧🧠🔒🎉👉" ] || fail "groups out of order ($order): $out"
printf '%s\n' "$out" | grep -q '^   ✓ curl · tar · python3 · gh · jq · node$' || fail "checks line wrong: $out"
printf '%s\n' "$out" | grep -q '^   🛡️  7 guard hooks → .claude/settings.json (new file)$' || fail "guard line wrong: $out"
printf '%s\n' "$out" | grep -q '^   ! CLAUDE.md holds its own rules — onboard offers a merge$' || fail "CLAUDE.md hint missing: $out"
printf '%s\n' "$out" | grep -q '^🧠 helper skills: installed$' || fail "helper line wrong: $out"
[ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -le 13 ] || fail "output should stay ≤ 13 lines: $out"

# 9 — Node missing: the checks line marks it ✗ and helper skills wait for 🔍 Checks.
T="$WORK/t9"; mkdir -p "$T"
# /usr/bin can contain node on Linux. Keep only the tools this install uses.
NOBIN="$WORK/bin-nonode"; mkdir -p "$NOBIN"
for t in bash id curl tar gzip python3 mktemp mkdir rm dirname tr cp ln chmod grep basename sed gh jq; do
  ln -s "$(command -v "$t")" "$NOBIN/$t"
done
out=$(PATH="$NOBIN" bash "$GET" --target "$T" 2>&1) || fail "install without node failed: $out"
printf '%s\n' "$out" | grep -q '✗ node' || fail "missing node should be marked ✗: $out"
printf '%s\n' "$out" | grep -q '^🧠 helper skills: skipped — 🔍 Checks will fix this$' || fail "helper line should defer to Checks: $out"
printf '%s\n' "$out" | grep -q '^🔒 security-audit: skipped — 🔍 Checks will fix this$' || fail "security-audit line should defer to Checks: $out"

# 10 — Claude-only user helpers cannot satisfy a Codex install.
test_codex_host() {
  local target="$WORK/t10" home="$WORK/claude-only" skill out
  mkdir -p "$target"
  : > "$NPX_LOG"
  for skill in $ADDY_SKILLS; do
    mkdir -p "$home/.claude/skills/$skill"
    printf 'Claude-only fixture\n' > "$home/.claude/skills/$skill/SKILL.md"
  done
  out=$(HOME="$home" bash "$GET" --hosts=codex --target "$target" 2>&1)
  grep -q 'add addyosmani/agent-skills' "$NPX_LOG" ||
    fail "Claude-only helpers prevented Codex installation: $out"
  printf '%s\n' "$out" | grep -q '^🧠 helper skills: installed$' ||
    fail "Codex helper install summary is wrong: $out"
  HOME="$home" python3 "$target/.claude/bin/super-board-skills-ready.py" --root "$target" --host codex --profile setup >/dev/null ||
    fail "Codex cannot resolve the installed helpers"
}

# 11 — the downloaded ref decides which helper pack to install.
test_legacy_ref() {
  local target="$WORK/t11" pack="$WORK/src/super-board-test" out
  mkdir -p "$target"
  : > "$NPX_LOG"
  printf '#!/usr/bin/env bash\nnpx -y skills@latest add mattpocock/skills --skill "*" -a claude-code -y\n' > "$pack/get.sh"
  tar -czf "$WORK/legacy.tgz" -C "$WORK/src" super-board-test
  out=$(SUPER_BOARD_TARBALL="file://$WORK/legacy.tgz" bash "$GET" --ref v3.1.2 --target "$target" 2>&1)
  grep -Fxq -- "-y skills@latest add mattpocock/skills --skill * -a claude-code -y" "$NPX_LOG" ||
    fail "old ref did not fetch Matt Pocock helpers: $out"
  ! grep -q 'add addyosmani/agent-skills' "$NPX_LOG" ||
    fail "old ref fetched Addy helpers"
}

regressions=0
(test_codex_host) || regressions=1
(test_legacy_ref) || regressions=1
T="$WORK/remove"; mkdir -p "$T"
bash "$GET" --target "$T" >/dev/null
: > "$NPX_LOG"
bash "$GET" --remove-emil-skills --target "$T" >/dev/null
[ ! -s "$NPX_LOG" ] || fail "Emil removal ran upstream installers"
[ ! -e "$T/.claude/skills/emil-design-eng" ] || fail "Emil removal kept the unchanged install"
[ -f "$T/.claude/skills/super-board/SKILL.md" ] || fail "Emil removal touched the board skill"
T="$WORK/linked"; mkdir -p "$T" "$WORK/external"
ln -s "$WORK/external" "$T/.agents"
: > "$NPX_LOG"
bash "$GET" --target "$T" > "$WORK/linked.log" 2>&1
[ ! -s "$NPX_LOG" ] || fail "external directory did not stop upstream installers"
[ -z "$(ls -A "$WORK/external")" ] || fail "install wrote outside the project"
[ -f "$T/.claude/skills/emil-design-eng/SKILL.md" ] || fail "Emil fallback was not installed"
[ "$regressions" -eq 0 ] || exit 1

echo "PASS: test-get.sh (15 cases)"
