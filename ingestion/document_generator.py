import json
from pathlib import Path

from ingestion.code_parser import CodeParser
from ingestion.git_history import GitHistory
from ingestion.git_repository import GitRepository


class RepositoryDocumentGenerator:
    """Generate structured documents from repository information."""

    def __init__(self, repository_path="."):
        self.repository_path = Path(repository_path).resolve()

        self.repository = GitRepository(
            self.repository_path
        )

        self.history = GitHistory(
            self.repository_path
        )

    def generate_code_documents(self):
        """Generate documents from Python source files."""

        documents = []

        for file_path in self.repository.tracked_files():

            if not file_path.endswith(".py"):
                continue

            full_path = self.repository_path / file_path

            try:
                parser = CodeParser(full_path)
                parsed = parser.parse()
            except Exception as error:
                print(
                    f"Skipping {file_path}: {error}"
                )
                continue

            document = {
                "source_type": "code",
                "repository": str(
                    self.repository_path
                ),
                "file": file_path,
                "language": "python",
                "content": parsed
            }

            documents.append(document)

        return documents

    def generate_commit_documents(self):
        """Generate documents from Git commits."""

        documents = []

        commits = self.repository.commits(
            limit=100
        )

        for commit in commits:

            details = self.history.get_commit_diff(
                commit["sha"]
            )

            documents.append({
                "source_type": "commit",
                "repository": str(
                    self.repository_path
                ),
                "commit_sha": commit["sha"],
                "author": commit["author"],
                "date": commit["date"],
                "message": commit["message"],
                "content": details
            })

        return documents

    def generate_all(self):
        """Generate all repository documents."""

        documents = []

        documents.extend(
            self.generate_code_documents()
        )

        documents.extend(
            self.generate_commit_documents()
        )

        return documents

    def save(self, output_file):
        """Save generated documents as JSON."""

        documents = self.generate_all()

        output_path = Path(output_file)

        output_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        output_path.write_text(
            json.dumps(
                documents,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

        return output_path


def main():

    generator = RepositoryDocumentGenerator(str(Path(__file__).resolve().parent.parent))

    output = generator.save(
        str(Path(__file__).resolve().parent.parent / "data" / "repository_documents.json")
    )

    documents = generator.generate_all()

    print("\n=== REPOSITORY DOCUMENT GENERATOR ===")

    print(
        f"\nDocuments generated: {len(documents)}"
    )

    code_count = sum(
        1
        for document in documents
        if document["source_type"] == "code"
    )

    commit_count = sum(
        1
        for document in documents
        if document["source_type"] == "commit"
    )

    print(f"Code documents: {code_count}")
    print(f"Commit documents: {commit_count}")

    print(f"\nSaved to: {output}")


if __name__ == "__main__":
    main()

