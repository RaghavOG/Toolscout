"""Find @tool functions by reading source code. Nothing is imported or run."""

import ast
import hashlib
from pathlib import Path

SKIP = {".venv", "venv", ".git", "__pycache__", "node_modules", ".toolscout", "tests", "build", "dist"}
TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean", "list": "array", "dict": "object"}


class ScanError(Exception):
    pass


def code_hash(data: bytes) -> str:
    """Hash what the code does: comments, layout and tool descriptions are ignored."""
    tree = ast.parse(data)
    names = _tool_names(tree)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _marker(node, names):
            if ast.get_docstring(node) is not None:
                node.body = node.body[1:]
    return hashlib.sha256(ast.dump(tree).encode()).hexdigest()


def excluded(relative: Path, exclude) -> bool:
    """A folder name, or a path from the project root such as "app/legacy"."""
    path = relative.as_posix()
    return bool(SKIP & set(relative.parts)) or any(
        item in relative.parts or path == item or path.startswith(item.rstrip("/") + "/") for item in exclude)


def scan(root: Path, exclude=()) -> tuple[dict, dict]:
    """Return tools by id, plus problems keyed by file path or tool id."""
    tools: dict = {}
    problems: dict = {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if excluded(relative, exclude):
            continue
        name = relative.as_posix()
        try:
            data = path.read_bytes()
            tree = ast.parse(data)
        except (OSError, SyntaxError, ValueError) as error:
            problems[name] = f"cannot read or parse ({error})"
            continue
        names = _tool_names(tree)
        caller_names = _imported_as(tree, "Caller")
        if not names:
            continue
        functions = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        marked = [(n, m) for n in functions if (m := _marker(n, names)) is not None]
        if not marked:
            continue
        try:
            dependencies = _dependencies(root, path)
        except (OSError, SyntaxError, ValueError) as error:
            problems[name] = f"a file it imports cannot be parsed ({error})"
            continue
        for node, marker in marked:
            tool_id = f"{'.'.join(relative.with_suffix('').parts)}:{node.name}"
            try:
                if "error" in marker:
                    raise ScanError(marker["error"])
                schema, caller = _schema(node, caller_names)
            except ScanError as error:
                problems[tool_id] = str(error)
                continue
            tools[tool_id] = {
                "file": name,
                "function": node.name,
                "description": ast.get_docstring(node) or "",
                "parameters": schema,
                "writes": marker["writes"],
                "hash": code_hash(data),
                "dependencies": dependencies,
            }
            # Added only when used, so lists written by earlier versions do not all read as changed.
            for setting in ("roles", "dangerous", "examples"):
                if marker[setting]:
                    tools[tool_id][setting] = marker[setting]
            if caller:
                tools[tool_id]["caller"] = caller
    return tools, problems


def _dependencies(root: Path, start: Path) -> dict:
    """Hashes of the project files this file imports, directly or indirectly."""
    seen: dict = {}
    queue = [start]
    while queue:
        path = queue.pop()
        for found in _imported_files(root, path):
            key = found.relative_to(root).as_posix()
            if found != start and key not in seen:
                seen[key] = code_hash(found.read_bytes())
                queue.append(found)
    return dict(sorted(seen.items()))


def _imported_files(root: Path, path: Path):
    modules: list[list[str]] = []
    package = list(path.relative_to(root).parts[:-1])
    for node in ast.walk(ast.parse(path.read_bytes())):
        if isinstance(node, ast.Import):
            modules += [alias.name.split(".") for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            base = base + (node.module.split(".") if node.module else [])
            modules.append(base)
            modules += [base + [alias.name] for alias in node.names]
    for parts in modules:
        for end in range(1, len(parts) + 1):
            target = root.joinpath(*parts[:end])
            for candidate in (target.parent / f"{target.name}.py", target / "__init__.py"):
                if candidate.is_file() and not SKIP & set(candidate.relative_to(root).parts):
                    yield candidate


def _tool_names(tree: ast.Module) -> set[str]:
    """Local names that refer to toolscout.tool."""
    return _imported_as(tree, "tool")


def _imported_as(tree: ast.Module, name: str) -> set[str]:
    """Local names given to `from toolscout import <name>`."""
    return {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "toolscout"
        for alias in node.names
        if alias.name == name
    }


def _marker(node, names: set[str]) -> dict | None:
    """What @tool says about a function, or {"error": ...} if it cannot be trusted."""
    found = []
    for decorator in node.decorator_list:
        call = decorator if isinstance(decorator, ast.Call) else None
        target = call.func if call else decorator
        if isinstance(target, ast.Name) and target.id in names:
            found.append(call)
    if not found:
        return None
    if len(found) > 1:
        return {"error": "use @tool only once on a function"}
    marker = {"writes": False, "roles": [], "dangerous": False, "examples": []}
    if call := found[0]:
        # A misspelt or hidden setting must not leave a tool open to everyone.
        if call.args or any(keyword.arg not in marker for keyword in call.keywords):
            return {"error": "@tool takes only writes=, roles=, dangerous= and examples=, written out by name"}
        for keyword in call.keywords:
            value = keyword.value
            if keyword.arg in ("writes", "dangerous"):
                # Anything other than a literal False counts as yes.
                marker[keyword.arg] = not (isinstance(value, ast.Constant) and value.value is False)
                continue
            items = value.elts if isinstance(value, (ast.List, ast.Tuple)) else []
            if not items or not all(isinstance(i, ast.Constant) and isinstance(i.value, str) and i.value.strip()
                                    for i in items):
                return {"error": f'{keyword.arg} must be written as a list of text, for example '
                                 f'{keyword.arg}=["{"admin" if keyword.arg == "roles" else "refund my last order"}"]'}
            texts = [item.value.strip() for item in items]
            marker[keyword.arg] = sorted(set(texts)) if keyword.arg == "roles" else list(dict.fromkeys(texts))[:20]
    return marker


def _schema(node, caller_names: set[str]) -> tuple[dict, str]:
    """Return (what the agent may send, name of the parameter ToolScout fills in or "")."""
    args = node.args
    if args.posonlyargs or args.vararg or args.kwarg:
        raise ScanError("positional-only, *args and **kwargs are not supported")
    required_count = len(args.args) - len(args.defaults)
    parameters = [(arg, index < required_count) for index, arg in enumerate(args.args)]
    parameters += [(arg, default is None) for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)]

    properties, required, callers = {}, [], []
    for arg, is_required in parameters:
        if isinstance(arg.annotation, ast.Name) and arg.annotation.id in caller_names:
            callers.append(arg.arg)
            continue
        properties[arg.arg] = _json_type(arg.annotation, arg.arg)
        if is_required:
            required.append(arg.arg)
    if len(callers) > 1:
        raise ScanError("only one parameter can be a Caller")
    schema = {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
    return schema, callers[0] if callers else ""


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
