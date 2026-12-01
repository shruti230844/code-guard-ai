import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request


class GitHubClient:
    """Read public repository information from GitHub."""

    API_BASE = "https://api.github.com"

    def __init__(self, owner, repo, token=None):
        self.owner = owner
        self.repo = repo
        self.token = token or os.getenv("GITHUB_TOKEN")

    def request(self, endpoint, params=None):
        """Make a GET request to the GitHub REST API."""

        url = f"{self.API_BASE}{endpoint}"

        if params:
            url += "?" + urllib.parse.urlencode(params)

        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "repository-history-assistant",
        }

        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        request = urllib.request.Request(
            url,
            headers=headers,
            method="GET",
        )

        try:
            with urllib.request.urlopen(
                request,
                timeout=20,
            ) as response:
                return json.loads(
                    response.read().decode("utf-8")
                )

        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise RuntimeError(
                    "GitHub authentication failed. "
                    "Check that GITHUB_TOKEN is valid."
                ) from error

            if error.code == 403:
                raise RuntimeError(
                    "GitHub API access was denied or rate-limited. "
                    "Set GITHUB_TOKEN and try again."
                ) from error

            if error.code == 404:
                raise RuntimeError(
                    f"GitHub repository not found: "
                    f"{self.owner}/{self.repo}"
                ) from error

            raise RuntimeError(
                f"GitHub API request failed with HTTP {error.code}."
            ) from error

        except urllib.error.URLError as error:
            raise RuntimeError(
                f"Unable to connect to GitHub API: {error.reason}"
            ) from error

    def repository(self):
        return self.request(
            f"/repos/{self.owner}/{self.repo}"
        )

    def commits(self, limit=30):
        return self.request(
            f"/repos/{self.owner}/{self.repo}/commits",
            {"per_page": limit},
        )

    def commit(self, sha):
        return self.request(
            f"/repos/{self.owner}/{self.repo}/commits/{sha}"
        )

    def pull_requests(self, state="all", limit=30):
        return self.request(
            f"/repos/{self.owner}/{self.repo}/pulls",
            {
                "state": state,
                "per_page": limit,
            },
        )

    def issues(self, state="all", limit=30):
        return self.request(
            f"/repos/{self.owner}/{self.repo}/issues",
            {
                "state": state,
                "per_page": limit,
            },
        )

    def contents(self, path=""):
        """Get repository files or directory contents."""

        encoded_path = urllib.parse.quote(
            path,
            safe="/",
        )

        result = self.request(
            f"/repos/{self.owner}/{self.repo}/contents/{encoded_path}"
        )

        if (
            isinstance(result, dict)
            and result.get("type") == "file"
        ):
            content = result.get("content", "")

            if content:
                result["decoded_content"] = (
                    base64.b64decode(content)
                    .decode(
                        "utf-8",
                        errors="replace",
                    )
                )

        return result


def main():
    client = GitHubClient(
        "pallets",
        "itsdangerous",
    )

    repository = client.repository()

    print("Repository:", repository["full_name"])
    print("Default branch:", repository["default_branch"])

    commits = client.commits()
    print("Commits returned:", len(commits))

    pull_requests = client.pull_requests()
    print("Pull requests returned:", len(pull_requests))

    issues = client.issues()

    real_issues = [
        issue
        for issue in issues
        if "pull_request" not in issue
    ]

    print("Issues returned:", len(real_issues))

    files = client.contents()

    print("Repository root:")
    for item in files:
        print(
            f"  - {item['type']}: {item['name']}"
        )


if __name__ == "__main__":
    main()
