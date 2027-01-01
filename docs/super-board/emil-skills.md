# Emil Kowalski skills

`install.sh` fetches missing skills from [emilkowalski/skills at 3ee2f06](https://github.com/emilkowalski/skills/tree/3ee2f065beba5b627beba0217d79d17b9c2a8423).
This also covers installs started by `get.sh` and onboarding repair.
Each downloaded skill includes the upstream MIT license.

- `emil-design-eng` is required by the Claude Code hook for animation edits.
- `ui-research` and `animation-vocabulary` are available when needed.

Install and upgrade preserve existing skills and user edits. The installer
writes only within the project. If `.agents` points outside the project, missing
skills can be installed in project-local host directories. An unreadable
destination or failed download makes installation fail with a diagnostic.

Run `./install.sh --remove-emil-skills <project>` to remove unchanged entries
created by the installer. Entries without ownership records stay in place.

Offline tests can supply a local archive path via `SUPER_BOARD_EMIL_TARBALL`.
The default installer downloads the full pinned commit from GitHub.
