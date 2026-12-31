# Decision policy for super-board workers

Workers run unattended. When the issue forces a judgment call the issue body
does not settle, the worker resolves it with the **decision ladder** below and
records the choice in the commit — it never blocks on the user.

This file replaces the former `gstack-voting.md`. The `gstack` CLI and the
`superpowers` / `gsd` skill packs are no longer dependencies; everything below
runs with the skills listed in the skill map or with plain inline reasoning.

**The advisor panel is gone as of 2.2.0.** It convened `grilling` inside a
worker that is forbidden to ask the user anything — and `grilling`'s own
contract is "put each question to them and wait." A worker either stalled on
it or answered its own questions, which is inline reasoning wearing a costume.
Ticket ambiguity is now caught upstream, where a human is actually present:
`super-board lint` routes vague and multi-interpretation issues through
the Owner before the loop ever starts. See `../../super-board/references/lint.md`.

## Skill map

The vocabulary every super-board worker uses. Left column is the intent; right
column is the skill to invoke.

| Intent | Skill |
| --- | --- |
| Build a feature or fix a bug test-first | `agent-skills:test-driven-development` |
| Deliver a ticket against a spec or acceptance criteria | `agent-skills:incremental-implementation` |
| Root-cause a hard bug or perf regression | `agent-skills:debugging-and-error-recovery` |
| Review a diff before approving it | `agent-skills:code-review-and-quality` |
| Design a module interface / find deepening opportunities | `agent-skills:api-and-interface-design` |
| Pin domain terminology or record an ADR | `agent-skills:documentation-and-adrs` |
| Resolve an in-progress merge/rebase conflict | `agent-skills:git-workflow-and-versioning` |
| Prove a claim before calling work done | `verification-before-completion` |
| Decide *which kind* of test a change needs | `testing-strategy` |
| Write a unit or integration test (TS/JS) | `vitest` |
| Write a browser e2e spec | `playwright-best-practices` |

Verification and coverage are inline policies. The readiness report points to them as fallbacks.
The Addy helpers are installed from the local pack and resolved by `super-board-skills-ready.py`.

Keep attended planning and clarification in `super-collect` or `super-board lint`.
Readiness rejects known interactive helpers. Inspect any custom helper before
using it. If it requires human input or approval, use the human gate.

## Test localisation ladder

- **Discipline** — `agent-skills:test-driven-development`. Seams, red-green order, assertion
  anti-patterns. Deliberately agnostic about the *kind* of test, which is why
  it is not enough alone.
- **Placement** — the localisation ladder. Walk down and stop at the first rung
  that still reproduces: (1) call the module directly → unit; (2) wire real
  collaborators → integration; (3) drive a browser → e2e; (4) needs a live
  third party → not a test, file a mock/contract gap. Write it at the rung you
  stopped on, not the rung you found it on.
- **Mechanics** — the repo decides the library, so read `package.json`. TS/JS
  unit and integration → `vitest`. Browser e2e → `playwright-best-practices`.

Choose coverage from the changed behavior and risk. Map each acceptance
criterion to an observable assertion. Cover the normal path and credible
edge or failure paths. Focus on boundaries such as validation, persistence,
authorization, and browser behavior where the change affects them. Reuse
sufficient existing coverage and skip assertions about implementation details.

Two gates before a test counts as done: it must go **red for the right reason**
against the unfixed code (a timeout or missing selector means you pinned the
harness, not the bug), and it must **survive a refactor** that leaves behaviour
unchanged.


**Before worker writes or worktree creation:** follow [skill readiness](../../super-board/references/skills-readiness.md).
Resolve this lane for the actual host, load the report's files/fallbacks, halt
on missing requirements and recheck each conditional helper before use.

## Label routing

A ticket already declares what kind of work it is. Reading that label is cheaper
and more reliable than having every worker re-derive its own skill set from the
issue prose — and it means the assignment happens when the ticket is written,
where a human can see it.

The type labels below are the ones this system already files: `super-qa` stamps
`bug`, `feature`, `ux`, `tests`, `docs`, `tech-debt`; `super-review` stamps
`refactor`. No new vocabulary.

| Type label | Skills the worker loads |
| --- | --- |
| `bug` | `agent-skills:debugging-and-error-recovery` → `agent-skills:test-driven-development` |
| `feature` | `agent-skills:incremental-implementation` → `agent-skills:test-driven-development` → `agent-skills:api-and-interface-design` |
| `ux` | `agent-skills:incremental-implementation` → `agent-skills:test-driven-development` |
| `refactor` | `agent-skills:api-and-interface-design` → `agent-skills:test-driven-development` |
| `tech-debt` | `agent-skills:api-and-interface-design` → `agent-skills:test-driven-development` |
| `tests` | `agent-skills:test-driven-development` (no product code — mechanics only) |
| `docs` | none of the above; **skip `test-driven-development`** — there is no behaviour to pin |
| *(no type label)* | `agent-skills:test-driven-development` |

Order matters where it is listed: diagnose before you write the red test, and
implement against the spec before you reach for design vocabulary.

**On top of the row, always:**

- `ponytail:ponytail` (full) — after you understand the problem, before you
  write any code, whatever the label. See "Simplest solution first" below.
- [Verify acceptance criteria](#verify-acceptance-criteria) before the final commit.
- `agent-skills:code-review-and-quality` — once against your own diff, merge-base as
  the fixed point. See "The decision ladder" above.

**On top of the row, when the situation calls for it:**

- `vitest` or `playwright-best-practices` — picked by walking the localisation
  ladder, never by label. A `ux` ticket whose defect reproduces in a pure
  function gets a unit test.
- [Choose test coverage](#test-localisation-ladder) when the issue leaves it open.
- `agent-skills:git-workflow-and-versioning` — on an in-progress conflict.
- `agent-skills:documentation-and-adrs` — when the change names a concept the
  domain glossary does not have.

**Precedence.** An explicit `Skills:` line in the issue body wins outright — it
replaces the row, it does not extend it. Label routing applies only when no
`Skills:` line is present. The always-list applies in both cases.

**Multiple type labels** — take the first row that matches, reading the table
top to bottom. A card labelled both `bug` and `refactor` is a bug first; the
refactor is a separate card.

## Simplest solution first

Invoke `ponytail:ponytail` (full) once the problem is understood and before the
first line of code. The ponytail plugin may not be installed; if the Skill call
fails, apply this fallback and carry on:

1. Climb the ladder, stop at the first rung that holds: does it need to exist at
   all? → already in this codebase? → stdlib? → native platform feature? →
   an already-installed dependency? → one line? → only then the minimum code.
2. No new dependency, abstraction, config or file the acceptance criteria do not need.
3. Bug fix = root cause: one guard in the shared function beats one per caller.
4. Never cut validation, security, data-loss protection or accessibility to shrink a diff.
5. Mark a deliberate corner with a `ponytail:` comment naming its ceiling.

Ponytail picks *how little* to write. It never overrides an acceptance
criterion, the `test-driven-development` red test, or the decision ladder below.

## The decision ladder

Most forks in a worker run are not gray at all — they are already settled by
something written down. Walk the ladder and **stop at the first rung that
answers the question**. Do not climb past a rung that gave you an answer.

```
  1  acceptance criteria   the issue body says which behaviour is correct
  2  repo precedent        an existing pattern in this codebase already does this
  3  smallest blast radius  neither settles it → least irreversible, smallest
                            scope, easiest to revert
  4  human gate            the fork is not yours to make → stop, exit non-zero
```

Rung 3 is the default resolution, not a coin flip: prefer the change that
touches fewer files, adds no public surface, and can be reverted by dropping
one commit. When two options tie on blast radius, take the one an existing test
already constrains.

For an authorized, unsettled technical rung-3 fork that introduces a new ownership boundary,
new/changed public interface, or architecture expensive to reverse, follow
[design preflight](../../super-board/references/design-preflight.md). An applicable supplied
design/spec/ADR answers the question at an earlier rung; follow it. Labels alone, ordinary
bugs and mechanical refactors do not trigger a comparison. Recheck conditional helper
readiness before use. Record the choice in the existing decision trailer below.
The comparison does not settle ambiguous product intent or waive any hard human gate.

## Verify acceptance criteria

1. Read the issue and its linked spec. Compare each acceptance criterion with
   the working diff from `git merge-base HEAD origin/<base>`. Identify the code
   and test or runtime observation that proves it.
2. Run the relevant checks on this revision. Record each command and outcome.
   For manual checks record the environment and observation. Mark skipped,
   failed, or inconclusive checks explicitly. A claim needs fresh evidence.
3. Fix in-scope gaps and rerun affected checks. If an acceptance criterion
   cannot be met within scope, use the existing human gate.

## Recording the decision

Any fork you resolved at **rung 3** goes in the commit message under a
`--- decision ---` trailer, after the bullets (commit format: writing-standard.md
§ 1), so the orchestrator and downstream reviewers can audit it. Rungs 1 and 2
need no trailer — the AC or the precedent is the record.

```
🐛 [fix] orders: use the idempotency key from the request header

- reuse the client's Idempotency-Key instead of minting one
- duplicate POST returns the first order (orders.test.ts:41)
Closes #123

--- decision ---
question: reuse the request header key, or mint a server-side key per order?
chose: request header — the client already retries with a stable key
rung: 3 (blast radius — no schema change, revertable in one commit)
```

## Hard human gates

The ladder resolves gray decisions. It is not a licence to guess at decisions
that were never the worker's to make. Print `HUMAN GATE TRIPPED: <reason>`,
label the issue `human-gated`, leave the worktree intact, and exit non-zero when:

- The fix would require a production deploy or a destructive DB change.
- The change touches auth, secrets, permissions, or moves data across a trust
  boundary — and the issue body does not explicitly authorise it.
- The issue itself is unclear about what "fixed" means.
- The fix is correct but would break a public contract or a downstream consumer.
- The acceptance check finds a gap you cannot close within the issue's scope.
- You need the Owner to clarify intent — the ticket
  needed a human before the loop started.

Halts here cost less than a regression in production. When the work so far is
salvageable but the gate blocks completion, prefer `WIP-PARTIAL` over a halt —
see `worker-preamble.md` §6.
