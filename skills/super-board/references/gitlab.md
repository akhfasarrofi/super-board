# GitLab project issue boards

## Onboard

Install the pack with `bash /path/to/super-board/install.sh --no-hooks .` from
the GitLab project checkout. Install Bash, Python 3.9+, jq, Git, and a current
`glab`. Authenticate with API scope for the project host.

```sh
glab auth login --hostname gitlab.example.com
glab auth status --hostname gitlab.example.com
```

Create an unfiltered **project** issue board in GitLab. Add lists for
`sb::Backlog`, `sb::Ready`, `sb::Building`, `sb::QA`, `sb::Review`, and
`sb::Blocked`. Keep GitLab's built-in Closed list for Done. Give each board
issue one column label. Use `super-board-card.sh move` to repair duplicate
column labels. Keep type labels such as `feature`, `bug`, and `qa` on the issue.

Save `.claude/super-board/configs/gitlab.json` and replace the example values.
When creating the config for the user, copy the clone URL and branch from
`origin` and ask for the board ID and the project's real verification commands
if they are unavailable.

```json
{
  "forge": "gitlab",
  "forge_host": "gitlab.example.com",
  "project": {"owner": "group/subgroup", "number": 12, "title": "Team board"},
  "repo": {"path": ".", "remote": "https://gitlab.example.com/group/subgroup/project.git"},
  "base_branch": "main",
  "verify_commands": ["make test"],
  "human_approves_merge": true
}
```

The example uses a minimal config. Generic setup can fill shared defaults such
as columns, timezone, migrations, and worker host. Use `verify-board` below
to check GitLab connectivity and board lists.

Use the project's HTTPS or SSH clone URL. `forge_host` defaults to the host in
that URL. Git must also be able to fetch and push to `origin`. The board ID is
in the GitLab board URL. Use the same checkout to run these commands.

```sh
BIN=.claude/bin
CFG=.claude/super-board/configs/gitlab.json
python3 "$BIN/super-board-gitlab.py" --config "$CFG" verify-board
python3 "$BIN/super-board-status.py" gitlab
bash "$BIN/super-board-wave-plan.sh" --config "$CFG"
```

## Run an issue

Use one supervising session per GitLab project. The skill's GitLab run uses the
planner and card commands below. Use the lane instructions for implementation,
test, and review criteria. Use the GitLab commands here for remote operations.
The headless dispatcher and dynamic GitHub wave workflow require GitHub.

1. List the planned cards. Select an eligible card from the requested scope.
   Read the issue with `issue-view <iid>`. The planner honors the
   `## Blocked by` section and later `blocked-by:` notes. For a new issue,
   write its scope, acceptance criteria, and dependencies, then run
   `issue-create --title <title> --body-file <file>`.
2. Move a Ready card to Building before starting work. Create a branch from the
   configured base, implement the issue, run verification, and push the branch.
3. Open or reuse its draft MR. The adapter adds `Closes #<iid>`. Move the
   card to QA only after GitLab returns the open MR.
4. Run QA and record evidence on the MR. Move to Review after it passes.
   Review the current MR head and record its full SHA. Mark the MR ready
   after a clean review. On failure, keep the draft or return the card to
   Building with actionable evidence.
5. Follow the configured approval policy. For a merge-gate hold on human
   steps, put the card in Blocked and add the `needs-you` label. Post an issue
   note with `Reason tag: 🙋`, `blocked-by: -`, and the same exact
   `approval-request:` line posted on the MR. The accepted reply goes on the
   MR. Run the planner again. A card in `resume` goes to Review and the
   Reviewer reruns the gate for the reviewed head. A card in
   `refreshApproval` needs review of the new head and a fresh request.
6. After confirming the linked MR merged into the configured base, move
   the issue to Done with `super-board-card.sh move <iid> Done`. GitLab can
   leave the issue open when the MR targets a non-default branch. The move
   closes an open issue and lets the planner release dependent cards.

```sh
# Example GitLab issue IID 42. Replace branch, title, body file, and MR IID.
bash "$BIN/super-board-card.sh" --config "$CFG" move 42 Building
git push -u origin HEAD
python3 "$BIN/super-board-gitlab.py" --config "$CFG" pr-create 42 \
  --source "$(git branch --show-current)" --title "Issue 42" --body-file mr.md
bash "$BIN/super-board-card.sh" --config "$CFG" move 42 QA
python3 "$BIN/super-board-gitlab.py" --config "$CFG" pr-view 7
python3 "$BIN/super-board-gitlab.py" --config "$CFG" pr-ready 7
bash "$BIN/super-board-merge-gate.sh" --config "$CFG" --pr 7 --expect-head <reviewed-sha> --dry-run
```

The merge gate holds a draft, a stale or unsuccessful head pipeline, a target
branch mismatch, and any server-side unmergeable state. The gate requires a
successful pipeline whose SHA equals the MR source SHA. Use source-head
pipelines for this flow. It also checks the merge policy and tests the reviewed
head against the current base under the merge lock. A real merge sends the
verified SHA as a precondition. The dry run verifies and prints the decision
without running migrations or merging.

With `human_approves_merge: true`, hand the MR to the human for merge. With
automatic merge enabled, the merge gate still requires a trusted human on
policy-gated changes and human migration steps. Post the gate's exact
`approval-request:` line in a new MR note from a project collaborator with
Developer access or higher. A human with current Developer access or higher
must post a fresh `done` reply as another MR note. Then rerun the gate. Edited
requests and replies, bot replies, changed heads, and changed policy scope hold
the gate. Notes from non-members carry no authority. A lookup failure
other than a confirmed membership 404 holds approval. GitLab's own
approval rules must also pass.

Use `status` for the board snapshot. Use `lint` to inspect flags in the wave
plan and read the flagged issue. GitLab runs have no background worker to
stop. Keep review and testing evidence in GitLab.
