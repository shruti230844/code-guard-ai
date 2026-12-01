from ingestion.github_client import GitHubClient


class GitHubDocumentGenerator:
    """Generate RAG documents from GitHub repository data."""

    def __init__(self, owner, repo):
        self.client = GitHubClient(owner, repo)

    def generate_repository_document(self):
        """Generate one document describing the repository."""

        repo = self.client.repository()

        text = (
            f"Repository: {repo.get('full_name', '')}\n"
            f"Description: {repo.get('description', '')}\n"
            f"Default branch: {repo.get('default_branch', '')}\n"
            f"Visibility: {repo.get('visibility', '')}\n"
            f"Language: {repo.get('language', '')}\n"
            f"Stars: {repo.get('stargazers_count', 0)}\n"
            f"Forks: {repo.get('forks_count', 0)}\n"
            f"Open issues: {repo.get('open_issues_count', 0)}\n"
            f"URL: {repo.get('html_url', '')}"
        )

        return {
            "source_type": "github_repository",
            "repository": repo.get("full_name"),
            "file_path": None,
            "commit_sha": None,
            "author": None,
            "date": None,
            "message": None,
            "github_url": repo.get("html_url"),
            "content": text
        }

    def generate_commit_documents(self):
        """Generate documents from GitHub commits."""

        documents = []

        commits = self.client.commits(limit=30)

        for commit in commits:

            sha = commit.get("sha", "")
            commit_info = commit.get("commit", {})

            author_info = commit_info.get("author") or {}

            author = author_info.get("name", "")
            date = author_info.get("date", "")
            message = commit_info.get("message", "")

            commit_url = commit.get("html_url", "")

            changed_files = []

            try:
                details = self.client.commit(sha)

                for file_info in details.get("files", []):
                    changed_files.append(
                        file_info.get("filename", "")
                    )

            except Exception as error:
                print(
                    f"[WARNING] Could not retrieve files "
                    f"for commit {sha[:8]}: {error}"
                )

            text = (
                f"GitHub commit: {sha}\n"
                f"Author: {author}\n"
                f"Date: {date}\n"
                f"Message: {message}\n"
                f"Changed files: "
                f"{', '.join(changed_files)}\n"
                f"URL: {commit_url}"
            )

            documents.append(
                {
                    "source_type": "github_commit",
                    "repository": (
                        f"{self.client.owner}/{self.client.repo}"
                    ),
                    "file_path": None,
                    "commit_sha": sha,
                    "author": author,
                    "date": date,
                    "message": message,
                    "github_url": commit_url,
                    "content": text
                }
            )

        return documents

    def generate_file_documents(self):
        """
        Generate documents containing the ACTUAL content
        of files in the GitHub repository.
        """

        documents = []

        items = self.client.contents()

        for item in items:

            if item.get("type") != "file":
                continue

            path = item.get("path", "")
            name = item.get("name", "")

            try:
                file_data = self.client.contents(path)

            except Exception as error:
                print(
                    f"[WARNING] Could not retrieve "
                    f"{path}: {error}"
                )
                continue

            actual_content = file_data.get(
                "decoded_content",
                ""
            )

            if not actual_content:
                print(
                    f"[WARNING] No decoded content for {path}"
                )
                continue

            github_url = file_data.get(
                "html_url",
                item.get("html_url", "")
            )

            language = self.detect_language(path)

            text = (
                f"Source type: github_file\n"
                f"Repository: "
                f"{self.client.owner}/{self.client.repo}\n"
                f"File: {path}\n"
                f"Language: {language}\n\n"
                f"{actual_content}"
            )

            documents.append(
                {
                    "source_type": "github_file",
                    "repository": (
                        f"{self.client.owner}/{self.client.repo}"
                    ),
                    "file_path": path,
                    "commit_sha": None,
                    "author": None,
                    "date": None,
                    "message": None,
                    "github_url": github_url,
                    "content": text
                }
            )

        return documents

    def generate_issue_documents(self):
        """Generate documents from GitHub issues."""

        documents = []

        issues = self.client.issues(
            state="all",
            limit=30
        )

        for issue in issues:

            # GitHub's issues endpoint can also return
            # pull requests. Skip those here.
            if "pull_request" in issue:
                continue

            number = issue.get("number")
            title = issue.get("title", "")
            body = issue.get("body") or ""
            state = issue.get("state", "")
            url = issue.get("html_url", "")

            user = issue.get("user") or {}
            author = user.get("login", "")

            created_at = issue.get(
                "created_at",
                ""
            )

            text = (
                f"GitHub issue #{number}\n"
                f"Title: {title}\n"
                f"Author: {author}\n"
                f"State: {state}\n"
                f"Created: {created_at}\n"
                f"URL: {url}\n\n"
                f"Issue description:\n"
                f"{body}"
            )

            documents.append(
                {
                    "source_type": "github_issue",
                    "repository": (
                        f"{self.client.owner}/{self.client.repo}"
                    ),
                    "file_path": None,
                    "commit_sha": None,
                    "author": author,
                    "date": created_at,
                    "message": title,
                    "github_url": url,
                    "issue_number": number,
                    "content": text
                }
            )

        return documents

    def generate_pull_request_documents(self):
        """Generate documents from GitHub pull requests."""

        documents = []

        pull_requests = self.client.pull_requests(
            state="all",
            limit=30
        )

        for pr in pull_requests:

            number = pr.get("number")
            title = pr.get("title", "")
            body = pr.get("body") or ""
            state = pr.get("state", "")

            url = pr.get("html_url", "")

            user = pr.get("user") or {}
            author = user.get("login", "")

            created_at = pr.get(
                "created_at",
                ""
            )

            merged_at = pr.get(
                "merged_at",
                ""
            )

            text = (
                f"GitHub pull request #{number}\n"
                f"Title: {title}\n"
                f"Author: {author}\n"
                f"State: {state}\n"
                f"Created: {created_at}\n"
                f"Merged: {merged_at}\n"
                f"URL: {url}\n\n"
                f"Pull request description:\n"
                f"{body}"
            )

            documents.append(
                {
                    "source_type": "github_pull_request",
                    "repository": (
                        f"{self.client.owner}/{self.client.repo}"
                    ),
                    "file_path": None,
                    "commit_sha": None,
                    "author": author,
                    "date": created_at,
                    "message": title,
                    "github_url": url,
                    "pull_request_number": number,
                    "content": text
                }
            )

        return documents

    def generate_all(self):
        """Generate all GitHub knowledge documents."""

        documents = []

        print("[INFO] Generating repository document...")
        documents.append(
            self.generate_repository_document()
        )

        print("[INFO] Generating commit documents...")
        documents.extend(
            self.generate_commit_documents()
        )

        print("[INFO] Generating GitHub file documents...")
        documents.extend(
            self.generate_file_documents()
        )

        print("[INFO] Generating issue documents...")
        documents.extend(
            self.generate_issue_documents()
        )

        print("[INFO] Generating pull request documents...")
        documents.extend(
            self.generate_pull_request_documents()
        )

        return documents

    @staticmethod
    def detect_language(path):
        """Detect a simple language label from file extension."""

        if path.endswith(".py"):
            return "python"

        if path.endswith(".js"):
            return "javascript"

        if path.endswith(".jsx"):
            return "javascript-react"

        if path.endswith(".ts"):
            return "typescript"

        if path.endswith(".tsx"):
            return "typescript-react"

        if path.endswith(".html"):
            return "html"

        if path.endswith(".css"):
            return "css"

        if path.endswith(".json"):
            return "json"

        if path.endswith(".md"):
            return "markdown"

        if path.endswith(".txt"):
            return "text"

        if path.endswith(".yml") or path.endswith(".yaml"):
            return "yaml"

        if path.endswith(".sql"):
            return "sql"

        return "text"


def main():

    generator = GitHubDocumentGenerator(
        "pallets",
        "itsdangerous"
    )

    print(
        "\n=== GITHUB DOCUMENT GENERATION ===\n"
    )

    documents = generator.generate_all()

    print(
        f"\nGenerated GitHub documents: "
        f"{len(documents)}"
    )

    counts = {}

    for document in documents:

        source_type = document.get(
            "source_type",
            "unknown"
        )

        counts[source_type] = (
            counts.get(source_type, 0) + 1
        )

    print("\nDocument breakdown:")

    for source_type, count in counts.items():

        print(
            f"  {source_type}: {count}"
        )

    print(
        "\n[INFO] GitHub document generation complete."
    )


if __name__ == "__main__":
    main()
