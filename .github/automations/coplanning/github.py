"""
GitHub API client.
"""

import json
import re
import urllib.parse
from dataclasses import dataclass, field

from utils import (
    RequestError,
    err,
    err_and_exit,
    format_issue_body,
    get_env,
    get_query_from_file,
    log,
    make_request,
)

GRAPHQL_STATES = {
    "open": ["OPEN"],
    "closed": ["CLOSED"],
    "all": ["OPEN", "CLOSED"],
}


@dataclass
class GithubIssueData:
    """Data class for GitHub issue data."""

    org: str
    repo: str
    number: int
    title: str = ""
    body: str = ""
    labels: list[str] = field(default_factory=list)
    state: str = "OPEN"
    state_reason: str | None = None
    author_association: str = "NONE"
    project_status: str | None = None


@dataclass
class PostData:
    """Data class for Fider or FeatureBase post data."""

    url: str
    number: int
    vote_count: int
    github_url: str
    status: str = "open"


def _get_github_headers(*, include_content_type: bool = False) -> dict[str, str]:
    """Build standard GitHub API headers from the configured token."""
    headers = {
        "Authorization": f"token {get_env('GITHUB_API_TOKEN')}",
        "Accept": "application/vnd.github.v3+json",
    }
    if include_content_type:
        headers["Content-Type"] = "application/json"
    return headers


# ############################################################################
# Parse helpers
# ############################################################################


def parse_issue_url(issue_url: str) -> GithubIssueData:
    """Parse the issue URL and return the org, repo, and issue number."""
    pattern = r"https://github\.com/(?P<org>[\w-]+)/(?P<repo>[\w-]+)/issues/(?P<issue>\d+)"
    match = re.match(pattern, issue_url)
    if not match:
        raise ValueError(f"Invalid GitHub issue URL: {issue_url}")
    return GithubIssueData(
        org=match.group("org"),
        repo=match.group("repo"),
        number=int(match.group("issue")),
    )


def graphql_states_for(state: str) -> list[str]:
    """Convert CLI issue state ('open', 'closed', 'all') to GraphQL IssueState values."""
    normalized = state.strip().lower()
    if normalized not in GRAPHQL_STATES:
        raise ValueError(f"Unsupported GitHub issue state: {state}")
    return GRAPHQL_STATES[normalized]


def extract_project_status(
    issue_data: dict,
    project: int,
    owner: str | None = None,
) -> str | None:
    """Extract the Status single-select value for a specific GitHub Project number."""
    expected_owner = owner.lower() if owner else None
    project_items = (issue_data.get("projectItems") or {}).get("nodes") or []
    for item in project_items:
        if not item:
            continue
        item_project = item.get("project") or {}
        if item_project.get("number") != project:
            continue
        if expected_owner is not None:
            project_owner = (item_project.get("owner") or {}).get("login")
            if not project_owner or project_owner.lower() != expected_owner:
                continue
        status = item.get("status") or {}
        name = status.get("name")
        if name:
            return name
    return None


def parse_graphql_issues(
    nodes: list[dict],
    org: str,
    repo: str,
    project: int,
) -> dict[str, GithubIssueData]:
    """Parse GraphQL issue nodes into GithubIssueData keyed by issue URL."""
    issues_dict: dict[str, GithubIssueData] = {}
    for node in nodes:
        if not node:
            continue
        issue_url = node.get("url")
        issue_title = node.get("title")
        issue_number = node.get("number")
        if not issue_url or not issue_title or issue_number is None:
            continue

        raw_reason = node.get("stateReason")
        issues_dict[issue_url] = GithubIssueData(
            org=org,
            repo=repo,
            number=issue_number,
            title=issue_title,
            body=node.get("body") or "",
            state=(node.get("state") or "OPEN").upper(),
            state_reason=raw_reason.upper() if raw_reason else None,
            author_association=(node.get("authorAssociation") or "NONE").upper(),
            project_status=extract_project_status(node, project, owner=org),
        )
    return issues_dict


# ############################################################################
# GraphQL requests
# ############################################################################


def make_graphql_request(query: str, variables: dict) -> dict:
    """Execute a GitHub GraphQL request and fail fast on GraphQL errors."""
    url = "https://api.github.com/graphql"
    headers = _get_github_headers(include_content_type=True)
    try:
        response = make_request(
            url,
            headers,
            method="POST",
            data=json.dumps({"query": query, "variables": variables}),
        )
    except RequestError as e:
        err_and_exit(f"GitHub GraphQL request failed: {e}")
    if not isinstance(response, dict):
        err_and_exit(f"Unexpected GraphQL response format: {type(response)}")
    if response.get("errors"):
        err_and_exit(f"GraphQL errors: {response['errors']}")
    if "data" not in response or response["data"] is None:
        err_and_exit("No data in GraphQL response")
    return response


def make_paginated_graphql_request(
    query: str,
    variables: dict,
    batch: int,
) -> list[dict]:
    """Execute a cursor-paginated GitHub GraphQL query and return all issue nodes."""
    request_variables = dict(variables)
    request_variables["batch"] = max(1, min(batch, 100))
    cursor: str | None = None
    all_nodes: list[dict] = []

    while True:
        if cursor is not None:
            request_variables["cursor"] = cursor

        response = make_graphql_request(query, request_variables)
        repository = response["data"].get("repository")
        paginated_data = repository.get("issues") if isinstance(repository, dict) else None
        if not isinstance(paginated_data, dict):
            err_and_exit("Unexpected GraphQL response structure: missing 'repository.issues'")

        nodes = paginated_data.get("nodes") or []
        all_nodes.extend(nodes)

        page_info = paginated_data.get("pageInfo") or {}
        if page_info.get("hasNextPage"):
            end_cursor = page_info.get("endCursor")
            if not end_cursor:
                err_and_exit("GraphQL pagination returned hasNextPage=true without endCursor")
            cursor = end_cursor
        else:
            break

    return all_nodes


# ############################################################################
# Fetch GitHub issues
# ############################################################################


def fetch_github_issues_with_project(
    org: str,
    repo: str,
    label: str,
    project: int,
    state: str = "all",
    batch: int = 100,
) -> dict[str, GithubIssueData]:
    """Fetch GitHub issues and their Project v2 Status via paginated GraphQL."""
    log(
        f"Fetching {state} issues from {org}/{repo} with label '{label}' "
        f"and Project {project} status via GraphQL"
    )
    query = get_query_from_file("fetch-issues.graphql")
    variables = {
        "org": org,
        "repo": repo,
        "labels": [label],
        "states": graphql_states_for(state),
    }
    nodes = make_paginated_graphql_request(query, variables, batch)
    issues_dict = parse_graphql_issues(nodes, org=org, repo=repo, project=project)
    log(f"Found {len(issues_dict)} GitHub issues")
    return issues_dict


def fetch_github_issues(
    org: str,
    repo: str,
    label: str,
    state: str = "open",
    batch: int = 100,
    project: int | None = None,
) -> dict[str, GithubIssueData]:
    """Fetch GitHub issues using GraphQL (when project is set) or paginated REST."""
    if project is not None:
        return fetch_github_issues_with_project(
            org=org,
            repo=repo,
            label=label,
            project=project,
            state=state,
            batch=batch,
        )

    log(f"Fetching {state} issues from {org}/{repo} with label '{label}'")

    headers = _get_github_headers()
    url = f"https://api.github.com/repos/{org}/{repo}/issues"
    per_page = max(1, min(batch, 100))  # GitHub API max is 100
    page = 1
    all_issues: list[dict] = []

    while True:
        params = {
            "state": state,
            "labels": label,
            "per_page": per_page,
            "page": page,
        }
        query_string = urllib.parse.urlencode(params)
        full_url = f"{url}?{query_string}"
        try:
            page_data = make_request(full_url, headers)
        except RequestError as e:
            err_and_exit(f"Failed to fetch GitHub issues: {e}")
        if not isinstance(page_data, list):
            err_and_exit(f"Unexpected response format from GitHub API: {type(page_data)}")
        if not page_data:
            break
        all_issues.extend(page_data)
        if len(page_data) < per_page:
            break
        page += 1

    issues_dict: dict[str, GithubIssueData] = {}
    for issue in all_issues:
        # GitHub's REST /issues endpoint also returns pull requests; skip them.
        if "pull_request" in issue:
            continue

        issue_url = issue.get("html_url")
        issue_title = issue.get("title")
        issue_number = issue.get("number")

        if not issue_url or not issue_title or issue_number is None:
            continue

        raw_reason = issue.get("state_reason")
        issues_dict[issue_url] = GithubIssueData(
            org=org,
            repo=repo,
            number=issue_number,
            title=issue_title,
            body=issue.get("body") or "",
            state=(issue.get("state") or "open").upper(),
            state_reason=raw_reason.upper() if raw_reason else None,
            author_association=(issue.get("author_association") or "NONE").upper(),
        )

    log(f"Found {len(issues_dict)} GitHub issues")
    return issues_dict


# ############################################################################
# Update GitHub issues
# ############################################################################


def update_github_issue(
    org: str,
    repo: str,
    issue_number: int,
    issue_body: str,
) -> None:
    """Update a GitHub issue. Raises RequestError if the PATCH fails."""
    log(f"Updating GitHub issue #{issue_number} in {org}/{repo}")

    headers = _get_github_headers(include_content_type=True)
    url = f"https://api.github.com/repos/{org}/{repo}/issues/{issue_number}"
    data = {"body": issue_body}

    make_request(url, headers, method="PATCH", data=json.dumps(data))
    log(f"Successfully updated GitHub issue #{issue_number}")


def update_github_issues(
    issues: dict[str, GithubIssueData],
    posts: dict[str, PostData],
    *,
    dry_run: bool,
) -> list[str]:
    """Update GitHub issues with data from Fider or FeatureBase posts.

    A failed update for one issue is logged and the run moves on to the next
    issue. Returns the URLs of issues whose updates failed, so the caller can
    exit non-zero after every issue has been tried.
    """
    failed: list[str] = []
    if not posts:
        log("No posts to update")
        return failed

    log(f"Processing {len(posts)} posts (dry_run: {dry_run})")

    for issue_url, post in posts.items():
        issue = issues.get(issue_url)
        if not issue:
            log(f"Issue not found for post {issue_url}")
            continue

        # A duplicate post has been merged into another post (votes move to the
        # original), so don't point the issue's Fider section at it.
        if post.status == "duplicate":
            log(f"Skipping {issue_url} - Fider post #{post.number} is merged as a duplicate")
            continue

        log(f"Processing issue https://github.com/{issue.org}/{issue.repo}/issues/{issue.number}")

        issue_body = format_issue_body(
            current_body=issue.body,
            section="Fider",
            post_url=post.url,
            vote_count=post.vote_count,
        )

        if dry_run:
            log(f"[DRY RUN] Would update issue #{issue.number} with post URL: {post.url}")
            continue

        try:
            update_github_issue(
                org=issue.org,
                repo=issue.repo,
                issue_number=issue.number,
                issue_body=issue_body,
            )
        except RequestError as e:
            err(f"Failed to update {issue_url}: {e}")
            failed.append(issue_url)

    if failed:
        err(f"{len(failed)} GitHub issue(s) failed to update: {', '.join(failed)}")
    log("Finished processing all posts")
    return failed
