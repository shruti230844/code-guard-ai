import json
import subprocess
import sys
from pathlib import Path


class GitRepository:
    """Read repository structure and Git history."""

    def __init__(self, path="."):
        self.path = Path(path).resolve()

        if not (self.path / ".git").exists():
            raise ValueError(f"Not a Git repository: {self.path}")

    def run_git(self, *args):
        """Run a Git command and return its output."""
        result = subprocess.run(
            ["git", "-C", str(self.path), *args],
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout.strip()

    def repository_root(self):
        """Return the repository root."""
        return self.run_git("rev-parse", "--show-toplevel")

    def current_branch(self):
        """Return the current branch."""
        return self.run_git("branch", "--show-current")

    def tracked_files(self):
        """Return all files tracked by Git."""
        output = self.run_git("ls-files")

        if not output:
            return []

        return output.splitlines()

    def commits(self, limit=50):
        """Return recent commits."""
        format_string = "%H%x1f%an%x1f%aI%x1f%s"

        output = self.run_git(
            "log",
            f"-{limit}",
            f"--format={format_string}"
        )

        if not output:
            return []

        commits = []

        for line in output.splitlines():
            parts = line.split("\x1f")

            if len(parts) == 4:
                sha, author, date, message = parts

                commits.append({
                    "sha": sha,
                    "author": author,
                    "date": date,
                    "message": message
                })

        return commits

    def commit_details(self, sha):
        """Return detailed information about a commit."""

        format_string = (
            "commit:%H%n"
            "author:%an%n"
            "email:%ae%n"
            "date:%aI%n"
            "message:%s%n"
        )

        metadata = self.run_git(
            "show",
            "--no-patch",
            f"--format={format_string}",
            sha
        )

        files_output = self.run_git(
            "show",
            "--format=",
            "--name-only",
            sha
        )

        files = [
            line.strip()
            for line in files_output.splitlines()
            if line.strip()
        ]

        return {
            "sha": sha,
            "metadata": metadata,
            "files_changed": files
        }

    def file_history(self, file_path, limit=20):
        """Return commit history for a specific file."""

        output = self.run_git(
            "log",
            f"-{limit}",
            "--follow",
            "--format=%H%x1f%an%x1f%aI%x1f%s",
            "--",
            file_path
        )

        if not output:
            return []

        history = []

        for line in output.splitlines():
            parts = line.split("\x1f")

            if len(parts) == 4:
                sha, author, date, message = parts

                history.append({
                    "sha": sha,
                    "author": author,
                    "date": date,
                    "message": message,
                    "file": file_path
                })

        return history

    def summary(self):
        """Return a complete repository summary."""

        return {
            "repository": self.repository_root(),
            "branch": self.current_branch(),
            "tracked_file_count": len(self.tracked_files()),
            "tracked_files": self.tracked_files(),
            "commit_count": len(self.commits()),
            "commits": self.commits()
        }


def main():
    """Command-line interface."""

    repository_path = sys.argv[1] if len(sys.argv) > 1 else "."

    try:
        repository = GitRepository(repository_path)

        print("\n=== REPOSITORY INTELLIGENCE ===\n")

        print("Repository:")
        print(repository.repository_root())

        print("\nBranch:")
        print(repository.current_branch())

        files = repository.tracked_files()

        print(f"\nTracked files: {len(files)}")

        for file in files:
            print(f"  - {file}")

        commits = repository.commits()

        print(f"\nCommits found: {len(commits)}")

        for commit in commits:
            print(
                f"  {commit['sha'][:8]} | "
                f"{commit['date']} | "
                f"{commit['message']}"
            )

        print("\n=== JSON SUMMARY ===")

        print(
            json.dumps(
                repository.summary(),
                indent=2
            )
        )

    except Exception as error:
        print(f"ERROR: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
