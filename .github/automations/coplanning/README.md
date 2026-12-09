# Syncing Co-planning data between GitHub and Fider

This script syncs data between GitHub and Fider for the Co-planning project.

## Usage

This CLI script supports two syncing workflows:

- **GitHub to Fider:** Populate the Fider board from collaborator-authored GitHub issues and sync in-progress and closed statuses from GitHub and Project 17 (`Simpler Grants Product & Delivery`).
- **Fider to GitHub:** Update open GitHub issue descriptions with a link to the Fider post and its vote count.

### Syncing GitHub to Fider

The **Co-planning: Sync GitHub to Fider** workflow (`.github/workflows/coplanning-sync-gh-to-fider.yml`) runs:

- **Daily on a schedule** at 11:00 PM UTC (`0 23 * * *`), one hour before the Fider-to-GitHub workflow (`0 0 * * *`) so newly created Fider posts are linked back to GitHub issues in the same nightly cycle.
- **Manually** via `workflow_dispatch`.
- **On pull requests** touching `.github/automations/coplanning/**` or the workflow file: a secretless unit test job always runs first, and the live `--dry-run` `sync` job runs only after `test` passes and whenever both `FIDER_TOKEN` and `GH_PROJECT_ACCESS_TOKEN` secrets are available (skipping cleanly on fork and Dependabot PRs).

Behind the scenes, this workflow runs:

```bash
python run.py \
    --org "HHS" \
    --repo "simpler-grants-protocol" \
    --label "co-planning" \
    --issue-section "Summary" \
    --platform "fider" \
    --sync-direction "github-to-platform" \
    --project 17 \
    --state "all" \
    --update-existing
```

#### Collaborator gate

To prevent external contributors from auto-creating Fider posts through the `co-planning` issue template, new Fider posts and title/description updates are only synced for **open** `co-planning` issues whose `author_association` is `OWNER`, `MEMBER`, or `COLLABORATOR`. Issues authored by `CONTRIBUTOR`, `NONE`, or other non-collaborator associations are logged and skipped for post creation and content updates.

This also covers issues opened by someone outside the org that a maintainer later labels `co-planning`: the sync never creates their Fider post. To put one of these issues on the board, a Fider administrator or collaborator creates the post by hand on `commongrants.fider.io` and ends its description with the same link the sync writes:

```markdown
**Technical details**
For more information, see the [GitHub issue](https://github.com/HHS/simpler-grants-protocol/issues/<number>)
```

From then on the sync treats it like any other linked post: it moves the post's status forward from Project 17 and the issue's close reason, and the Fider-to-GitHub sync adds the post link and vote count to the issue. It still never overwrites that post's title or description.

Closed `co-planning` issues never create new Fider posts or overwrite existing titles and descriptions. Fider post matching also considers only staff-authored posts (`administrator` or `collaborator` roles) so public visitor posts cannot claim an issue link or trigger automated admin updates, and posts already in a terminal status (`completed`, `declined`, or `duplicate`) never have their title or description overwritten.

#### Project 17 and closed status mapping

When `--project 17` is supplied, the GitHub-to-Fider sync fetches both open and closed `co-planning` issues via paginated GitHub GraphQL (including their Project 17 `Status` field) and fetches all Fider posts (including `duplicate` posts) via `GET /api/v1/posts?view=recent&limit=all&statuses=open,started,planned,completed,declined,duplicate`.

Status transitions are **forward-only** (existing Fider statuses are never downgraded, and posts already at the target or a terminal status are not re-updated):

| GitHub state / signal | Current Fider status | Target Fider status | Notes |
| --- | --- | --- | --- |
| Open + Project 17 Status `In Progress` or `In Review` | `open`, `planned` | `started` | Never downgrades `started` or terminal posts; `Todo` / `Blocked` / unset status leaves Fider unchanged |
| Closed + `state_reason: COMPLETED` | `open`, `planned`, `started` | `completed` | Skipped if Fider is already `completed`, `declined`, or `duplicate` |
| Closed + `state_reason: NOT_PLANNED` | `open`, `planned`, `started` | `declined` | Skipped if Fider is already `completed`, `declined`, or `duplicate` |
| Closed + `state_reason: DUPLICATE` | Any | *(skipped)* | Logged and skipped; Fider `duplicate` requires `originalNumber` to merge votes manually |

Each automated status transition includes a short public-facing response linking back to the GitHub issue via `PUT /api/v1/posts/{number}/status`.

#### Failed writes

If a Fider write (create, update, or status change) fails for one issue, the sync logs the error and moves on to the next issue. Once every issue has been tried, the run exits non-zero and lists the issues that failed, so the scheduled workflow shows as failed without one bad post blocking every issue after it. A failed fetch (of GitHub issues or of Fider posts) still stops the run straight away, since nothing can be synced without it.

### Syncing Fider to GitHub

The **Co-planning: Sync Fider to GitHub** workflow (`.github/workflows/coplanning-sync-fider-to-gh.yml`) runs daily at 12:00 AM UTC (`0 0 * * *`), on manual `workflow_dispatch`, and as a `--dry-run` on pull requests (when `FIDER_TOKEN` is available). It does not query Project 17 and only needs the default `GITHUB_TOKEN`.

Fider posts merged as `duplicate` are skipped: their votes have moved to the original post, so the issue's `### Fider` section is not pointed at them. Failed issue updates follow the same rule as above: each is logged, the remaining issues are still updated, and the run exits non-zero at the end.

Behind the scenes, this workflow runs:

```bash
python run.py \
    --org "HHS" \
    --repo "simpler-grants-protocol" \
    --label "co-planning" \
    --issue-section "Summary" \
    --platform "fider" \
    --sync-direction "platform-to-github"
```

## Required tokens and secrets

### GitHub Actions workflow secrets

| Secret | Mapped env var | Used by | Purpose |
| --- | --- | --- | --- |
| `GH_PROJECT_ACCESS_TOKEN` | `GITHUB_API_TOKEN` | `coplanning-sync-gh-to-fider.yml` | Read repository issues and HHS Project 17 Status via GitHub GraphQL |
| `FIDER_TOKEN` | `FIDER_API_TOKEN` | Both co-planning workflows | Read Fider posts and create/update posts and statuses on `commongrants.fider.io` |
| `GITHUB_TOKEN` (automatic) | `GITHUB_API_TOKEN` | `coplanning-sync-fider-to-gh.yml` | Read open repository issues and update their `### Fider` section (`issues: write`) |

### Local environment variables

- `GITHUB_API_TOKEN`: GitHub token (requires Project read access when `--project` is specified)
- `FIDER_API_TOKEN`: Fider API token for `commongrants.fider.io`
- `FIDER_BOARD`: Fider board subdomain (e.g. `commongrants` for `commongrants.fider.io`)

## Configuring the sync behavior

The CLI supports the following options:

- `--org`: The GitHub organization that owns the repository
- `--repo`: The GitHub repository to sync data from
- `--label`: The GitHub issue label to sync data from
- `--state`: The GitHub issue state to sync (`open`, `closed`, or `all`), defaults to `open`
- `--batch`: The number of issues to fetch per page, defaults to `100` (capped at GitHub's max of `100`)
- `--project`: Optional GitHub Project number (e.g. `17`) to read `Status` from via GraphQL
- `--issue-section`: The section of the GitHub issue body to use for the Fider post description
- `--platform`: The platform to sync to (currently only `fider` is implemented; `featurebase` is accepted by the CLI parser as a placeholder)
- `--sync-direction`: The direction of the sync (`github-to-platform` or `platform-to-github`)
- `--update-existing`: Whether to update the title and description of existing posts for open collaborator issues
- `--dry-run`: Log planned creates, updates, skips, and status transitions without writing to Fider or GitHub

## Local development and testing

This automation uses only the Python standard library (no third-party dependencies to install).

Run the unit tests locally (no tokens required):

```bash
python -m unittest discover -s tests -v
```

To run the script locally with a `.env` file, load the variables with `load_env.sh` and use `--dry-run` before running against a live board:

```bash
source load_env.sh
python run.py \
    --org "HHS" \
    --repo "simpler-grants-protocol" \
    --label "co-planning" \
    --issue-section "Summary" \
    --platform "fider" \
    --sync-direction "github-to-platform" \
    --project 17 \
    --state "all" \
    --update-existing \
    --dry-run
```
