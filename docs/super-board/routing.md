# Which path do I take?

Pick the path by what you have. Every path ends in tickets. Then the number of tickets picks who builds them.

## 1. Plan: from what you have to tickets

| You have | Do this |
|---|---|
| A clear idea | Clarify the idea with the Owner → `agent-skills:spec-driven-development` → `agent-skills:planning-and-task-breakdown` |
| A big, foggy idea, too big for one session | Explore constraints with the Owner → `agent-skills:spec-driven-development` → `agent-skills:planning-and-task-breakdown` |
| Bugs and errors | `/super-collect` → findings doc → `agent-skills:spec-driven-development` → `agent-skills:planning-and-task-breakdown` |

- `/super-collect` finds problems (Sentry, PostHog, issues, PRs, code shape), checks each one, and writes one findings doc.
- `agent-skills:spec-driven-development` writes the spec.
- `agent-skills:planning-and-task-breakdown` cuts the spec into small tickets.

## 2. Build: count the tickets

| Tickets | Who builds | What it is like |
|---|---|---|
| 1–5 | `agent-skills:incremental-implementation` | Fast. One session. No QA lane. |
| 6 or more, or you want to walk away | super-board | Build → QA (with the security check) → Review → merge gate |

On super-board, the tickets go to **Backlog**. Run `/super-board lint`, move the good ones to **Ready**, then `/super-board run`.

## 3. Deploy

super-deploy is planned. It is not built yet.
