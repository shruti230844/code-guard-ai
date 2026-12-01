import argparse
import json
from pathlib import Path

from ingestion.document_generator import RepositoryDocumentGenerator
from ingestion.github_document_generator import GitHubDocumentGenerator

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
LOCAL_DOCUMENTS = DATA_DIR / "repository_documents.json"
GITHUB_DOCUMENTS = DATA_DIR / "github_documents.json"
COMBINED_DOCUMENTS = DATA_DIR / "all_documents.json"


DEFAULT_OWNER = "pallets"
DEFAULT_REPO = "itsdangerous"


def load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


def save_json(path, documents):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(
            documents,
            file,
            indent=2,
            ensure_ascii=False
        )


def build_knowledge_base(
    owner=DEFAULT_OWNER,
    repo=DEFAULT_REPO
):
    print("\n=== BUILDING KNOWLEDGE BASE ===\n")

    print(
        f"Selected GitHub repository: "
        f"{owner}/{repo}"
    )

    # ---------------------------------------------------------
    # Generate local repository documents
    # ---------------------------------------------------------

    local_generator = RepositoryDocumentGenerator()

    local_documents = local_generator.generate_all()

    save_json(
        LOCAL_DOCUMENTS,
        local_documents
    )

    print(
        f"Local documents: "
        f"{len(local_documents)}"
    )

    # ---------------------------------------------------------
    # Generate GitHub repository documents
    # ---------------------------------------------------------

    github_generator = GitHubDocumentGenerator(
        owner,
        repo
    )

    github_documents = github_generator.generate_all()

    save_json(
        GITHUB_DOCUMENTS,
        github_documents
    )

    print(
        f"GitHub documents: "
        f"{len(github_documents)}"
    )

    # ---------------------------------------------------------
    # Merge both sources
    # ---------------------------------------------------------

    all_documents = (
        local_documents +
        github_documents
    )

    save_json(
        COMBINED_DOCUMENTS,
        all_documents
    )

    print(
        f"\nCombined documents: "
        f"{len(all_documents)}"
    )

    print(
        f"Saved to: "
        f"{COMBINED_DOCUMENTS}"
    )

    # ---------------------------------------------------------
    # Document distribution
    # ---------------------------------------------------------

    print("\nDocument distribution:")

    source_counts = {}

    for document in all_documents:

        source_type = document.get(
            "source_type",
            "unknown"
        )

        source_counts[source_type] = (
            source_counts.get(source_type, 0) + 1
        )

    for source_type, count in sorted(
        source_counts.items()
    ):
        print(
            f"  {source_type}: {count}"
        )

    return all_documents


def parse_arguments():

    parser = argparse.ArgumentParser(
        description=(
            "Build the repository knowledge base "
            "from a local repository and a GitHub repository."
        )
    )

    parser.add_argument(
        "--owner",
        default=DEFAULT_OWNER,
        help=(
            "GitHub repository owner "
            f"(default: {DEFAULT_OWNER})"
        )
    )

    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=(
            "GitHub repository name "
            f"(default: {DEFAULT_REPO})"
        )
    )

    return parser.parse_args()


if __name__ == "__main__":

    args = parse_arguments()

    build_knowledge_base(
        owner=args.owner,
        repo=args.repo
    )
