
import logging
import os
import time
from typing import Any, Optional

import requests
from dotenv import load_dotenv


load_dotenv()

logger = logging.getLogger(__name__)


class GitHubAPIError(Exception):
    """Raised when a GitHub API request fails."""


class GitHubClient:
    """
    Reusable GitHub REST and GraphQL API client.

    Supports:
    - Token authentication
    - REST API requests
    - GraphQL requests
    - Pagination
    - Rate-limit monitoring
    - Retry handling
    """

    BASE_URL = "https://api.github.com"
    GRAPHQL_URL = "https://api.github.com/graphql"

    API_VERSION = "2022-11-28"

    def __init__(
        self,
        token: Optional[str] = None,
        owner: Optional[str] = None,
        repo: Optional[str] = None,
        timeout: int = 30,
        max_retries: int = 4,
    ):
        self.token = token or os.getenv("GITHUB_TOKEN")
        self.owner = owner or os.getenv("GITHUB_OWNER")
        self.repo = repo or os.getenv("GITHUB_REPO")

        if not self.token:
            raise ValueError("GITHUB_TOKEN is missing.")

        if not self.owner or not self.repo:
            raise ValueError(
                "GITHUB_OWNER and GITHUB_REPO must be configured."
            )

        # Keep a consistent instance-level REST base URL.
        self.base_url = self.BASE_URL.rstrip("/")

        self.timeout = timeout
        self.max_retries = max_retries

        self.session = requests.Session()

        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": self.API_VERSION,
            "User-Agent": "Multi-Agent-Bug-Triage-System"
        })

    def _wait_before_retry(
        self,
        response: Optional[requests.Response],
        attempt: int
    ) -> None:
        """Calculate an appropriate retry delay."""

        delay = min(2 ** attempt, 60)

        if response is not None:
            retry_after = response.headers.get("Retry-After")

            if retry_after:
                try:
                    delay = float(retry_after)
                except ValueError:
                    pass

            remaining = response.headers.get(
                "X-RateLimit-Remaining"
            )

            reset = response.headers.get("X-RateLimit-Reset")

            if remaining == "0" and reset:
                try:
                    delay = max(
                        delay,
                        float(reset) - time.time() + 1
                    )
                except ValueError:
                    pass

        logger.warning(
            "GitHub API retry in %.1f seconds.",
            delay
        )

        time.sleep(max(0, delay))

    def _request(
        self,
        method: str,
        url: str,
        params: Optional[dict] = None,
        json: Optional[dict] = None,
    ) -> requests.Response:
        """Execute an HTTP request with retry handling."""

        for attempt in range(self.max_retries + 1):

            try:
                response = self.session.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json,
                    timeout=self.timeout
                )

                if response.status_code in (403, 429):
                    remaining = response.headers.get(
                        "X-RateLimit-Remaining"
                    )

                    message = response.text.lower()

                    retryable = (
                        response.status_code == 429
                        or remaining == "0"
                        or "secondary rate limit" in message
                        or "abuse detection" in message
                    )

                    if retryable and attempt < self.max_retries:
                        self._wait_before_retry(response, attempt)
                        continue

                if response.status_code >= 500:
                    if attempt < self.max_retries:
                        self._wait_before_retry(response, attempt)
                        continue

                if response.status_code >= 400:
                    raise GitHubAPIError(
                        f"GitHub API error "
                        f"{response.status_code}: {response.text[:1000]}"
                    )

                return response

            except requests.RequestException as exc:

                if attempt == self.max_retries:
                    raise GitHubAPIError(
                        f"Network request failed: {exc}"
                    ) from exc

                self._wait_before_retry(None, attempt)

        raise GitHubAPIError("Maximum retries exceeded.")

    def _build_rest_url(self, endpoint: str) -> str:
        """Build a valid REST URL without missing or duplicating slashes."""

        if endpoint.startswith(("https://", "http://")):
            return endpoint

        return f"{self.base_url.rstrip('/')}/{endpoint.lstrip('/')}"

    def get(
        self,
        endpoint: str,
        params: Optional[dict] = None
    ) -> Any:
        """Perform a GitHub REST GET request."""

        url = self._build_rest_url(endpoint)

        response = self._request(
            "GET",
            url,
            params=params
        )

        return response.json()

    def post_graphql(
        self,
        query: str,
        variables: Optional[dict] = None
    ) -> dict:
        """Execute a GitHub GraphQL query."""

        payload = {
            "query": query,
            "variables": variables or {}
        }

        response = self._request(
            "POST",
            self.GRAPHQL_URL,
            json=payload
        )

        result = response.json()

        if result.get("errors"):
            raise GitHubAPIError(
                f"GraphQL errors: {result['errors']}"
            )

        return result.get("data", {})

    def paginate(
        self,
        endpoint: str,
        params: Optional[dict] = None,
        max_pages: Optional[int] = None,
    ) -> list:
        """
        Retrieve all pages from a REST endpoint.

        Uses GitHub's Link response header.
        """

        url = self._build_rest_url(endpoint)

        current_params = dict(params or {})
        current_params.setdefault("per_page", 100)

        results = []
        pages = 0

        while url and (
            max_pages is None or pages < max_pages
        ):

            response = self._request(
                "GET",
                url,
                params=current_params
            )

            data = response.json()

            if not isinstance(data, list):
                raise GitHubAPIError(
                    "Expected a list from paginated endpoint."
                )

            results.extend(data)
            pages += 1

            url = response.links.get(
                "next", {}
            ).get("url")

            # Next-page URLs already contain their query parameters.
            current_params = None

        logger.info(
            "Retrieved %d records across %d pages.",
            len(results),
            pages
        )

        return results

    def get_repository(self) -> dict:
        """Retrieve repository metadata."""

        return self.get(
            f"/repos/{self.owner}/{self.repo}"
        )

    def get_issue(
        self,
        issue_number: int
    ) -> dict:
        """Retrieve one issue."""

        return self.get(
            f"/repos/{self.owner}/{self.repo}"
            f"/issues/{issue_number}"
        )

    def get_issue_comments(
        self,
        issue_number: int
    ) -> list:
        """Retrieve all comments associated with an issue."""

        return self.paginate(
            f"/repos/{self.owner}/{self.repo}"
            f"/issues/{issue_number}/comments"
        )

    def get_issue_events(
        self,
        issue_number: int
    ) -> list:
        """Retrieve issue timeline events."""

        return self.paginate(
            f"/repos/{self.owner}/{self.repo}"
            f"/issues/{issue_number}/events"
        )

    
    def get_pull_request(
        self,
        pr_number: int,
        owner: Optional[str] = None,
        repo: Optional[str] = None,
    ) -> dict:
        """Get pull request details from the specified repository."""

        owner = owner or self.owner
        repo = repo or self.repo

        endpoint = f"/repos/{owner}/{repo}/pulls/{pr_number}"
        return self.get(endpoint)

    
    def get_pull_files(
        self,
        pr_number: int,
        owner: Optional[str] = None,
        repo: Optional[str] = None,
    ) -> list:
        """Get changed files for a pull request."""

        owner = owner or self.owner
        repo = repo or self.repo

        endpoint = f"/repos/{owner}/{repo}/pulls/{pr_number}/files"
        return self.paginate(endpoint)


    def get_pull_commits(
        self,
        pr_number: int
    ) -> list:
        """Retrieve commits associated with a pull request."""

        return self.paginate(
            f"/repos/{self.owner}/{self.repo}"
            f"/pulls/{pr_number}/commits"
        )

    def get_issue_closing_prs(
        self,
        issue_number: int
    ) -> list:
        """
        Find merged PRs that explicitly close an issue.

        Uses GitHub GraphQL closingIssuesReferences.
        """

        query = """
        query($owner: String!, $repo: String!, $number: Int!) {
          repository(owner: $owner, name: $repo) {
            issue(number: $number) {
              number
              timelineItems(
                first: 100
                itemTypes: [CLOSED_EVENT, CROSS_REFERENCED_EVENT]
              ) {
                nodes {
                  __typename

                  ... on ClosedEvent {
                    closer {
                      __typename
                      ... on PullRequest {
                        number
                        state
                        merged
                        url
                      }
                    }
                  }

                  ... on CrossReferencedEvent {
                    source {
                      __typename
                      ... on PullRequest {
                        number
                        state
                        merged
                        url
                        closingIssuesReferences(first: 20) {
                          nodes {
                            number
                          }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
        """

        data = self.post_graphql(
            query,
            {
                "owner": self.owner,
                "repo": self.repo,
                "number": issue_number
            }
        )

        repository = data.get("repository") or {}
        issue = repository.get("issue") or {}

        if not issue:
            return []

        candidates = {}

        timeline = issue.get("timelineItems") or {}

        for event in timeline.get("nodes", []):

            if not event:
                continue

            closer = event.get("closer")

            if closer and closer.get("__typename") == "PullRequest":
                if closer.get("merged"):
                    candidates[closer["number"]] = closer

            source = event.get("source")

            if (
                source
                and source.get("__typename") == "PullRequest"
            ):
                references = (
                    source.get("closingIssuesReferences") or {}
                ).get("nodes", [])

                closes_this_issue = any(
                    item and item.get("number") == issue_number
                    for item in references
                )

                if closes_this_issue and source.get("merged"):
                    candidates[source["number"]] = source

        return list(candidates.values())

    def check_connection(self) -> dict:
        """Verify REST and GraphQL connectivity."""

        repository = self.get_repository()

        graphql_query = """
        query($owner: String!, $repo: String!) {
          repository(owner: $owner, name: $repo) {
            name
            owner {
              login
            }
          }
        }
        """

        graphql_data = self.post_graphql(
            graphql_query,
            {
                "owner": self.owner,
                "repo": self.repo
            }
        )

        graphql_repo = graphql_data.get("repository")

        if not graphql_repo:
            raise GitHubAPIError(
                "GraphQL could not retrieve repository."
            )

        return {
            "rest_api": "connected",
            "graphql_api": "connected",
            "repository": repository["full_name"],
            "stars": repository["stargazers_count"],
            "open_issues": repository["open_issues_count"],
            "default_branch": repository["default_branch"]
        }
