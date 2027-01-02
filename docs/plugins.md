# Native plugin installation

Use a checkout of the super-board pack. Set `PACK` to its absolute path. Run the
install and lane commands from the target project. All hosts share the same
`skills/` directory and its references.

| CLI | Package entry | Install or load | Official sources |
|---|---|---|---|
| Claude Code | `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` | `claude plugin marketplace add "$PACK"` then `claude plugin install super-board@super-board` | [Plugins](https://code.claude.com/docs/en/plugins/overview), [headless](https://code.claude.com/docs/en/headless) |
| Codex | `plugin.json` and `.agents/plugins/marketplace.json` | `codex plugin marketplace add "$PACK"` then `codex plugin add super-board@super-board` | [Plugin packaging](https://developers.openai.com/plugins/build/plugins), [headless](https://learn.chatgpt.com/docs/non-interactive-mode) |
| Antigravity | `plugin.json` | `agy plugin validate "$PACK" --strict` then `agy plugin install "$PACK"`. For workspace scope, place the plugin folder in `.agents/plugins/super-board/`. | [Plugin packaging](https://antigravity.google/docs/build-plugins/), [workspace plugins](https://antigravity.google/docs/plugins/), [headless](https://antigravity.google/docs/cli/headless/) |
| Gemini CLI | `gemini-extension.json` | `gemini extensions install "$PACK"`. Approve the source folder and extension at the prompts. | [Extension reference](https://geminicli.com/docs/extensions/reference/), [headless](https://geminicli.com/docs/cli/headless/) |
| Cursor CLI | `.cursor-plugin/plugin.json` | Pass `--plugin-dir "$PACK"` to `agent` for each local session. | [Official plugin repository and schema](https://github.com/cursor/plugins), `agent --help` from the [official installer](https://cursor.com/install) |
| Grok Build | `plugin.json` | `grok plugin install "$PACK"`. For a single session, pass `--plugin-dir "$PACK"`. | [Plugin formats](https://docs.grok.com/build/agents-window/reference/plugins), [CLI reference](https://docs.grok.com/build/cli/reference), [headless](https://docs.grok.com/build/cli/headless-scripting) |

The manifests expose skills. For a GitHub-backed lane, install project runtime
files using `bash "$PACK/install.sh" "$PWD"` and complete [onboarding](../skills/super-board/references/onboard.md).
Pass the lane skill, issue or PR, config, and expected evidence in the headless
prompt. Approve only the tools the lane needs in your host. Use the
[board host guide](hosts.md) for automated waves. The per-CLI commands below
exercise the standalone Review lane on a local branch.

## Reproduce the headless Review fixture

Create a fresh fixture per CLI. It has two local commits, no remote, and one
acceptance criterion with an executable check. The prompt requests the installed
`super-review` skill and its report format. Sign in to the CLI you want to test.
Run the command from the fixture root after installing or loading the plugin.

```bash
bash "$PACK/tests/fixtures/plugin-lane/setup.sh" "$FIXTURE"
cd "$FIXTURE"
prompt=$(cat "$PACK/tests/fixtures/plugin-lane/prompt.txt")
```

For the Antigravity workspace run, copy the package manifest and skills into
the fixture before starting `agy`. The native install check uses a separate
Antigravity profile.

```bash
mkdir -p .agents/plugins/super-board
cp "$PACK/plugin.json" .agents/plugins/super-board/
cp -R "$PACK/skills" .agents/plugins/super-board/
printf '/.agents/\n' >> .git/info/exclude
```

| CLI | Headless command |
|---|---|
| Claude Code | `claude -p --no-session-persistence --strict-mcp-config --add-dir "$PACK" --tools 'Skill,Read,Glob,Grep,Bash' --allowedTools 'Bash(git diff *),Bash(git status *),Bash(git log *),Bash(git merge-base *),Bash(bash verify.sh)' --output-format stream-json --verbose -- "/super-board:super-review $prompt"` |
| Codex | `codex --no-daemon -a never exec --ephemeral --json -s read-only -- "$prompt"` |
| Antigravity | `agy --no-server --sandbox --settings '{"permissions":{"allow":["command(git)","command(bash verify.sh)"],"deny":["write_file(*)","command(gh)"]}}' -p "$prompt" --output-format stream-json --print-timeout 120s` |
| Gemini CLI | `gemini -p "$prompt" --output-format json` |
| Cursor CLI | `agent --plugin-dir "$PACK" --mode plan --sandbox enabled -p --output-format stream-json -- "$prompt"` |
| Grok Build | `grok --no-auto-update -p "$prompt" --output-format json` |

A pass requires a plugin skill load, a Review verdict with evidence, and a tool
result from `bash verify.sh` with exit 0 and `PASS: receipt total key and amount`.
Check `git status --short` and the branch tip after the run. A CLI exit of 0
with a blocked or missing report does not pass.

## Verification on Linux

The repeated Claude, Codex, and Antigravity checks used plugin version 3.3.0
from `git archive 471067e524e981457c274dc0e9a2dc0b67128506`. All three Review
fixtures finished on `review` at `1379d16` with clean working trees and no
remotes. The installed or workspace-loaded skill trees matched the archive.
The original Antigravity run log also reports 1.6.7.

| CLI and version | Install or load result | Headless Review result |
|---|---|---|
| Claude Code 2.1.358 | Native marketplace install of `super-board@super-board` in an isolated profile. Init listed `super-board:super-review`. | Merge-ready. Loaded the namespaced skill and linked report format. `bash verify.sh` exited 0 and returned `PASS: receipt total key and amount`. |
| Codex 0.180.0 | Native marketplace install of `super-board@super-board` in an isolated `CODEX_HOME` outside `/tmp`, where Codex can create its sandbox helpers. | Merge-ready. Read the skill and report format from the native cache. `bash verify.sh` exited 0 and returned `PASS: receipt total key and amount`. |
| Antigravity 1.6.7 | `agy plugin validate "$PACK" --strict` passed with 14 skills. `agy plugin install "$PACK"` installed and enabled the package in an isolated profile. | Merge-ready. A separate fixture used the workspace copy at `.agents/plugins/super-board/` and an existing Google login. Loaded the skill and report format from that copy. `bash verify.sh` exited 0 and returned `PASS: receipt total key and amount`. |
| Gemini CLI 0.74.1 | Local extension install and `gemini extensions list` confirmed it enabled with 14 skills. | **Belum diuji.** Headless exited 41. The isolated profile had no configured auth method or API credential. |
| Cursor CLI 2026.12.29-c9d2c23 | Manifest passed validation against the official [Cursor schema](https://github.com/cursor/plugins/blob/main/schemas/plugin.schema.json). **Belum diuji** in the CLI. | **Belum diuji.** `agent --plugin-dir … -p` exited 1 with `Authentication required` before the session loaded. |
| Grok Build 2.0.31 | `grok plugin install "$PACK" --trust` installed one plugin and `grok plugin list` listed `super-board`. | **Belum diuji.** Headless exited 1 with `Not signed in`. |

`python3 tests/test_plugin_packages.py` passed four tests. The regression check
reproduced all three broken QA references before the fix and rejected a
`./skills` marketplace target for both Claude and Codex.
`bash tests/run-safety.sh` returned `PASS: 69 safety suites`, including the
package tests.

## Upstream draft review

| Draft | Decision |
|---|---|
| [#81](https://github.com/EricTechPro/super-board/pull/81) | Defer host detection and board-config updates until Antigravity is a board wave backend. Native plugin discovery works at workspace scope. |
| [#82](https://github.com/EricTechPro/super-board/pull/82) | Reuse the idea of scoped headless permissions. Defer the hook adapter with the wave backend. The draft writer offers a global wildcard for commands and file access. The fixture uses session-level grants for Git and its verifier. |
| [#83](https://github.com/EricTechPro/super-board/pull/83) | Reuse `agy -p` and its structured output as the native invocation. The draft's dedicated lane launcher predates the fork's shared lane runner. A future wave backend belongs in that runner. |
| [#84](https://github.com/EricTechPro/super-board/pull/84) | Defer the `--agy` wave routing, quota snapshots, and fallback policy. They apply to autonomous wave dispatch. |
