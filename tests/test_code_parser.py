from ingestion.code_parser import CodeParser


def test_parser_extracts_python_structure(tmp_path):
    source_file = tmp_path / "sample.py"
    source_file.write_text(
        """import os
from pathlib import Path

class Greeter:
    def greet(self, name):
        return f"Hello {name}"

def helper(value):
    return value
""",
        encoding="utf-8",
    )

    result = CodeParser(str(source_file)).parse()

    assert result["language"] == "python"
    assert "os" in result["imports"]
    assert "pathlib.Path" in result["imports"]

    greeter = next(
        item for item in result["classes"]
        if item["name"] == "Greeter"
    )
    assert any(
        method["name"] == "greet"
        for method in greeter["methods"]
    )

    assert any(
        function["name"] == "helper"
        for function in result["functions"]
    )
    assert greeter["line"] == 4
    assert greeter["end_line"] >= greeter["line"]
