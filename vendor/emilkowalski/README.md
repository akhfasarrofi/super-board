# Emil Kowalski skills

Source snapshot from [emilkowalski/skills at 3ee2f06](https://github.com/emilkowalski/skills/tree/3ee2f065beba5b627beba0217d79d17b9c2a8423).
Each bundled skill carries the upstream MIT license. `install.sh` copies these
local files into missing skill paths. Install and upgrade keep existing skill
directories and links, including local edits.

- `emil-design-eng` is required by the Claude Code hook when changing web motion.
- `ui-research` and `animation-vocabulary` are available when needed.

Run `./install.sh --remove-emil-skills <project>` from the pack to remove
unchanged Emil skills and links created by this installer. Entries from earlier
installs without ownership records stay in place. This command removes the
bundled skills only. The animation guard is configured in `.claude/settings.json`.
