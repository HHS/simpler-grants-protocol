"""
Sync Co-planning data between GitHub and a feature voting platform like Fider.

Usage: From the root of the coplanning/ directory:
  python run.py \
    --org HHS \
    --repo simpler-grants-gov \
    --label "Coplanning Proposal" \
    --issue-section "Summary" \
    --platform fider \
    --sync-direction github-to-platform \
    --dry-run
"""

import argparse
import sys
from dataclasses import dataclass

import fider
import github
from utils import log

# #######################################################
# CLI Argument Parsing
# #######################################################


@dataclass
class CliArgs:
    """Command line arguments for the application."""

    org: str
    repo: str
    label: str
    issue_section: str
    platform: str
    sync_direction: str = "github-to-platform"
    state: str = "open"
    batch: int = 100
    project: int | None = None
    update_existing: bool = False
    dry_run: bool = False


def parse_args(argv: list[str] | None = None) -> CliArgs:
    """Parse command line arguments and return a CliArgs dataclass."""
    parser = argparse.ArgumentParser(
        description="Load GitHub issues into Fider or FeatureBase board"
    )
    parser.add_argument("--org", required=True, help="GitHub organization")
    parser.add_argument("--repo", required=True, help="GitHub repository")
    parser.add_argument("--label", required=True, help="GitHub issue label")
    parser.add_argument(
        "--issue-section",
        required=True,
        help="GitHub issue section to use for post description",
    )
    parser.add_argument(
        "--sync-direction",
        required=True,
        choices=["github-to-platform", "platform-to-github"],
        help="Sync direction (github-to-platform or platform-to-github)",
    )
    parser.add_argument(
        "--platform",
        required=True,
        choices=["fider", "featurebase"],
        help="Platform to use (fider or featurebase)",
    )
    parser.add_argument(
        "--state",
        default="open",
        choices=["open", "closed", "all"],
        help="GitHub issue state",
    )
    parser.add_argument("--batch", type=int, default=100, help="Batch size")
    parser.add_argument(
        "--project",
        type=int,
        default=None,
        help="GitHub project number to read Status from (e.g. 17)",
    )
    parser.add_argument(
        "--update-existing",
        action="store_true",
        help="Update the description and title of existing posts on the platform",
    )
    parser.add_argument("--dry-run", action="store_true", help="Dry run mode")

    args = parser.parse_args(argv)
    return CliArgs(
        org=args.org,
        repo=args.repo,
        label=args.label,
        issue_section=args.issue_section,
        platform=args.platform,
        sync_direction=args.sync_direction,
        state=args.state,
        batch=args.batch,
        project=args.project,
        update_existing=args.update_existing,
        dry_run=args.dry_run,
    )


# #######################################################
# Fider Operations
# #######################################################


def sync_github_to_fider(args: CliArgs) -> list[str]:
    """Fetch GitHub issues and use them to populate a Fider board."""
    # Fetch GitHub issues (including Project Status when --project is provided)
    github_issues = github.fetch_github_issues(
        org=args.org,
        repo=args.repo,
        label=args.label,
        state=args.state,
        batch=args.batch,
        project=args.project,
    )

    # Fetch Fider posts
    fider_posts = fider.fetch_posts()

    # Check which GitHub issues need to be added
    log("Checking which GitHub issues need to be added or updated in Fider")
    log(f"Update existing: {args.update_existing}")
    return fider.upsert_posts(
        github_issues=github_issues,
        fider_posts=fider_posts,
        issue_section=args.issue_section,
        update_existing=args.update_existing,
        dry_run=args.dry_run,
    )


def sync_fider_to_github(args: CliArgs) -> list[str]:
    """Fetch posts from Fider and use them to update issues in GitHub."""
    # Fetch Fider posts
    fider_posts = fider.fetch_posts()

    # Extract GitHub issues
    github_issues = github.fetch_github_issues(
        org=args.org,
        repo=args.repo,
        label=args.label,
        state=args.state,
        batch=args.batch,
    )

    # Update GitHub issues based on Fider posts
    log("Updating GitHub issues based on Fider posts")
    return github.update_github_issues(
        issues=github_issues,
        posts=fider_posts,
        dry_run=args.dry_run,
    )


# #######################################################
# Main
# #######################################################


def main() -> int:
    args = parse_args()

    if args.dry_run:
        log("Running in dry run mode")

    failed: list[str] = []
    if args.sync_direction == "github-to-platform":
        failed = sync_github_to_fider(args)
    elif args.sync_direction == "platform-to-github":
        failed = sync_fider_to_github(args)

    # Every issue has been tried; fail the run so the workflow shows the errors.
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
