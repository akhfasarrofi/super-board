# Ticket closeout

Read the active lane config once the Reviewer has passed the current head. A
JSON boolean `human_approves_merge: true` selects **Full-stop handoff** below.
For false or absent, follow [Merge protocol](run.md#merge-protocol-reviewer-only--added-2026-08-06-issue-9).
Run **Retro** on the confirmed merge before the normal Done transition.
Do not run full-stop for the merge path, including policy-based human gates.

## Full-stop handoff

1. Resolve `full-stop`, `babysit-pr`, `file-pr` and `leaving-pr-comments`
   with the lane's skills readiness command using `--require` for each. Load the
   resolved skill files. The rules here adapt them to the board. If the PR or
   config declares a human-only migration or other pre-merge step, route it
   through step 4 before marking the PR ready. Use the
   configured repo and base, the existing issue branch and PR, the board's
   writing standard and owned PR blocks. Builder usually opened a draft. Mark
   that PR ready with `gh pr ready` after review passes. If there is no PR,
   confirm the branch has no open PR, then use file-pr to file a ready one.
2. Before changing the PR, read the live PR including `id`, `headRefOid`,
   `baseRefName`, `state`, `autoMergeRequest { enabledAt }` and
   `mergeQueueEntry { id }` via the guarded GitHub reader (`--kind object`
   with `gh api graphql`). Confirm the repo, open state, configured base and
   exact reviewed head. If auto-merge is enabled, call
   `disablePullRequestAutoMerge(input:{pullRequestId:$id})` with the PR node
   ID. Re-read the queue entry, then call `dequeuePullRequest(input:{id:$id})`
   if still queued, using the PR node ID. These are the only merge-related
   mutations in this path. Apply the board quota check before each write.
   Never merge, queue a merge, enable auto-merge, or run the CI-budget bypass.
3. Use the babysit-pr watcher for the pinned head. The watcher owns reads
   for rulesets, checks and review during this step. Run it directly. It
   treats GitHub plan restrictions on branch protection as unavailable
   protection and still checks live PR status and reported CI. Run from the project root
   using the resolved skill directory, with the configured repo explicitly:
   ```sh
   python3 <babysit-pr-dir>/scripts/pr-wait <PR> --repo <owner/repo> --board-head <reviewed-SHA> --board-base <base>
   ```
   Exit 0 proves readiness on that head. A repository can have no CI or review
   bots. Wait for required checks and gating review bots. Without configured
   required checks, ordinary CI checks still gate. Advisory checks do not
   hold readiness when they explain an `UNSTABLE` state. The
   watcher also checks the base, draft/WIP, changes requested, review threads,
   queue and auto-merge, and returns after 15 minutes if readiness remains
   unconfirmed. An exit of 6 invalidates the review. Use the normal fresh-review
   path. For a stale base or actionable code/test failure, use the normal rebase
   or bounce protocol. Re-review every pushed head and re-run the watcher.
4. If full-stop or one of its helpers needs to ask for a decision, do not use a
   question tool. Route it through the board [Block template](block-template.md)
   on the issue and PR, with evidence, an actionable next step, and
   `blocked-by: -`. Watcher exit 1 or 2 without an automated recovery uses the
   same path. Exit 79 uses the normal required-evidence halt path. Record the halt with the
   guarded reader before returning. A transition
   to Blocked ends the lane. After fixing a blocker, the owner can return the
   card to Review for fresh verification.
5. Once ready, check for human requests posted since the Reviewer pass and
   route any unresolved request through step 4. Write the normal Reviewer report as `merge-ready` with the
   PR link, full head SHA, proof, review outcome and risks. Run **Retro** in auto
   mode. Move the card to Blocked and return `human-gate`. Use the Block
   template with the human review reason and one next step, review and merge
   the linked PR. Keep the issue open. Use `blocked-by: -` and omit the pinned
   approval request and any instruction to comment `done` to authorize bot
   merge. Normal closed-issue reconciliation moves the card to Done after
   human merge and issue closure. When the configured base does not support
   automatic issue closure, ask the owner to close the issue after merging.

## Retro

- **Automatic:** `retro` defaults to `"auto"` when absent. The Reviewer runs it
  once per completed head at full-stop readiness or confirmed merge. A bounce,
  failed watch, or ordinary blocker does not trigger it. With `retro: "manual"`,
  skip this step in the lane.
- **Manual:** `/super-board retro <issue>` in Claude,
  `$super-board retro <issue>` in Codex. Resolve the active board config and
  find the linked PR in its repo. Require a merge-ready Reviewer report on the
  current head or a confirmed merge. If the ticket is ambiguous or the evidence
  is missing, report that and exit without posting.
- Resolve and load the installed `retro` skill. In a lane, check it with
  `--require retro` before activation. Use the issue AC and lane reports,
  Reviewer evidence, CI outcomes, and available logs for this ticket only.
  Redact private data and secrets before posting.
- Write only suggestions and evidence to a temporary file. Leave the comment
  marker and header to the helper. If there are no supported suggestions, say
  so. Use the standard quota check before invoking:
  ```sh
  python3 .claude/bin/super-board-retro.py --config <config> --pr <PR-number> \
    --expect-head <full-reviewed-SHA> --body-file <suggestions.md>
  ```
  Use the PR number from the verified PR, even when it differs from the issue
  number. Pass `--manual` only for an explicit manual command. The helper owns
  the PR comment lookup, deduplication by authenticated GitHub account ID,
  marker, and write. Do not post or
  refresh the report using any other command. A retry on the same head returns
  `unchanged`; an explicit manual run can refresh the owned report in place.
  Handle exit 6 as stale review evidence and 79 as a required-evidence halt.
  For other failures, report the reason in the lane result. The report is
  the only output. Do not apply suggestions, open tickets, or change approval,
  PR readiness or card state as part of retro.
