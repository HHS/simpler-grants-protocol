"""
Fider API client.
"""

import json
import re

from github import GithubIssueData, PostData
from utils import (
    RequestError,
    err,
    err_and_exit,
    format_post_description,
    format_title,
    get_env,
    log,
    make_request,
)

ALL_FIDER_STATUSES = ("open", "started", "planned", "completed", "declined", "duplicate")
ALLOWED_AUTHOR_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
STAFF_FIDER_ROLES = frozenset({"administrator", "collaborator"})
IN_PROGRESS_PROJECT_STATUSES = frozenset({"In Progress", "In Review"})
STARTED_ELIGIBLE_FIDER_STATUSES = frozenset({"open", "planned"})
TERMINAL_FIDER_STATUSES = frozenset({"completed", "declined", "duplicate"})
CLOSED_REASON_TO_FIDER_STATUS = {
    "COMPLETED": "completed",
    "NOT_PLANNED": "declined",
}


def get_fider_url(board: str | None = None) -> str:
    """Return the base URL for the configured Fider board."""
    resolved_board = board or get_env("FIDER_BOARD")
    return f"https://{resolved_board}.fider.io"


def _get_fider_headers(*, include_content_type: bool = False) -> dict[str, str]:
    """Build standard Fider API headers from the configured token."""
    headers = {"Authorization": f"Bearer {get_env('FIDER_API_TOKEN')}"}
    if include_content_type:
        headers["Content-Type"] = "application/json"
    return headers


# #######################################################
# Fider - fetch and parse posts
# #######################################################


def fetch_posts() -> dict[str, PostData]:
    """Fetch all Fider posts and return PostData keyed by GitHub issue URLs."""
    board = get_env("FIDER_BOARD")
    fider_url = get_fider_url(board)
    log(f"Fetching current Fider posts from {board}.fider.io")

    # Use view=recent with an explicit statuses list instead of view=all: Fider's
    # view=all hardcodes {open, started, planned, completed, declined}, excluding
    # duplicate posts and discarding statuses=. view=recent preserves the same
    # newest-first (id DESC) ordering while honoring statuses=.
    statuses_param = ",".join(ALL_FIDER_STATUSES)
    url = f"{fider_url}/api/v1/posts?view=recent&limit=all&statuses={statuses_param}"
    try:
        posts = make_request(url, _get_fider_headers())
    except RequestError as e:
        err_and_exit(f"Failed to fetch Fider posts: {e}")
    if not isinstance(posts, list):
        err_and_exit(f"Unexpected response format from Fider API: {type(posts)}")

    if not posts:
        log("No posts returned from Fider API")
        return {}

    return parse_posts(posts, fider_url)


def _post_preference(post: PostData) -> int:
    """Rank posts linking the same issue: active, then terminal, then duplicate."""
    if post.status == "duplicate":
        return 0
    if post.status in TERMINAL_FIDER_STATUSES:
        return 1
    return 2


def parse_posts(posts: list[dict], fider_url: str) -> dict[str, PostData]:
    """Parse staff-authored Fider posts and return PostData keyed by GitHub issue URLs."""
    posts_dict: dict[str, PostData] = {}
    base_url = fider_url.rstrip("/")
    pattern = re.compile(r"\[GitHub issue\]\((https://github\.com/[^/]+/[^/]+/issues/[0-9]+)\)")

    for post in posts:
        description = post.get("description") or ""
        if not description:
            continue
        matches = pattern.findall(description)
        if not matches:
            continue
        post_number = post.get("number")
        if post_number is None:
            continue
        # Take the last match if there are multiple GitHub issue URLs in the post.
        # The source GitHub issue URL is always inserted at the end by
        # utils.format_post_description().
        github_url = matches[-1]
        author_role = ((post.get("user") or {}).get("role") or "").strip().lower()
        if author_role not in STAFF_FIDER_ROLES:
            log(
                f"Ignoring Fider post #{post_number} for {github_url} - "
                f"author role '{author_role or 'unknown'}' is not a Fider administrator or collaborator"
            )
            continue

        post_url = f"{base_url}/posts/{post_number}"
        status = (post.get("status") or "open").strip().lower()
        candidate = PostData(
            url=post_url,
            number=post_number,
            vote_count=post.get("votesCount", 0),
            github_url=github_url,
            status=status,
        )

        existing = posts_dict.get(github_url)
        if existing is not None:
            # Fider returns newest posts first: keep existing unless the candidate
            # ranks higher (active over terminal, and any other status over a post
            # merged as duplicate, whose votes have moved to its original).
            if _post_preference(candidate) > _post_preference(existing):
                log(
                    f"Multiple Fider posts reference {github_url}; preferring "
                    f"post #{candidate.number} ('{candidate.status}') over "
                    f"post #{existing.number} ('{existing.status}')"
                )
                posts_dict[github_url] = candidate
            else:
                log(
                    f"Multiple Fider posts reference {github_url}; keeping "
                    f"post #{existing.number} ('{existing.status}') over "
                    f"post #{candidate.number} ('{candidate.status}')"
                )
            continue

        posts_dict[github_url] = candidate

    log(f"Loaded {len(posts_dict)} Fider posts with GitHub URLs")
    return posts_dict


# #######################################################
# Fider - collaborator gate & status mapping
# #######################################################


def is_allowed_collaborator(issue_data: GithubIssueData) -> bool:
    """Return True when the issue author is a repository owner, member, or collaborator."""
    return issue_data.author_association.upper() in ALLOWED_AUTHOR_ASSOCIATIONS


def format_status_response_text(target_status: str, issue_url: str) -> str:
    """Format a concise public-facing Fider status response linking to the GitHub issue."""
    if target_status == "started":
        return (
            "Work on this feature is now in progress. "
            f"Follow progress on the [GitHub issue]({issue_url})."
        )
    if target_status == "completed":
        return f"This feature has been completed. See the [GitHub issue]({issue_url}) for details."
    if target_status == "declined":
        return (
            "This proposal is not currently planned. "
            f"See the [GitHub issue]({issue_url}) for details."
        )
    return f"Status updated from the [GitHub issue]({issue_url})."


def resolve_target_status(
    issue_data: GithubIssueData,
    current_status: str,
    issue_url: str,
) -> str | None:
    """Determine the forward-only target Fider status, or None if no update should occur."""
    normalized_current = current_status.strip().lower()
    issue_state = issue_data.state.upper()

    if issue_state == "CLOSED":
        if normalized_current in TERMINAL_FIDER_STATUSES:
            log(
                f"Skipping status update for {issue_url} - "
                f"Fider post is already in terminal status '{normalized_current}'"
            )
            return None

        reason = issue_data.state_reason.upper() if issue_data.state_reason else None
        if reason == "DUPLICATE":
            log(
                f"Skipping status update for {issue_url} - "
                f"closed as DUPLICATE (merge manually in Fider with originalNumber)"
            )
            return None

        target = CLOSED_REASON_TO_FIDER_STATUS.get(reason or "")
        if not target:
            log(
                f"Skipping status update for {issue_url} - "
                f"closed with unmapped state_reason '{reason}'"
            )
            return None

        return target

    if issue_state == "OPEN":
        if issue_data.project_status in IN_PROGRESS_PROJECT_STATUSES:
            if normalized_current in STARTED_ELIGIBLE_FIDER_STATUSES:
                return "started"
            log(
                f"Skipping status update for {issue_url} - "
                f"Fider post is already '{normalized_current}' "
                f"(Project status '{issue_data.project_status}')"
            )
        return None

    return None


# #######################################################
# Fider - create & update posts
# #######################################################


def create_post(
    title: str,
    description: str,
    *,
    dry_run: bool = False,
) -> int | None:
    """Create a new Fider post and return its post number (or None in dry-run)."""
    if dry_run:
        log(f"DRY RUN: Would create post with title: {title}")
        log(f"DRY RUN: Formatted description: {description}")
        return None

    url = f"{get_fider_url()}/api/v1/posts"
    headers = _get_fider_headers(include_content_type=True)
    data = {"title": title, "description": description}

    response = make_request(url, headers, method="POST", data=json.dumps(data))
    log("Created Fider post successfully")
    if isinstance(response, dict):
        number = response.get("number")
        return number if isinstance(number, int) and not isinstance(number, bool) else None
    return None


def update_post(
    post_number: int,
    title: str,
    description: str,
    *,
    dry_run: bool = False,
) -> None:
    """Update an existing Fider post title and description."""
    if dry_run:
        log(f"DRY RUN: Would update post #{post_number} with title: {title}")
        log(f"DRY RUN: Formatted description: {description}")
        return

    url = f"{get_fider_url()}/api/v1/posts/{post_number}"
    headers = _get_fider_headers(include_content_type=True)
    data = {"title": title, "description": description}

    make_request(url, headers, method="PUT", data=json.dumps(data))
    log("Updated Fider post successfully")


def update_post_status(
    post_number: int,
    status: str,
    text: str,
    *,
    dry_run: bool = False,
) -> None:
    """Update the status of an existing Fider post."""
    if dry_run:
        log(f"DRY RUN: Would update Fider post #{post_number} status to '{status}'")
        log(f"DRY RUN: Status response text: {text}")
        return

    url = f"{get_fider_url()}/api/v1/posts/{post_number}/status"
    headers = _get_fider_headers(include_content_type=True)
    data = {"status": status, "text": text}

    make_request(url, headers, method="PUT", data=json.dumps(data))
    log(f"Updated Fider post #{post_number} status to '{status}' successfully")


def _sync_post_status(
    post: PostData,
    issue_data: GithubIssueData,
    issue_url: str,
    *,
    dry_run: bool = False,
) -> None:
    """Apply a forward-only Fider status transition when warranted."""
    target_status = resolve_target_status(
        issue_data,
        current_status=post.status,
        issue_url=issue_url,
    )
    if not target_status:
        return

    response_text = format_status_response_text(target_status, issue_url)
    log(
        f"Updating status of Fider post {post.url} for {issue_url} "
        f"from '{post.status}' to '{target_status}'"
    )
    update_post_status(
        post_number=post.number,
        status=target_status,
        text=response_text,
        dry_run=dry_run,
    )


# #######################################################
# Fider - upsert posts
# #######################################################


def upsert_posts(
    github_issues: dict[str, GithubIssueData],
    fider_posts: dict[str, PostData],
    issue_section: str = "Summary",
    *,
    update_existing: bool = False,
    dry_run: bool = False,
) -> list[str]:
    """Insert new Fider posts, update existing ones, and sync statuses.

    A failed Fider write for one issue is logged and the run moves on to the next
    issue. Returns the URLs of issues whose writes failed, so the caller can exit
    non-zero after every issue has been tried.
    """
    failed: list[str] = []
    for issue_url, issue_data in github_issues.items():
        try:
            _upsert_post(
                issue_url,
                issue_data,
                fider_posts.get(issue_url),
                issue_section,
                update_existing=update_existing,
                dry_run=dry_run,
            )
        except RequestError as e:
            err(f"Failed to sync {issue_url} to Fider: {e}")
            failed.append(issue_url)

    if failed:
        err(f"{len(failed)} issue(s) failed to sync to Fider: {', '.join(failed)}")
    return failed


def _upsert_post(
    issue_url: str,
    issue_data: GithubIssueData,
    existing_post: PostData | None,
    issue_section: str,
    *,
    update_existing: bool,
    dry_run: bool,
) -> None:
    """Create, update, and status-sync the Fider post for one GitHub issue."""
    issue_state = issue_data.state.upper()

    # Closed issues never create new posts or overwrite titles/descriptions
    if issue_state == "CLOSED":
        if not existing_post:
            log(f"Skipping {issue_url} - issue is closed and has no linked Fider post")
            return
        _sync_post_status(existing_post, issue_data, issue_url, dry_run=dry_run)
        return

    if issue_state != "OPEN":
        log(f"Skipping {issue_url} - unexpected issue state '{issue_state}'")
        return

    # Gate post creation and title/description sync on collaborator authorship
    if not is_allowed_collaborator(issue_data):
        log(
            f"Skipping content sync for {issue_url} - "
            f"author association '{issue_data.author_association}' "
            f"is not an allowed collaborator"
        )
        if existing_post:
            _sync_post_status(existing_post, issue_data, issue_url, dry_run=dry_run)
        return

    if existing_post:
        if existing_post.status in TERMINAL_FIDER_STATUSES:
            log(
                f"Skipping content update for {issue_url} - "
                f"Fider post #{existing_post.number} is in terminal status "
                f"'{existing_post.status}'"
            )
        elif update_existing:
            formatted_title = format_title(issue_data.title)
            formatted_description = format_post_description(
                issue_url,
                issue_data.body,
                issue_section,
            )
            log(f"Updating existing Fider post {existing_post.url} for {issue_url}")
            update_post(
                post_number=existing_post.number,
                title=formatted_title,
                description=formatted_description,
                dry_run=dry_run,
            )
        else:
            log(
                f"Skipping content update for {issue_url} - "
                f"already exists in Fider and update_existing is disabled"
            )
        _sync_post_status(existing_post, issue_data, issue_url, dry_run=dry_run)
        return

    # Open collaborator issue with no existing Fider post: create it
    formatted_title = format_title(issue_data.title)
    formatted_description = format_post_description(
        issue_url,
        issue_data.body,
        issue_section,
    )
    log(f"Creating new Fider post for {issue_url}")
    created_number = create_post(
        title=formatted_title,
        description=formatted_description,
        dry_run=dry_run,
    )
    if created_number is not None:
        new_post = PostData(
            url=f"{get_fider_url()}/posts/{created_number}",
            number=created_number,
            vote_count=0,
            github_url=issue_url,
            status="open",
        )
        _sync_post_status(new_post, issue_data, issue_url, dry_run=dry_run)
    elif dry_run:
        target_status = resolve_target_status(
            issue_data,
            current_status="open",
            issue_url=issue_url,
        )
        if target_status:
            log(
                f"DRY RUN: Would also update newly created Fider post for "
                f"{issue_url} to status '{target_status}'"
            )
