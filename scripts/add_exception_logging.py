"""Safely add logging to silent ``except Exception`` handlers using AST.

Only writes a file if the resulting source still parses cleanly.
"""
import ast
from collections import defaultdict
from pathlib import Path


def process(path: Path) -> int:
    src = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return 0

    lines = src.split("\n")
    has_logging = has_sys = False
    future_end = 0
    import_end = 0

    for node in tree.body:
        if isinstance(node, ast.Import):
            import_end = max(import_end, node.end_lineno or node.lineno)
            for a in node.names:
                if a.name == "logging":
                    has_logging = True
                if a.name == "sys":
                    has_sys = True
        elif isinstance(node, ast.ImportFrom):
            import_end = max(import_end, node.end_lineno or node.lineno)
            if node.module == "__future__":
                future_end = max(future_end, node.end_lineno or node.lineno)

    base = future_end
    if base == 0 and tree.body and isinstance(tree.body[0], ast.Expr) \
            and isinstance(getattr(tree.body[0], "value", None), ast.Constant) \
            and isinstance(tree.body[0].value.value, str):
        base = tree.body[0].end_lineno or tree.body[0].lineno

    first_def_line = None
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            candidate = node.lineno
            if node.decorator_list:
                candidate = min([candidate] + [d.lineno for d in node.decorator_list])
            first_def_line = candidate
            break

    LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}
    inserts = []  # (insert_before_1based_line, text)

    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if not (isinstance(node.type, ast.Name) and node.type.id == "Exception"):
            continue

        has_log = False
        for stmt in node.body:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) \
                        and sub.func.attr in LOG_METHODS:
                    has_log = True
                    break
            if has_log:
                break
        if has_log:
            continue

        first_body = node.body[0]
        if first_body.lineno == node.lineno:  # one-line `except Exception: ...`
            continue

        raw = lines[first_body.lineno - 1]
        indent = raw[: len(raw) - len(raw.lstrip())]
        log_text = (
            f'{indent}_log.debug("suppressed exception at %s:%d: %s", '
            f'__name__, {node.lineno}, sys.exc_info()[1])'
        )
        inserts.append((first_body.lineno, log_text))

    count = len(inserts)
    if count == 0:
        return 0

    if not has_logging:
        inserts.append((base + 1, "import logging"))
    if not has_sys:
        inserts.append((base + 1, "import sys"))

    if first_def_line is not None:
        inserts.append((first_def_line, ""))
        inserts.append((first_def_line, "_log = logging.getLogger(__name__)"))
    else:
        after_imports = max(import_end, base) + 1
        inserts.append((after_imports, ""))
        inserts.append((after_imports, "_log = logging.getLogger(__name__)"))

    by_line = defaultdict(list)
    for ln, text in inserts:
        by_line[ln].append(text)

    for ln in sorted(by_line, reverse=True):
        for text in reversed(by_line[ln]):
            lines.insert(ln - 1, text)

    new_src = "\n".join(lines)
    try:
        ast.parse(new_src)
    except SyntaxError as exc:
        print(f"  SKIP {path}: validation failed: {exc}")
        return 0

    path.write_text(new_src, encoding="utf-8")
    return count


total = 0
for py in sorted(Path("runtime").rglob("*.py")):
    n = process(py)
    if n:
        total += n
        print(f"  {py}: +{n}")
print(f"\nTotal blind handlers now logged: {total}")
