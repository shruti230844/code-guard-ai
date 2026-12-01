import ast
from pathlib import Path


class CodeParser:
    """Parse Python source code into structured information."""

    def __init__(self, file_path):
        self.file_path = Path(file_path)

        if not self.file_path.exists():
            raise FileNotFoundError(
                f"File not found: {self.file_path}"
            )

        if self.file_path.suffix != ".py":
            raise ValueError(
                "CodeParser currently supports Python files only."
            )

    def read_source(self):
        """Read the source code."""
        return self.file_path.read_text(
            encoding="utf-8"
        )

    def parse(self):
        """Parse the Python source code."""

        source = self.read_source()
        tree = ast.parse(source)

        result = {
            "file": str(self.file_path),
            "language": "python",
            "imports": [],
            "classes": [],
            "functions": [],
        }

        for node in ast.walk(tree):

            if isinstance(node, ast.Import):
                for name in node.names:
                    result["imports"].append(name.name)

            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""

                for name in node.names:
                    result["imports"].append(
                        f"{module}.{name.name}"
                    )

            elif isinstance(node, ast.ClassDef):

                methods = []

                for child in node.body:
                    if isinstance(
                        child,
                        (ast.FunctionDef, ast.AsyncFunctionDef)
                    ):
                        methods.append({
                            "name": child.name,
                            "line": child.lineno,
                            "end_line": getattr(
                                child,
                                "end_lineno",
                                child.lineno
                            )
                        })

                result["classes"].append({
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(
                        node,
                        "end_lineno",
                        node.lineno
                    ),
                    "methods": methods
                })

            elif isinstance(
                node,
                (ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                result["functions"].append({
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(
                        node,
                        "end_lineno",
                        node.lineno
                    )
                })

        return result


def print_report(result):
    """Display a readable code intelligence report."""

    print("\n=== CODE INTELLIGENCE ===\n")

    print(f"File: {result['file']}")
    print(f"Language: {result['language']}")

    print("\nImports:")

    for item in result["imports"]:
        print(f"  - {item}")

    print("\nClasses:")

    for class_info in result["classes"]:

        print(
            f"  - {class_info['name']} "
            f"(lines {class_info['line']}-"
            f"{class_info['end_line']})"
        )

        for method in class_info["methods"]:
            print(
                f"      └── {method['name']} "
                f"(lines {method['line']}-"
                f"{method['end_line']})"
            )

    print("\nFunctions:")

    for function in result["functions"]:

        print(
            f"  - {function['name']} "
            f"(lines {function['line']}-"
            f"{function['end_line']})"
        )


def main():
    """Test the parser against our repository scanner."""

    parser = CodeParser(
        "ingestion/git_repository.py"
    )

    result = parser.parse()

    print_report(result)


if __name__ == "__main__":
    main()
