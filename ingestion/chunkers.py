"""v2 chunkers: function/class-level code chunks with line ranges, heading-based docs,
line windows for other text files, and per-file commit diff chunks."""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".idea", ".vscode", "data"}
SKIP_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock"}
MAX_FILE_BYTES = 200_000

LANGUAGES = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".java": "java", ".kt": "kotlin", ".go": "go", ".rb": "ruby", ".php": "php", ".cs": "csharp",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".rs": "rust", ".sh": "shell", ".sql": "sql",
    ".html": "html", ".css": "css",
}
DOC_EXT = {".md", ".rst", ".txt"}
CONFIG_EXT = {".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".env.example"}
CONFIG_NAMES = {"Dockerfile", "Containerfile", "Makefile", "requirements.txt", ".env.example", "compose.yaml"}


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:10]


def should_index(path: str, size: int | None = None) -> bool:
    parts = PurePosixPath(path).parts
    if any(p in SKIP_DIRS for p in parts[:-1]) or parts[-1] in SKIP_FILES:
        return False
    if size is not None and size > MAX_FILE_BYTES:
        return False
    name = parts[-1]
    suffix = PurePosixPath(name).suffix.lower()
    return suffix in LANGUAGES or suffix in DOC_EXT or suffix in CONFIG_EXT or name in CONFIG_NAMES


def classify_file(path: str) -> tuple[str, str]:
    """Return (source_type, language)."""
    name = PurePosixPath(path).name
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in DOC_EXT:
        return "doc", "markdown" if suffix == ".md" else "text"
    if suffix in CONFIG_EXT or name in CONFIG_NAMES:
        return "config", suffix.lstrip(".") or name.lower()
    return "code", LANGUAGES.get(suffix, "text")


def _make(path: str, text: str, start: int, end: int, base: dict[str, Any], symbol: str | None = None) -> Chunk:
    header = f"File: {path} (lines {start}-{end})" + (f"\nSymbol: {symbol}" if symbol else "")
    body = f"{header}\n{text}"
    meta = {**base, "file_path": path, "start_line": start, "end_line": end}
    if symbol:
        meta["symbol"] = symbol
    return Chunk(id=f"file:{path}:{start}-{end}:{_digest(body)}", text=body, metadata=meta)


def _python_chunks(path: str, source: str, base: dict[str, Any], max_lines: int = 120) -> list[Chunk]:
    tree = ast.parse(source)
    lines = source.splitlines()
    chunks: list[Chunk] = []
    covered: set[int] = set()

    def emit(node: ast.AST, symbol: str) -> None:
        start = getattr(node, "lineno", 1)
        decorators = getattr(node, "decorator_list", [])
        if decorators:
            start = min(start, min(d.lineno for d in decorators))
        end = getattr(node, "end_lineno", start)
        chunks.append(_make(path, "\n".join(lines[start - 1 : end]), start, end, base, symbol))
        covered.update(range(start, end + 1))

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            emit(node, node.name)
        elif isinstance(node, ast.ClassDef):
            size = (node.end_lineno or node.lineno) - node.lineno + 1
            methods = [n for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
            if size > max_lines and methods:
                header_end = methods[0].lineno - 1
                chunks.append(_make(path, "\n".join(lines[node.lineno - 1 : header_end]), node.lineno, header_end, base, node.name))
                covered.update(range(node.lineno, header_end + 1))
                for method in methods:
                    emit(method, f"{node.name}.{method.name}")
            else:
                emit(node, node.name)

    # module-level code (imports, constants, scripts) as windows over uncovered lines
    remaining = [i for i in range(1, len(lines) + 1) if i not in covered and lines[i - 1].strip()]
    if remaining:
        start = remaining[0]
        previous = start
        for line_no in remaining[1:] + [None]:
            if line_no is None or line_no - previous > 3 or line_no - start >= 60:
                text = "\n".join(lines[start - 1 : previous])
                chunks.append(_make(path, text, start, previous, base, "<module>"))
                if line_no is not None:
                    start = line_no
            if line_no is not None:
                previous = line_no
    return chunks


def _markdown_chunks(path: str, source: str, base: dict[str, Any]) -> list[Chunk]:
    lines = source.splitlines()
    heads = [i for i, line in enumerate(lines) if re.match(r"^#{1,4}\s", line)] or [0]
    if heads[0] != 0:
        heads.insert(0, 0)
    chunks = []
    for n, start in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        text = "\n".join(lines[start:end]).strip()
        if not text:
            continue
        title = lines[start].lstrip("# ").strip() if lines[start].startswith("#") else None
        # long sections → windows
        for w in range(start, end, 80):
            w_end = min(end, w + 80)
            piece = "\n".join(lines[w:w_end]).strip()
            if piece:
                chunks.append(_make(path, piece, w + 1, w_end, base, title))
    return chunks


def _window_chunks(path: str, source: str, base: dict[str, Any], size: int = 60, overlap: int = 10) -> list[Chunk]:
    lines = source.splitlines()
    chunks = []
    start = 0
    while start < len(lines):
        end = min(len(lines), start + size)
        text = "\n".join(lines[start:end])
        if text.strip():
            chunks.append(_make(path, text, start + 1, end, base))
        if end == len(lines):
            break
        start = end - overlap
    return chunks


def chunk_file(path: str, source: str, repository: str, commit_sha: str) -> list[Chunk]:
    source_type, language = classify_file(path)
    base = {"source_type": source_type, "language": language, "repository": repository, "commit_sha": commit_sha}
    if language == "python":
        try:
            return _python_chunks(path, source, base)
        except SyntaxError:
            return _window_chunks(path, source, base)
    if language == "markdown":
        return _markdown_chunks(path, source, base)
    return _window_chunks(path, source, base)


def commit_chunks(
    repository: str,
    sha: str,
    author: str,
    date: str,
    message: str,
    file_diffs: list[tuple[str, str]],
    max_files: int = 10,
    max_diff_chars: int = 3000,
) -> list[Chunk]:
    """One chunk per changed file (message + that file's diff) so 'why did X change' finds it."""
    title = message.strip().splitlines()[0][:300] if message.strip() else ""
    base = {
        "source_type": "commit",
        "repository": repository,
        "commit_sha": sha,
        "author": author,
        "date": date,
        "message": title,
        "files": ", ".join(p for p, _ in file_diffs)[:500],
    }
    header = f"Commit {sha}\nAuthor: {author}\nDate: {date}\nMessage:\n{message.strip()[:1500]}"
    chunks = []
    for path, diff in file_diffs[:max_files]:
        diff = diff if len(diff) <= max_diff_chars else diff[:max_diff_chars] + "\n… (diff truncated)"
        text = f"{header}\n\nFile changed: {path}\n{diff}"
        chunks.append(Chunk(id=f"commit:{sha}:{_digest(path)}", text=text, metadata={**base, "file_path": path}))
    if not file_diffs or len(file_diffs) > max_files:
        listing = "\n".join(p for p, _ in file_diffs)
        chunks.append(
            Chunk(id=f"commit:{sha}:summary", text=f"{header}\n\nFiles changed ({len(file_diffs)}):\n{listing}", metadata=base)
        )
    return chunks
