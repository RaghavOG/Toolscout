"""Find @tool functions by reading source code. Nothing is imported or run."""

import ast
import hashlib
from pathlib import Path

SKIP = {".venv", "venv", ".git", "__pycache__", "node_modules", ".toolscout", "tests", "build", "dist"}
TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "list": "array", "dict": "object"}


class ScanError(Exception):
    pass


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def scan(root: Path) -> tuple[dict, list[str]]:
    """Return tools by id, plus a list of problems."""
    tools: dict = {}
    problems: list[str] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if SKIP & set(relative.parts):
            continue
        data = path.read_bytes()
        try:
            tree = ast.parse(data)
        except (SyntaxError, ValueError) as error:
            problems.append(f"{relative.as_posix()}: cannot parse ({error})")
            continue
        names = _tool_names(tree)
        if not names:
            continue
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            marker = _marker(node, names)
            if marker is None:
                continue
            tool_id = f"{'.'.join(relative.with_suffix('').parts)}:{node.name}"
            try:
                schema = _schema(node)
            except ScanError as error:
                problems.append(f"{tool_id}: {error}")
                continue
            tools[tool_id] = {
                "file": relative.as_posix(),
                "function": node.name,
                "description": ast.get_docstring(node) or "",
                "parameters": schema,
                "writes": marker["writes"],
                # Any edit to the file sends the tool back to review.
                "hash": file_hash(data),
            }
    return tools, problems


def _tool_names(tree: ast.Module) -> set[str]:
    """Local names that refer to toolscout.tool."""
    return {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "toolscout"
        for alias in node.names
        if alias.name == "tool"
    }


def _marker(node, names: set[str]) -> dict | None:
    for decorator in node.decorator_list:
        call = decorator if isinstance(decorator, ast.Call) else None
        target = call.func if call else decorator
        if isinstance(target, ast.Name) and target.id in names:
            writes = False
            for keyword in call.keywords if call else []:
                if keyword.arg == "writes":
                    # Anything other than a literal False counts as a write.
                    writes = not (isinstance(keyword.value, ast.Constant) and keyword.value.value is False)
            return {"writes": writes}
    return None


def _schema(node) -> dict:
    args = node.args
    if args.posonlyargs or args.vararg or args.kwarg:
        raise ScanError("positional-only, *args and **kwargs are not supported")
    required_count = len(args.args) - len(args.defaults)
    parameters = [(arg, index < required_count) for index, arg in enumerate(args.args)]
    parameters += [(arg, default is None) for arg, default in zip(args.kwonlyargs, args.kw_defaults)]

    properties, required = {}, []
    for arg, is_required in parameters:
        properties[arg.arg] = _json_type(arg.annotation, arg.arg)
        if is_required:
            required.append(arg.arg)
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def _json_type(annotation, name: str) -> dict:
    if annotation is None:
        raise ScanError(f"parameter '{name}' needs a type hint")
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        sides = [annotation.left, annotation.right]
        others = [s for s in sides if not (isinstance(s, ast.Constant) and s.value is None)]
        if len(others) == 1:
            inner = _json_type(others[0], name)
            return {"type": [inner["type"], "null"]}
    base = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    if isinstance(base, ast.Name) and base.id in TYPES:
        return {"type": TYPES[base.id]}
    raise ScanError(f"parameter '{name}' has an unsupported type")
