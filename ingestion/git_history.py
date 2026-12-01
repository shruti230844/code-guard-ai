import subprocess
from pathlib import Path


class GitHistory:
    """Extract detailed Git history and diffs."""

    def __init__(self, repository_path="."):
        self.repository_path = Path(repository_path).resolve()

        if not (self.repository_path / ".git").exists():
            raise ValueError(
                f"Not a Git repository: {self.repository_path}"
            )

    def run_git(self, *args):
        """Run a Git command."""
        result = subprocess.run(
            ["git", "-C", str(self.repository_path), *args],
            capture_output=True,
            text=True,
            check=True
        )

        return result.stdout

    def get_commit_diff(self, commit_sha):
        """Return the complete diff for a commit."""

        return self.run_git(
            "show",
            "--format=fuller",
            "--stat",
            "--patch",
            commit_sha
        )

    def get_commit_stat(self, commit_sha):
        """Return only the file-change statistics."""

        return self.run_git(
            "show",
            "--format=",
            "--stat",
            commit_sha
        )

    def get_changed_files(self, commit_sha):
        """Return files changed by a commit."""

        output = self.run_git(
            "show",
            "--format=",
            "--name-only",
            commit_sha
        )

        return [
            line.strip()
            for line in output.splitlines()
            if line.strip()
        ]

    def get_file_diff(self, commit_sha, file_path):
        """Return the diff for one file in a commit."""

        return self.run_git(
            "show",
            "--format=",
            "--patch",
            commit_sha,
            "--",
            file_path
        )


def main():
    repository = GitHistory(".")

    # Get the latest commit
    latest_commit = repository.run_git(
        "rev-parse",
        "HEAD"
    ).strip()

    print("\n=== GIT DIFF INTELLIGENCE ===\n")

    print("Commit:")
    print(latest_commit)

    print("\nChanged files:")

    for file in repository.get_changed_files(latest_commit):
        print(f"  - {file}")

    print("\n=== COMMIT STATISTICS ===")

    print(repository.get_commit_stat(latest_commit))

    print("\n=== COMMIT DIFF ===")

    print(repository.get_commit_diff(latest_commit))


if __name__ == "__main__":
    main()
