"""Lint comments in the repository's supported source files.

Run from a checkout:
    python3 -m pip install -r .comment-lint/requirements.txt
    python3 .comment-lint/check.py
    python3 -m unittest discover -s .comment-lint

After removing comments, add --tighten to lower the saved budgets.
"""

import argparse
import importlib
import io
import json
from pathlib import Path
import re
import subprocess
import tokenize
from xml.parsers import expat

from tree_sitter import Language, Parser

GRAMMARS = {
    ".sh": [
        "tree_sitter_bash",
        "language"
    ]
}
JAVASCRIPT = {".js", ".cjs", ".mjs", ".jsx", ".ts", ".tsx"}

JS_DIRECTIVES = re.compile(
    rb"^(?:eslint-(?:disable(?:-next-line|-line)?|enable)\b|eslint\b|global\b|"
    rb"@(?:ts-(?:ignore|expect-error|nocheck|check)|jsx(?:ImportSource|Runtime|Frag)?|jest-environment|jest-environment-options)\b|"
    rb"deno-lint-ignore(?:-file)?\b|(?:istanbul|c8|v8) ignore\b|"
    rb"prettier-ignore\b|[#@]\s*source(?:Mapping)?URL=|<reference\s+(?:path|types|lib|no-default-lib)\s*=)"
)
LICENSE = re.compile(rb"^(?:SPDX-License-Identifier:\s*\S|@license\b|Copyright \(c\) .+|MIT License\b|Licensed under the Apache License\b)")


def source_kind(path, source):
    suffix = Path(path).suffix
    if suffix:
        return suffix
    first_line = source.split(b"\n", 1)[0]
    if first_line.startswith(b"#!"):
        if re.search(rb"\b(?:ba|da|z|k)?sh(?:\s|$)", first_line):
            return ".sh"
        if re.search(rb"\bpython[0-9.]*(?:\s|$)", first_line):
            return ".py"
    return ""


def comments(kind, source):
    if kind == ".py":
        for token in tokenize.tokenize(io.BytesIO(source).readline):
            if token.type == tokenize.COMMENT:
                column = len(token.line[:token.start[1]].encode())
                yield token.string.encode(), token.start[0], column
    elif kind == ".svg":
        parser = expat.ParserCreate()
        captured = []
        def capture(value):
            captured.append((b"<!--" + value.encode() + b"-->", parser.CurrentLineNumber, parser.CurrentColumnNumber))
        parser.CommentHandler = capture
        parser.Parse(source, True)
        yield from captured
    elif kind == ".service":
        for number, line in enumerate(source.splitlines(), 1):
            value = line.lstrip()
            if value.startswith((b"#", b";")):
                yield value, number, len(line) - len(value)
    elif kind in GRAMMARS:
        module, factory = GRAMMARS[kind]
        root = Parser(Language(getattr(importlib.import_module(module), factory)())).parse(source).root_node
        pending = [root]
        while pending:
            node = pending.pop()
            if node.type in {"comment", "hash_bang_line"}:
                yield source[node.start_byte:node.end_byte], node.start_point.row + 1, node.start_point.column
            else:
                pending.extend(reversed(node.named_children))


def is_directive(kind, value, line, column):
    if line == 1 and column == 0 and value.startswith(b"#!"):
        return True
    body = value.lstrip(b"/#*<!;- \t\r\n")
    if LICENSE.match(body):
        return True
    if kind in JAVASCRIPT:
        if value.startswith(b"///"):
            reference = value[3:].lstrip()
            if reference.startswith(b"<reference"):
                return bool(JS_DIRECTIVES.match(reference))
        return bool(JS_DIRECTIVES.match(body))
    if kind == ".py":
        return bool(re.match(rb"(?:noqa\b|type:\s*ignore\b|fmt:\s*(?:off|on|skip)\b|pragma:\s*no cover\b)", body)) or (
            line <= 2 and column == 0 and bool(re.search(rb"coding[:=]\s*[-\w.]+", body))
        )
    if kind == ".sh":
        return bool(re.match(rb"shellcheck\s+(?:disable|enable|source|source-path|shell)=", body))
    if kind in {".css", ".html"}:
        return bool(re.match(rb"prettier-ignore(?:-start|-end)?\b|[#@]?\s*sourceMappingURL=", body))
    return False


def measure(path, source):
    kind = source_kind(path, source)
    records = [value for value, line, column in comments(kind, source) if not is_directive(kind, value, line, column)]
    return [len(records), sum(value.count(b"\n") + 1 for value in records)]


def over_budget(actual, budget):
    return any(value > limit for value, limit in zip(actual, budget, strict=True))


def check(root, tighten):
    budget_file = root / ".comment-ratchet.json"
    budgets = json.loads(budget_file.read_text())
    if not isinstance(budgets, dict) or any(
        not isinstance(pair, list) or len(pair) != 2 or any(type(n) is not int or n < 0 for n in pair) for pair in budgets.values()
    ):
        raise ValueError("Each comment budget must be [count, lines].")

    paths = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
    ).decode().split("\0")
    remaining = {}
    errors = []
    for name in sorted(set(paths) - {""}):
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        if path.suffix and path.suffix not in (GRAMMARS.keys() | {".py"}):
            continue
        with path.open("rb") as stream:
            if not path.suffix and stream.read(2) != b"#!":
                continue
            stream.seek(0)
            actual = measure(name, stream.read())
        limit = budgets.get(name, [0, 0])
        if over_budget(actual, limit):
            errors.append(f"{name}: {actual[0]} comments / {actual[1]} lines exceeds {limit[0]} comments / {limit[1]} lines")
        if actual[0]:
            remaining[name] = actual
    if errors:
        print("\n".join(errors))
        return 1
    if tighten:
        budget_file.write_text(json.dumps(remaining, indent=2) + "\n")
    print("Comment ratchet passed.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Check the per-file comment and comment-line budgets.")
    parser.add_argument("--tighten", action="store_true", help="Lower saved budgets to the current counts.")
    args = parser.parse_args()
    return check(Path(__file__).resolve().parents[1], args.tighten)


if __name__ == "__main__":
    raise SystemExit(main())
