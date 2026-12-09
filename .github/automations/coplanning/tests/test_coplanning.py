"""Stdlib-only unit tests for the co-planning GitHub <-> Fider sync automation."""

import json
import os
import subprocess
import sys
import unittest
import urllib.error
from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import Self
from unittest.mock import patch

COPLANNING_DIR = Path(__file__).resolve().parent.parent
if str(COPLANNING_DIR) not in sys.path:
    sys.path.insert(0, str(COPLANNING_DIR))

import fider
import github
import run
import utils


def _make_issue(
    number: int = 100,
    *,
    title: str = "[SDK] Example proposal",
    body: str = "### Summary\n\nExample summary.",
    state: str = "OPEN",
    state_reason: str | None = None,
    author_association: str = "COLLABORATOR",
    project_status: str | None = "Todo",
) -> tuple[str, github.GithubIssueData]:
    url = f"https://github.com/HHS/simpler-grants-protocol/issues/{number}"
    return (
        url,
        github.GithubIssueData(
            org="HHS",
            repo="simpler-grants-protocol",
            number=number,
            title=title,
            body=body,
            state=state,
            state_reason=state_reason,
            author_association=author_association,
            project_status=project_status,
        ),
    )


def _make_post(
    number: int = 10,
    *,
    issue_number: int = 100,
    status: str = "open",
    vote_count: int = 3,
) -> tuple[str, github.PostData]:
    issue_url = f"https://github.com/HHS/simpler-grants-protocol/issues/{issue_number}"
    return (
        issue_url,
        github.PostData(
            url=f"https://commongrants.fider.io/posts/{number}",
            number=number,
            vote_count=vote_count,
            github_url=issue_url,
            status=status,
        ),
    )


class _FakeHTTPResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class ImportWithoutSecretsTests(unittest.TestCase):
    def test_modules_import_without_tokens_in_env(self) -> None:
        clean_env = {"PATH": os.environ.get("PATH", "")}
        proc = subprocess.run(
            [sys.executable, "-c", "import utils, github, fider, run"],
            cwd=str(COPLANNING_DIR),
            env=clean_env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)


class UtilsTests(unittest.TestCase):
    def test_make_request_handles_empty_and_minimal_bodies(self) -> None:
        for payload, expected in [
            (b"{}", {}),
            (b"", {}),
            (b"   \n", {}),
            (b'[{"number": 1}]', [{"number": 1}]),
        ]:
            with self.subTest(payload=payload):
                headers = {"Authorization": "Bearer test"}
                with patch(
                    "urllib.request.urlopen",
                    return_value=_FakeHTTPResponse(payload),
                ) as mock_open:
                    result = utils.make_request(
                        "https://example.test/api",
                        headers,
                        method="PUT",
                        data='{"status": "completed"}',
                    )
                self.assertEqual(result, expected)
                # Does not mutate caller's headers dict
                self.assertNotIn("User-Agent", headers)
                req = mock_open.call_args.args[0]
                self.assertEqual(req.get_method(), "PUT")
                self.assertIn("User-agent", req.headers)
                self.assertEqual(
                    mock_open.call_args.kwargs["timeout"],
                    utils.DEFAULT_TIMEOUT_SECONDS,
                )

    def test_make_request_raises_request_error_on_http_error_and_invalid_json(
        self,
    ) -> None:
        http_err = urllib.error.HTTPError(
            url="https://example.test/api",
            code=500,
            msg="Internal Server Error",
            hdrs=Message(),
            fp=BytesIO(b"error"),
        )
        self.addCleanup(http_err.close)
        with (
            patch("urllib.request.urlopen", side_effect=http_err),
            self.assertRaises(utils.RequestError) as ctx,
        ):
            utils.make_request("https://example.test/api", {})
        self.assertIn("500", str(ctx.exception))

        with (
            patch(
                "urllib.request.urlopen",
                return_value=_FakeHTTPResponse(b"not-json"),
            ),
            self.assertRaises(utils.RequestError),
        ):
            utils.make_request("https://example.test/api", {})

    def test_get_query_from_file(self) -> None:
        query = utils.get_query_from_file("fetch-issues.graphql")
        self.assertIn("projectItems", query)
        self.assertIn("authorAssociation", query)
        self.assertIn("stateReason", query)

        with self.assertRaises(SystemExit) as ctx:
            utils.get_query_from_file("does-not-exist.graphql")
        self.assertEqual(ctx.exception.code, 1)


class FiderFetchAndParseTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_fetch_posts_fetches_all_statuses_including_duplicate(self) -> None:
        sample = [
            {
                "number": 6,
                "votesCount": 8,
                "status": "open",
                "user": {"role": "administrator"},
                "description": (
                    "Summary\n\n**Technical details**\n"
                    "For more information, see the "
                    "[GitHub issue](https://github.com/HHS/simpler-grants-protocol/issues/334)"
                ),
            }
        ]
        with patch("fider.make_request", return_value=sample) as mock_req:
            posts = fider.fetch_posts()

        mock_req.assert_called_once_with(
            "https://commongrants.fider.io/api/v1/posts"
            "?view=recent&limit=all&statuses=open,started,planned,completed,declined,duplicate",
            {"Authorization": "Bearer fider-secret"},
        )
        issue_url = "https://github.com/HHS/simpler-grants-protocol/issues/334"
        self.assertIn(issue_url, posts)
        post = posts[issue_url]
        self.assertEqual(post.number, 6)
        self.assertEqual(post.vote_count, 8)
        self.assertEqual(post.status, "open")
        self.assertEqual(post.url, "https://commongrants.fider.io/posts/6")

    def test_parse_posts_uses_last_github_url_and_normalizes_status(self) -> None:
        raw_posts = [
            {
                "number": 2,
                "votesCount": 7,
                "status": "Completed",
                "user": {"role": "administrator"},
                "description": (
                    "Related to [GitHub issue](https://github.com/HHS/simpler-grants-protocol/issues/1).\n"
                    "For more information, see the "
                    "[GitHub issue](https://github.com/HHS/simpler-grants-protocol/issues/321)"
                ),
            },
            {
                "number": 99,
                "votesCount": 1,
                "status": "open",
                "user": {"role": "administrator"},
                "description": "No GitHub link here",
            },
            {
                "number": 100,
                "votesCount": 0,
                "status": "open",
                "user": {"role": "administrator"},
                "description": None,
            },
        ]
        parsed = fider.parse_posts(raw_posts, "https://commongrants.fider.io")
        self.assertEqual(
            list(parsed.keys()),
            ["https://github.com/HHS/simpler-grants-protocol/issues/321"],
        )
        post = parsed["https://github.com/HHS/simpler-grants-protocol/issues/321"]
        self.assertEqual(post.status, "completed")
        self.assertEqual(post.number, 2)

    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_fetch_posts_exits_on_empty_dict_or_non_list_response(self) -> None:
        for bad_payload in ({}, {"error": "unavailable"}, "unexpected"):
            with (
                self.subTest(payload=bad_payload),
                patch("fider.make_request", return_value=bad_payload),
                self.assertRaises(SystemExit) as ctx,
            ):
                fider.fetch_posts()
            self.assertEqual(ctx.exception.code, 1)

        with patch("fider.make_request", return_value=[]):
            self.assertEqual(fider.fetch_posts(), {})

        with (
            patch("fider.make_request", side_effect=utils.RequestError("503")),
            self.assertRaises(SystemExit) as ctx,
        ):
            fider.fetch_posts()
        self.assertEqual(ctx.exception.code, 1)

    def test_parse_posts_ignores_non_staff_posts_and_resolves_collisions(self) -> None:
        issue_url = "https://github.com/HHS/simpler-grants-protocol/issues/323"
        desc = f"Summary\n\nFor more information, see the [GitHub issue]({issue_url})"

        # A lone visitor post (or missing user role) must be ignored and logged so
        # external Fider visitors cannot trigger admin status updates or front-run issues.
        for bad_post in (
            {
                "number": 99,
                "votesCount": 1,
                "status": "open",
                "user": {"role": "visitor"},
                "description": desc,
            },
            {
                "number": 98,
                "votesCount": 0,
                "status": "open",
                "description": desc,
            },
        ):
            with (
                self.subTest(post_number=bad_post["number"]),
                self.assertLogs(utils.logger, level="INFO") as logs,
            ):
                parsed_bad = fider.parse_posts([bad_post], "https://commongrants.fider.io")
            self.assertEqual(parsed_bad, {})
            self.assertTrue(any("Ignoring Fider post" in line for line in logs.output))

        # Newer visitor post arrives before older collaborator post: visitor post is
        # ignored and collaborator post is kept.
        posts_visitor_vs_collab = [
            {
                "number": 99,
                "votesCount": 1,
                "status": "open",
                "user": {"role": "visitor"},
                "description": desc,
            },
            {
                "number": 4,
                "votesCount": 5,
                "status": "open",
                "user": {"role": "collaborator"},
                "description": desc,
            },
        ]
        parsed = fider.parse_posts(posts_visitor_vs_collab, "https://commongrants.fider.io")
        self.assertEqual(parsed[issue_url].number, 4)

        # Active post beats terminal post regardless of API ordering.
        posts_active_vs_terminal = [
            {
                "number": 20,
                "votesCount": 3,
                "status": "open",
                "user": {"role": "administrator"},
                "description": desc,
            },
            {
                "number": 4,
                "votesCount": 1,
                "status": "declined",
                "user": {"role": "administrator"},
                "description": desc,
            },
        ]
        parsed2 = fider.parse_posts(posts_active_vs_terminal, "https://commongrants.fider.io")
        self.assertEqual(parsed2[issue_url].number, 20)
        parsed3 = fider.parse_posts(
            list(reversed(posts_active_vs_terminal)), "https://commongrants.fider.io"
        )
        self.assertEqual(parsed3[issue_url].number, 20)

        # Two active staff posts: first (newest in Fider view=all order) wins.
        posts_two_active = [
            {
                "number": 25,
                "votesCount": 2,
                "status": "open",
                "user": {"role": "administrator"},
                "description": desc,
            },
            {
                "number": 10,
                "votesCount": 8,
                "status": "planned",
                "user": {"role": "administrator"},
                "description": desc,
            },
        ]
        parsed4 = fider.parse_posts(posts_two_active, "https://commongrants.fider.io")
        self.assertEqual(parsed4[issue_url].number, 25)

        # A newer post merged as duplicate into an older completed post: the
        # original wins regardless of API ordering, so the Fider-to-GitHub sync
        # (which skips duplicates) still links the issue to the surviving post.
        posts_duplicate_vs_completed = [
            {
                "number": 30,
                "votesCount": 0,
                "status": "duplicate",
                "user": {"role": "administrator"},
                "description": desc,
            },
            {
                "number": 5,
                "votesCount": 9,
                "status": "completed",
                "user": {"role": "administrator"},
                "description": desc,
            },
        ]
        for ordering in (posts_duplicate_vs_completed, list(reversed(posts_duplicate_vs_completed))):
            parsed5 = fider.parse_posts(ordering, "https://commongrants.fider.io")
            self.assertEqual(parsed5[issue_url].number, 5)


class CollaboratorFilteringTests(unittest.TestCase):
    def test_allowed_associations_create_and_update_open_posts(self) -> None:
        for assoc in ("OWNER", "MEMBER", "COLLABORATOR"):
            with self.subTest(author_association=assoc, mode="create"):
                url, issue = _make_issue(number=500, author_association=assoc)
                with (
                    patch("fider.create_post", return_value=None) as mock_create,
                    patch("fider.update_post") as mock_update,
                    patch("fider.update_post_status") as mock_status,
                ):
                    fider.upsert_posts(
                        {url: issue},
                        {},
                        update_existing=True,
                        dry_run=False,
                    )
                mock_create.assert_called_once()
                mock_update.assert_not_called()
                mock_status.assert_not_called()

            with self.subTest(author_association=assoc, mode="update"):
                url, issue = _make_issue(number=500, author_association=assoc)
                _, existing = _make_post(number=12, issue_number=500, status="open")
                with (
                    patch("fider.create_post") as mock_create,
                    patch("fider.update_post") as mock_update,
                    patch("fider.update_post_status") as mock_status,
                ):
                    fider.upsert_posts(
                        {url: issue},
                        {url: existing},
                        update_existing=True,
                        dry_run=False,
                    )
                mock_create.assert_not_called()
                mock_update.assert_called_once()
                self.assertEqual(mock_update.call_args.kwargs["post_number"], 12)
                mock_status.assert_not_called()

    def test_non_collaborators_cannot_create_posts_and_are_logged(self) -> None:
        for assoc in ("CONTRIBUTOR", "NONE", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER"):
            with self.subTest(author_association=assoc):
                url, issue = _make_issue(number=632, author_association=assoc)
                with (
                    patch("fider.create_post") as mock_create,
                    patch("fider.update_post") as mock_update,
                    patch("fider.update_post_status") as mock_status,
                    self.assertLogs(utils.logger, level="INFO") as logs,
                ):
                    fider.upsert_posts(
                        {url: issue},
                        {},
                        update_existing=True,
                        dry_run=False,
                    )
                mock_create.assert_not_called()
                mock_update.assert_not_called()
                mock_status.assert_not_called()
                self.assertTrue(
                    any(assoc in line and url in line for line in logs.output),
                    msg=logs.output,
                )

    def test_non_collaborator_with_existing_post_skips_content_update_but_syncs_status(
        self,
    ) -> None:
        url, issue = _make_issue(
            number=632,
            author_association="CONTRIBUTOR",
            project_status="In Progress",
        )
        _, post = _make_post(number=20, issue_number=632, status="open")
        with (
            patch("fider.create_post") as mock_create,
            patch("fider.update_post") as mock_update,
            patch("fider.update_post_status") as mock_status,
        ):
            fider.upsert_posts(
                {url: issue},
                {url: post},
                update_existing=True,
                dry_run=False,
            )
        mock_create.assert_not_called()
        mock_update.assert_not_called()
        mock_status.assert_called_once()
        self.assertEqual(mock_status.call_args.kwargs["status"], "started")


class ClosedIssueBehaviorTests(unittest.TestCase):
    def test_closed_issue_without_fider_post_is_never_created(self) -> None:
        url, issue = _make_issue(
            number=342,
            state="CLOSED",
            state_reason="COMPLETED",
            author_association="COLLABORATOR",
            project_status="Done",
        )
        with (
            patch("fider.create_post") as mock_create,
            patch("fider.update_post") as mock_update,
            patch("fider.update_post_status") as mock_status,
            self.assertLogs(utils.logger, level="INFO") as logs,
        ):
            fider.upsert_posts({url: issue}, {}, update_existing=True, dry_run=False)
        mock_create.assert_not_called()
        mock_update.assert_not_called()
        mock_status.assert_not_called()
        self.assertTrue(any("closed" in line and url in line for line in logs.output))

    def test_closed_issue_with_fider_post_never_overwrites_title_or_description(
        self,
    ) -> None:
        url, issue = _make_issue(
            number=334,
            state="CLOSED",
            state_reason="COMPLETED",
            author_association="COLLABORATOR",
            project_status="Done",
        )
        _, post = _make_post(number=6, issue_number=334, status="open")
        with (
            patch("fider.create_post") as mock_create,
            patch("fider.update_post") as mock_update,
            patch("fider.update_post_status") as mock_status,
        ):
            fider.upsert_posts(
                {url: issue},
                {url: post},
                update_existing=True,
                dry_run=False,
            )
        mock_create.assert_not_called()
        mock_update.assert_not_called()
        mock_status.assert_called_once()
        self.assertEqual(mock_status.call_args.kwargs["post_number"], 6)
        self.assertEqual(mock_status.call_args.kwargs["status"], "completed")
        self.assertIn(url, mock_status.call_args.kwargs["text"])


class StatusMappingAndForwardOnlyTests(unittest.TestCase):
    def test_in_progress_and_in_review_move_open_and_planned_to_started(self) -> None:
        for proj_status in ("In Progress", "In Review"):
            for fider_status in ("open", "planned"):
                with self.subTest(project_status=proj_status, fider_status=fider_status):
                    url, issue = _make_issue(number=615, project_status=proj_status)
                    _, post = _make_post(number=16, issue_number=615, status=fider_status)
                    with (
                        patch("fider.update_post"),
                        patch("fider.update_post_status") as mock_status,
                    ):
                        fider.upsert_posts(
                            {url: issue},
                            {url: post},
                            update_existing=False,
                            dry_run=False,
                        )
                    mock_status.assert_called_once()
                    self.assertEqual(mock_status.call_args.kwargs["status"], "started")
                    self.assertIn(url, mock_status.call_args.kwargs["text"])

    def test_closed_completed_and_not_planned_transition_non_terminal_posts(self) -> None:
        for reason, expected_status in (
            ("COMPLETED", "completed"),
            ("NOT_PLANNED", "declined"),
        ):
            for fider_status in ("open", "planned", "started"):
                with self.subTest(reason=reason, fider_status=fider_status):
                    url, issue = _make_issue(
                        number=334,
                        state="CLOSED",
                        state_reason=reason,
                        project_status="Done",
                    )
                    _, post = _make_post(number=6, issue_number=334, status=fider_status)
                    with patch("fider.update_post_status") as mock_status:
                        fider.upsert_posts(
                            {url: issue},
                            {url: post},
                            update_existing=True,
                            dry_run=False,
                        )
                    mock_status.assert_called_once()
                    self.assertEqual(mock_status.call_args.kwargs["status"], expected_status)
                    self.assertIn(url, mock_status.call_args.kwargs["text"])

    def test_closed_duplicate_and_none_reason_are_logged_and_skipped(self) -> None:
        for reason in ("DUPLICATE", None):
            with self.subTest(state_reason=reason):
                url, issue = _make_issue(
                    number=700,
                    state="CLOSED",
                    state_reason=reason,
                )
                _, post = _make_post(number=21, issue_number=700, status="open")
                with (
                    patch("fider.update_post_status") as mock_status,
                    self.assertLogs(utils.logger, level="INFO") as logs,
                ):
                    fider.upsert_posts(
                        {url: issue},
                        {url: post},
                        update_existing=True,
                        dry_run=False,
                    )
                mock_status.assert_not_called()
                self.assertTrue(any(url in line for line in logs.output))

    def test_forward_only_guards_never_downgrade_or_reupdate(self) -> None:
        cases = [
            # Open issues with Todo/Blocked/Done/None must not downgrade planned/started/completed
            ("OPEN", None, "Todo", "planned"),
            ("OPEN", None, "Todo", "started"),
            ("OPEN", None, "Blocked", "started"),
            ("OPEN", None, "Done", "open"),
            ("OPEN", None, None, "planned"),
            # Open In Progress / In Review must not re-update started or downgrade terminal
            ("OPEN", None, "In Progress", "started"),
            ("OPEN", None, "In Review", "started"),
            ("OPEN", None, "In Progress", "completed"),
            ("OPEN", None, "In Review", "declined"),
            ("OPEN", None, "In Progress", "duplicate"),
            # Closed issues must not re-update already-terminal Fider posts
            ("CLOSED", "COMPLETED", "Done", "completed"),
            ("CLOSED", "COMPLETED", "Done", "declined"),
            ("CLOSED", "COMPLETED", "Done", "duplicate"),
            ("CLOSED", "NOT_PLANNED", "Done", "completed"),
            ("CLOSED", "NOT_PLANNED", "Done", "declined"),
            ("CLOSED", "NOT_PLANNED", "Done", "duplicate"),
        ]
        for state, reason, proj_status, fider_status in cases:
            with self.subTest(
                state=state,
                reason=reason,
                project_status=proj_status,
                fider_status=fider_status,
            ):
                url, issue = _make_issue(
                    number=321,
                    state=state,
                    state_reason=reason,
                    project_status=proj_status,
                )
                _, post = _make_post(number=2, issue_number=321, status=fider_status)
                with (
                    patch("fider.update_post") as mock_update,
                    patch("fider.update_post_status") as mock_status,
                ):
                    fider.upsert_posts(
                        {url: issue},
                        {url: post},
                        update_existing=True,
                        dry_run=False,
                    )
                mock_status.assert_not_called()
                if fider_status in fider.TERMINAL_FIDER_STATUSES:
                    mock_update.assert_not_called()

    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_update_post_status_sends_put_with_json_payload(self) -> None:
        with patch("fider.make_request", return_value={}) as mock_req:
            fider.update_post_status(
                post_number=6,
                status="completed",
                text="Done. See [GitHub issue](https://github.com/HHS/simpler-grants-protocol/issues/334).",
                dry_run=False,
            )
        mock_req.assert_called_once()
        args, kwargs = mock_req.call_args
        self.assertEqual(args[0], "https://commongrants.fider.io/api/v1/posts/6/status")
        self.assertEqual(
            args[1],
            {
                "Authorization": "Bearer fider-secret",
                "Content-Type": "application/json",
            },
        )
        self.assertEqual(kwargs["method"], "PUT")
        body = json.loads(kwargs["data"])
        self.assertEqual(body["status"], "completed")
        self.assertIn("/issues/334", body["text"])

    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_create_post_extracts_int_number_and_ignores_non_int(self) -> None:
        for response, expected in (
            ({"id": 10, "number": 42}, 42),
            ({"id": 10, "number": True}, None),
            ({"id": 10, "number": "42"}, None),
            ({}, None),
        ):
            with (
                self.subTest(response=response),
                patch("fider.make_request", return_value=response) as mock_req,
            ):
                result = fider.create_post("Example title", "Example body", dry_run=False)
            self.assertEqual(result, expected)
            mock_req.assert_called_once()

    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_newly_created_in_progress_issue_also_sets_started_status(self) -> None:
        url, issue = _make_issue(number=901, project_status="In Progress")
        with (
            patch("fider.create_post", return_value=42) as mock_create,
            patch("fider.update_post_status") as mock_status,
        ):
            fider.upsert_posts({url: issue}, {}, update_existing=True, dry_run=False)
        mock_create.assert_called_once()
        mock_status.assert_called_once()
        self.assertEqual(mock_status.call_args.kwargs["post_number"], 42)
        self.assertEqual(mock_status.call_args.kwargs["status"], "started")

    def test_dry_run_makes_zero_write_requests_and_logs_planned_actions(self) -> None:
        open_new_url, open_new = _make_issue(number=901, project_status="In Progress")
        open_ext_url, open_ext = _make_issue(number=902, author_association="NONE")
        open_upd_url, open_upd = _make_issue(number=903, project_status="In Review")
        closed_done_url, closed_done = _make_issue(
            number=321, state="CLOSED", state_reason="COMPLETED", project_status="Done"
        )
        closed_drift_url, closed_drift = _make_issue(
            number=334, state="CLOSED", state_reason="COMPLETED", project_status="Done"
        )
        closed_dup_url, closed_dup = _make_issue(
            number=904, state="CLOSED", state_reason="DUPLICATE"
        )
        closed_missing_url, closed_missing = _make_issue(
            number=342, state="CLOSED", state_reason="COMPLETED"
        )

        issues = {
            open_new_url: open_new,
            open_ext_url: open_ext,
            open_upd_url: open_upd,
            closed_done_url: closed_done,
            closed_drift_url: closed_drift,
            closed_dup_url: closed_dup,
            closed_missing_url: closed_missing,
        }
        posts = dict(
            [
                _make_post(number=15, issue_number=903, status="planned"),
                _make_post(number=2, issue_number=321, status="completed"),
                _make_post(number=6, issue_number=334, status="open"),
                _make_post(number=19, issue_number=904, status="open"),
            ]
        )

        with (
            patch("fider.make_request") as mock_req,
            self.assertLogs(utils.logger, level="INFO") as logs,
        ):
            fider.upsert_posts(issues, posts, update_existing=True, dry_run=True)

        mock_req.assert_not_called()
        joined = "\n".join(logs.output)
        self.assertIn("DRY RUN: Would create post", joined)
        self.assertIn("DRY RUN: Would also update newly created Fider post", joined)
        self.assertIn("DRY RUN: Would update post #15", joined)
        self.assertIn("DRY RUN: Would update Fider post #15 status to 'started'", joined)
        self.assertIn("DRY RUN: Would update Fider post #6 status to 'completed'", joined)
        self.assertIn("already in terminal status 'completed'", joined)
        self.assertIn("closed as DUPLICATE", joined)
        self.assertIn("author association 'NONE'", joined)
        self.assertIn("issue is closed and has no linked Fider post", joined)


class GitHubFetchAndPaginationTests(unittest.TestCase):
    def test_extract_project_status_handles_missing_and_null_fields(self) -> None:
        issue = {
            "projectItems": {
                "nodes": [
                    None,
                    {"project": None, "status": {"name": "In Progress"}},
                    {
                        "project": {"number": 17, "owner": {"login": "external-org"}},
                        "status": {"name": "In Progress"},
                    },
                    {
                        "project": {"number": 99, "owner": {"login": "HHS"}},
                        "status": {"name": "In Progress"},
                    },
                    {
                        "project": {"number": 17, "owner": {"login": "HHS"}},
                        "status": None,
                    },
                    {
                        "project": {"number": 17, "owner": {"login": "HHS"}},
                        "status": {"name": "In Review"},
                    },
                ]
            }
        }
        self.assertEqual(github.extract_project_status(issue, 17, owner="HHS"), "In Review")
        self.assertIsNone(github.extract_project_status(issue, 17, owner="other-org"))
        self.assertIsNone(github.extract_project_status({"projectItems": None}, 17, owner="HHS"))
        self.assertIsNone(github.extract_project_status({}, 17, owner="HHS"))

    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_graphql_pagination_fetches_all_pages_and_parses_open_and_closed(
        self,
    ) -> None:
        page1 = {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": [
                            {
                                "url": "https://github.com/HHS/simpler-grants-protocol/issues/334",
                                "number": 334,
                                "title": "[Website] Playground",
                                "body": None,
                                "state": "CLOSED",
                                "stateReason": "COMPLETED",
                                "authorAssociation": "COLLABORATOR",
                                "projectItems": {
                                    "nodes": [
                                        {
                                            "project": {"number": 17, "owner": {"login": "HHS"}},
                                            "status": {"name": "Done"},
                                        }
                                    ]
                                },
                            }
                        ],
                        "pageInfo": {"hasNextPage": True, "endCursor": "cursor-1"},
                    }
                }
            }
        }
        page2 = {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": [
                            {
                                "url": "https://github.com/HHS/simpler-grants-protocol/issues/615",
                                "number": 615,
                                "title": "[AI] Dev tooling",
                                "body": "### Summary\nDetails",
                                "state": "OPEN",
                                "stateReason": None,
                                "authorAssociation": "MEMBER",
                                "projectItems": {
                                    "nodes": [
                                        {
                                            "project": {"number": 17, "owner": {"login": "HHS"}},
                                            "status": {"name": "In Progress"},
                                        }
                                    ]
                                },
                            }
                        ],
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                    }
                }
            }
        }

        with patch("github.make_request", side_effect=[page1, page2]) as mock_req:
            issues = github.fetch_github_issues(
                org="HHS",
                repo="simpler-grants-protocol",
                label="co-planning",
                state="all",
                batch=150,
                project=17,
            )

        self.assertEqual(mock_req.call_count, 2)
        first_payload = json.loads(mock_req.call_args_list[0].kwargs["data"])
        second_payload = json.loads(mock_req.call_args_list[1].kwargs["data"])
        self.assertEqual(first_payload["variables"]["states"], ["OPEN", "CLOSED"])
        self.assertEqual(first_payload["variables"]["batch"], 100)
        self.assertNotIn("cursor", first_payload["variables"])
        self.assertEqual(second_payload["variables"]["cursor"], "cursor-1")

        self.assertEqual(len(issues), 2)
        i334 = issues["https://github.com/HHS/simpler-grants-protocol/issues/334"]
        self.assertEqual(i334.state, "CLOSED")
        self.assertEqual(i334.state_reason, "COMPLETED")
        self.assertEqual(i334.body, "")
        self.assertEqual(i334.project_status, "Done")

        i615 = issues["https://github.com/HHS/simpler-grants-protocol/issues/615"]
        self.assertEqual(i615.state, "OPEN")
        self.assertIsNone(i615.state_reason)
        self.assertEqual(i615.author_association, "MEMBER")
        self.assertEqual(i615.project_status, "In Progress")

    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_graphql_pagination_fails_fast_when_has_next_page_missing_cursor(self) -> None:
        malformed_page = {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": [],
                        "pageInfo": {"hasNextPage": True, "endCursor": None},
                    }
                }
            }
        }
        with (
            patch("github.make_request", return_value=malformed_page),
            self.assertRaises(SystemExit) as ctx,
        ):
            github.fetch_github_issues(
                org="HHS",
                repo="simpler-grants-protocol",
                label="co-planning",
                state="all",
                project=17,
            )
        self.assertEqual(ctx.exception.code, 1)

    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_graphql_errors_fail_fast(self) -> None:
        with (
            patch(
                "github.make_request",
                return_value={"errors": [{"message": "Resource not accessible"}]},
            ),
            self.assertRaises(SystemExit) as ctx,
        ):
            github.fetch_github_issues(
                org="HHS",
                repo="simpler-grants-protocol",
                label="co-planning",
                state="all",
                project=17,
            )
        self.assertEqual(ctx.exception.code, 1)

    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_rest_fetch_paginates_and_skips_prs_without_project_query(self) -> None:
        page1 = [
            {
                "html_url": "https://github.com/HHS/simpler-grants-protocol/issues/323",
                "number": 323,
                "title": "[SDK] Go SDK",
                "body": "Body",
                "state": "open",
                "state_reason": None,
                "author_association": "COLLABORATOR",
            },
            {
                "html_url": "https://github.com/HHS/simpler-grants-protocol/pull/999",
                "number": 999,
                "title": "Some PR",
                "pull_request": {"url": "..."},
            },
        ]
        page2 = [
            {
                "html_url": "https://github.com/HHS/simpler-grants-protocol/issues/329",
                "number": 329,
                "title": "[SDK] Go client",
                "body": None,
                "state": "open",
                "state_reason": None,
                "author_association": "OWNER",
            }
        ]
        with patch("github.make_request", side_effect=[page1, page2]) as mock_req:
            issues = github.fetch_github_issues(
                org="HHS",
                repo="simpler-grants-protocol",
                label="co-planning",
                state="open",
                batch=2,
                project=None,
            )

        self.assertEqual(mock_req.call_count, 2)
        self.assertIn("page=1", mock_req.call_args_list[0].args[0])
        self.assertIn("page=2", mock_req.call_args_list[1].args[0])
        self.assertEqual(
            sorted(issues.keys()),
            [
                "https://github.com/HHS/simpler-grants-protocol/issues/323",
                "https://github.com/HHS/simpler-grants-protocol/issues/329",
            ],
        )
        self.assertEqual(
            issues["https://github.com/HHS/simpler-grants-protocol/issues/329"].body, ""
        )


class PerIssueFailureTests(unittest.TestCase):
    @patch.dict(
        os.environ,
        {"FIDER_API_TOKEN": "fider-secret", "FIDER_BOARD": "commongrants"},
        clear=False,
    )
    def test_failed_fider_write_is_logged_and_later_issues_still_sync(self) -> None:
        first_url, first = _make_issue(number=334, state="CLOSED", state_reason="COMPLETED")
        second_url, second = _make_issue(number=335, state="CLOSED", state_reason="COMPLETED")
        posts = dict(
            [
                _make_post(number=6, issue_number=334, status="open"),
                _make_post(number=7, issue_number=335, status="open"),
            ]
        )

        def fail_first(url: str, *args, **kwargs) -> dict:
            if url.endswith("/posts/6/status"):
                raise utils.RequestError("PUT failed: 500 - Internal Server Error")
            return {}

        with (
            patch("fider.make_request", side_effect=fail_first) as mock_req,
            self.assertLogs(utils.logger, level="ERROR") as logs,
        ):
            failed = fider.upsert_posts(
                {first_url: first, second_url: second}, posts, dry_run=False
            )

        self.assertEqual(failed, [first_url])
        called_urls = [c.args[0] for c in mock_req.call_args_list]
        self.assertIn("https://commongrants.fider.io/api/v1/posts/7/status", called_urls)
        joined = "\n".join(logs.output)
        self.assertIn(f"Failed to sync {first_url} to Fider", joined)
        self.assertIn("1 issue(s) failed to sync to Fider", joined)

    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_failed_github_patch_is_logged_and_later_issues_still_update(self) -> None:
        first_url, first = _make_issue(number=334)
        second_url, second = _make_issue(number=335)
        posts = dict(
            [
                _make_post(number=6, issue_number=334),
                _make_post(number=7, issue_number=335),
            ]
        )

        def fail_first(url: str, *args, **kwargs) -> dict:
            if url.endswith("/issues/334"):
                raise utils.RequestError("PATCH failed: 502 - Bad Gateway")
            return {"number": 335}

        with (
            patch("github.make_request", side_effect=fail_first) as mock_req,
            self.assertLogs(utils.logger, level="ERROR"),
        ):
            failed = github.update_github_issues(
                {first_url: first, second_url: second}, posts, dry_run=False
            )

        self.assertEqual(failed, [first_url])
        self.assertEqual(mock_req.call_count, 2)

    def test_main_exits_non_zero_after_trying_every_issue(self) -> None:
        argv = [
            "run.py",
            "--org",
            "HHS",
            "--repo",
            "simpler-grants-protocol",
            "--label",
            "co-planning",
            "--issue-section",
            "Summary",
            "--platform",
            "fider",
            "--sync-direction",
            "github-to-platform",
        ]
        for failed, expected in (([], 0), (["https://github.com/x/y/issues/1"], 1)):
            with (
                self.subTest(failed=failed),
                patch.object(sys, "argv", argv),
                patch("run.sync_github_to_fider", return_value=failed),
            ):
                self.assertEqual(run.main(), expected)


class FiderToGitHubDuplicateTests(unittest.TestCase):
    @patch.dict(os.environ, {"GITHUB_API_TOKEN": "gh-secret"}, clear=False)
    def test_duplicate_posts_do_not_update_the_issue_fider_section(self) -> None:
        dup_url, dup_issue = _make_issue(number=334)
        live_url, live_issue = _make_issue(number=335)
        posts = dict(
            [
                _make_post(number=6, issue_number=334, status="duplicate"),
                _make_post(number=7, issue_number=335, status="started"),
            ]
        )

        with (
            patch("github.make_request", return_value={"number": 335}) as mock_req,
            self.assertLogs(utils.logger, level="INFO") as logs,
        ):
            failed = github.update_github_issues(
                {dup_url: dup_issue, live_url: live_issue}, posts, dry_run=False
            )

        self.assertEqual(failed, [])
        mock_req.assert_called_once()
        self.assertTrue(mock_req.call_args.args[0].endswith("/issues/335"))
        self.assertIn("Fider post #6 is merged as a duplicate", "\n".join(logs.output))


class RunRoutingTests(unittest.TestCase):
    def test_parse_args_and_direction_routing(self) -> None:
        gh_to_fider_args = run.parse_args(
            [
                "--org",
                "HHS",
                "--repo",
                "simpler-grants-protocol",
                "--label",
                "co-planning",
                "--issue-section",
                "Summary",
                "--platform",
                "fider",
                "--sync-direction",
                "github-to-platform",
                "--project",
                "17",
                "--state",
                "all",
                "--update-existing",
                "--dry-run",
            ]
        )
        self.assertEqual(gh_to_fider_args.project, 17)
        self.assertEqual(gh_to_fider_args.state, "all")

        with (
            patch("run.github.fetch_github_issues", return_value={}) as mock_gh,
            patch("run.fider.fetch_posts", return_value={}),
            patch("run.fider.upsert_posts") as mock_upsert,
        ):
            run.sync_github_to_fider(gh_to_fider_args)

        mock_gh.assert_called_once_with(
            org="HHS",
            repo="simpler-grants-protocol",
            label="co-planning",
            state="all",
            batch=100,
            project=17,
        )
        mock_upsert.assert_called_once()

        fider_to_gh_args = run.parse_args(
            [
                "--org",
                "HHS",
                "--repo",
                "simpler-grants-protocol",
                "--label",
                "co-planning",
                "--issue-section",
                "Summary",
                "--platform",
                "fider",
                "--sync-direction",
                "platform-to-github",
                "--dry-run",
            ]
        )
        self.assertIsNone(fider_to_gh_args.project)
        self.assertEqual(fider_to_gh_args.state, "open")

        with (
            patch("run.fider.fetch_posts", return_value={}),
            patch("run.github.fetch_github_issues", return_value={}) as mock_gh2,
            patch("run.github.update_github_issues"),
        ):
            run.sync_fider_to_github(fider_to_gh_args)

        mock_gh2.assert_called_once_with(
            org="HHS",
            repo="simpler-grants-protocol",
            label="co-planning",
            state="open",
            batch=100,
        )


if __name__ == "__main__":
    unittest.main()
