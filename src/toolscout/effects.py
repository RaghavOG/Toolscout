"""What can a function touch? Read from source code; nothing is imported or run.

This finds *detected* effects only. Calls into installed libraries and anything
decided at run time can be missed. A method call is matched by name to every
project class that has such a method, which can raise false alarms on purpose. Never read an empty
result as "safe".
"""

import ast
import sys
from pathlib import Path

from toolscout.scanner import SKIP, _marker, _tool_names, excluded

# Kinds that make a call wait for a person.
CHANGES = {"database-write", "file-write", "delete", "process", "network-write", "state-write", "dynamic"}
HTTP_WRITE = {"post", "put", "patch", "delete", "request", "send"}
SQL_READ = ("select", "pragma", "explain")
DOCUMENT_WRITES = {"commit", "insert_one", "insert_many", "update_one", "update_many", "delete_one",
                   "delete_many", "replace_one", "save", "bulk_create", "bulk_update"}
MUTATORS = {"append", "extend", "insert", "pop", "popitem", "clear", "update", "remove", "setdefault", "add", "discard"}


# Too common on built-in types to match against project methods by name.
BUILTIN_NAMES = {"get", "items", "keys", "values", "join", "split", "format", "strip", "lower", "upper",
                 "append", "extend", "encode", "decode", "replace", "startswith", "endswith"}


class Project:
    def __init__(self, root: Path):
        self.root = root
        self._modules: dict = {}
        self._methods: dict | None = None

    def methods(self, name: str) -> list[tuple[str, str]]:
        """Every project method with this name, as (file, "Class.method")."""
        if self._methods is None:
            self._methods = {}
            for path in sorted(self.root.rglob("*.py")):
                relative = path.relative_to(self.root)
                module = None if SKIP & set(relative.parts) else self.module(relative.as_posix())
                for key in module.functions if module else []:
                    if "." in key:
                        self._methods.setdefault(key.split(".")[1], []).append((relative.as_posix(), key))
        return [] if name in BUILTIN_NAMES else self._methods.get(name, [])

    def module(self, file: str):
        if file not in self._modules:
            try:
                tree = ast.parse((self.root / file).read_bytes())
            except (OSError, SyntaxError, ValueError):
                self._modules[file] = None
            else:
                self._modules[file] = _Module(self.root, file, tree)
        return self._modules[file]

    def tree(self, file: str, function: str, seen: frozenset = frozenset()) -> dict:
        """The function, its detected effects, and the project functions it calls."""
        node = {"name": f"{file}:{function}", "effects": [], "calls": []}
        module = self.module(file)
        definition = module.functions.get(function) if module else None
        if definition is None:
            return node
        seen = seen | {(file, function)}
        targets = []
        library = module.library_variables(definition)
        # The body only: decorators such as @router.delete are not something the function does.
        for item in (child for statement in definition.body for child in ast.walk(statement)):
            node["effects"] += module.effects(item)
            if isinstance(item, ast.Call):
                found = module.resolve(item.func)
                matches = [found] if found else []
                receiver = item.func.value if isinstance(item.func, ast.Attribute) else None
                if not found and receiver is not None and not (isinstance(receiver, ast.Name) and receiver.id in library):
                    matches = self.methods(item.func.attr)
                targets += [t for t in matches if t not in seen and t not in targets]
        node["calls"] = [self.tree(f, name, seen) for f, name in targets]
        return node

    def kinds(self, file: str, function: str) -> list[str]:
        found: set = set()
        stack = [self.tree(file, function)]
        while stack:
            node = stack.pop()
            found.update(kind for kind, _, _ in node["effects"])
            stack += node["calls"]
        return sorted(found)


class _Module:
    def __init__(self, root: Path, file: str, tree: ast.Module):
        self.root, self.file, self.tree = root, file, tree
        self.functions = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            for n in cls.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions[f"{cls.name}.{n.name}"] = n
        self.names: dict = {}  # local name -> dotted name it stands for
        package = Path(file).parts[:-1]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.names[alias.asname or alias.name.split(".")[0]] = (
                        alias.name if alias.asname else alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                base = list(package[: len(package) - node.level + 1]) if node.level else []
                base += node.module.split(".") if node.module else []
                for alias in node.names:
                    self.names[alias.asname or alias.name] = ".".join([*base, alias.name])
        self.globals = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                        for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}

    def dotted(self, node) -> str:
        if isinstance(node, ast.Name):
            return self.names.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return f"{self.dotted(node.value)}.{node.attr}"
        if isinstance(node, ast.Call):
            return f"{self.dotted(node.func)}()"
        return "?"

    def resolve(self, function) -> tuple[str, str] | None:
        """If a call goes to a function in this project, where is it?"""
        if isinstance(function, ast.Name) and function.id in self.functions:
            return self.file, function.id
        # Only an imported name can stand for a module; a variable that happens to
        # share a file's name (any letter case, on Windows) cannot.
        base_name = function
        while isinstance(base_name, ast.Attribute):
            base_name = base_name.value
        if not (isinstance(base_name, ast.Name) and base_name.id in self.names):
            return None
        parts = self.dotted(function).split(".")
        if len(parts) < 2:
            return None
        *module, name = parts
        base = self.root.joinpath(*module)
        for candidate in (base.parent / f"{base.name}.py", base / "__init__.py"):
            if candidate.is_file() and not SKIP & set(candidate.relative_to(self.root).parts):
                return candidate.relative_to(self.root).as_posix(), name
        return None

    def library_variables(self, definition) -> set[str]:
        """Variables only ever made by a standard library call, e.g. db = sqlite3.connect(...).

        Their methods are not this project's, so db.close() must not match a project close().
        """
        library, other = set(), set()
        for node in ast.walk(definition):
            if isinstance(node, ast.Assign):
                pairs = [(target, node.value) for target in node.targets]
            elif isinstance(node, ast.withitem) and node.optional_vars:
                pairs = [(node.optional_vars, node.context_expr)]
            else:
                continue
            for target, value in pairs:
                if isinstance(target, ast.Name):
                    (library if self._from_standard_library(value) else other).add(target.id)
        return library - other

    def _from_standard_library(self, value) -> bool:
        if not isinstance(value, ast.Call):
            return False
        base = value.func
        while isinstance(base, ast.Attribute):
            base = base.value
        if not (isinstance(base, ast.Name) and base.id in self.names):
            return False
        top = self.names[base.id].split(".")[0]
        return top in sys.stdlib_module_names and not (self.root / f"{top}.py").exists()

    def effects(self, node) -> list[tuple[str, str, int]]:
        if isinstance(node, ast.Global):
            return [("state-write", f"global {', '.join(node.names)}", node.lineno)]
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
            targets = [node.target] if isinstance(node, ast.AugAssign) else node.targets
            return [("state-write", f"changes {t.value.id}", node.lineno) for t in targets
                    if isinstance(t, (ast.Subscript, ast.Attribute)) and isinstance(t.value, ast.Name)
                    and t.value.id in self.globals]
        if not isinstance(node, ast.Call):
            return []
        name = self.dotted(node.func)
        kind = self._call_kind(node, name)
        return [(kind, name, node.lineno)] if kind else []

    def _call_kind(self, node: ast.Call, name: str) -> str | None:
        head, last = name.split(".")[0], name.split(".")[-1]
        if name in ("eval", "exec", "__import__", "importlib.import_module") or isinstance(node.func, ast.Call) \
                and self.dotted(node.func.func) == "getattr":
            return "dynamic"
        if head == "subprocess" or name in ("os.system", "os.popen") or name.startswith(("os.exec", "os.spawn")):
            return "process"
        if name in ("os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.rmtree") or last in ("unlink", "rmdir"):
            return "delete"
        if head in ("requests", "httpx", "aiohttp"):
            return "network-write" if last in HTTP_WRITE else "network-read"
        if name == "urllib.request.urlopen":
            return "network-write" if len(node.args) > 1 or any(k.arg == "data" for k in node.keywords) else "network-read"
        if head == "socket" or head == "smtplib":
            return "network-write"
        if name == "open" or last == "open" and isinstance(node.func, ast.Attribute):
            return self._open_kind(node, 1 if name == "open" else 0)
        if last in ("write_text", "write_bytes", "mkdir", "makedirs", "touch", "chmod") or name in (
                "os.rename", "os.replace", "shutil.move", "shutil.copy", "shutil.copy2", "shutil.copyfile",
                "shutil.copytree"):
            return "file-write"
        if last in ("execute", "executemany", "executescript"):
            first = node.args[0] if node.args else None
            # SQLAlchemy style: execute(text("..."))
            if isinstance(first, ast.Call) and first.args:
                first = first.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str) \
                    and first.value.lstrip().lower().startswith(SQL_READ) and last == "execute":
                return "database-read"
            return "database-write"
        if last in DOCUMENT_WRITES or last == "delete" and isinstance(node.func, ast.Attribute) \
                or last == "add" and head.lower() in ("session", "db"):
            return "database-write"
        if last in MUTATORS and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name) \
                and node.func.value.id in self.globals:
            return "state-write"
        return None

    def _open_kind(self, node: ast.Call, position: int) -> str | None:
        mode = node.args[position] if len(node.args) > position else None
        mode = next((k.value for k in node.keywords if k.arg == "mode"), mode)
        if mode is None:
            return None
        if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
            return "file-write" if set("wax+") & set(mode.value) else None
        return "file-write"


def candidates(root: Path, exclude=()) -> list[dict]:
    """Public top-level functions that are not marked with @tool yet."""
    project, found = Project(root), []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        module = None if excluded(relative, exclude) else project.module(relative.as_posix())
        if module is None:
            continue
        marked = _tool_names(module.tree)
        for name, node in module.functions.items():
            if "." in name or name.startswith("_") or name == "main" or _marker(node, marked) is not None:
                continue
            arguments = [*node.args.args, *node.args.kwonlyargs]
            found.append({
                "id": f"{'.'.join(relative.with_suffix('').parts)}:{name}",
                "typed": all(a.annotation for a in arguments),
                "documented": ast.get_docstring(node) is not None,
                "effects": project.kinds(relative.as_posix(), name),
            })
    return found


def render(node: dict, depth: int = 0) -> list[str]:
    """The call tree as indented text."""
    pad = "  " * depth
    lines = [f"{pad}{node['name']}"]
    lines += [f"{pad}  ! {kind}: {what} (line {line})" for kind, what, line in node["effects"]]
    for child in node["calls"]:
        lines += render(child, depth + 1)
    return lines
