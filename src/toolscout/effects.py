"""What can a function touch? Read from source code; nothing is imported or run.

This finds *detected* effects only. Calls into installed libraries and anything
decided at run time can be missed. A method call is matched by name to every
project class that has such a method, which can raise false alarms on purpose. Never read an empty
result as "safe".
"""

import ast
import re
import sys
from pathlib import Path

from toolscout.scanner import (
    NOT_CODE,
    _marker,
    _tool_names,
    excluded,
    imported_files,
    outside_functions,
    python_files,
    source_roots,
)

# Kinds that change something.
CHANGES = {"database-write", "file-write", "delete", "process", "network-write", "library-write", "state-write", "dynamic"}
HTTP_LIBRARIES = {"requests", "httpx", "aiohttp", "urllib3"}
HTTP_WRITE = {"post", "put", "patch", "delete", "request", "send", "stream", "urlopen"}
# Libraries where opening a connection already means talking to another machine in both directions.
NETWORK_LIBRARIES = {"socket", "smtplib", "ftplib", "paramiko", "websocket", "websockets"}
DOCUMENT_WRITES = {"commit", "insert_one", "insert_many", "update_one", "update_many", "delete_one",
                   "delete_many", "replace_one", "find_one_and_update", "find_one_and_delete", "find_one_and_replace",
                   "bulk_write", "save", "bulk_create", "bulk_update", "bulk_save_objects", "to_sql"}
MUTATORS = {"append", "extend", "insert", "pop", "popitem", "clear", "update", "remove", "setdefault", "add", "discard"}
PROCESS = {"os.system", "os.popen", "os.startfile", "os.kill", "os.killpg", "os.fork", "os.posix_spawn", "os.posix_spawnp",
           "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell", "multiprocessing.Process", "pty.spawn"}
SUBPROCESS = {"run", "Popen", "call", "check_call", "check_output", "getoutput", "getstatusoutput"}
DELETE = {"os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.rmtree", "pathlib.Path.unlink", "pathlib.Path.rmdir"}
FILE_WRITE = {"os.rename", "os.renames", "os.replace", "os.link", "os.symlink", "os.truncate", "os.chown", "os.utime", "os.mkdir",
              "os.makedirs", "os.chmod", "shutil.move", "shutil.copy", "shutil.copy2", "shutil.copyfile",
              "shutil.copyfileobj", "shutil.copytree", "shutil.make_archive", "shutil.unpack_archive",
              "urllib.request.urlretrieve"}
FILE_WRITE_METHODS = {"write_text", "write_bytes", "mkdir", "makedirs", "touch", "chmod", "symlink_to", "hardlink_to",
                      "extractall"}
EXPORTS = {"to_csv", "to_excel", "to_parquet", "to_json", "to_pickle", "savefig"}
DYNAMIC = {"eval", "exec", "__import__", "importlib.import_module", "runpy.run_path", "runpy.run_module",
           *(f"{library}.{name}" for library in ("pickle", "marshal", "dill", "cloudpickle") for name in ("load", "loads"))}
# An installed library's function whose name starts with one of these probably changes something.
WRITE_VERBS = {"create", "insert", "update", "upsert", "delete", "remove", "destroy", "drop", "purge", "put", "patch", "post",
               "send", "publish", "upload", "write", "cancel", "refund", "charge", "capture", "transfer", "pay", "terminate",
               "invoke", "trigger", "submit", "revoke", "grant", "commit", "save", "set", "setex", "hset", "lpush", "rpush",
               "sadd", "zadd", "xadd", "incr", "decr", "expire"}
# ...unless it only makes an object in memory: create_engine(), create_async_client().
IN_MEMORY = {"engine", "pool", "client", "session", "sessionmaker", "connection", "model", "logger", "app"}
# These describe the web app around a tool. Calling them touches nothing.
PLAIN_LIBRARIES = {"toolscout", "fastapi", "starlette", "pydantic", "typing_extensions"}
# What runs when an object is made or used in a with statement.
CONSTRUCTORS = ("__new__", "__init__", "__post_init__", "__enter__", "__exit__", "__aenter__", "__aexit__")
PRAGMA_WRITES = {"optimize", "incremental_vacuum", "wal_checkpoint"}
# With a value in brackets most pragmas set something: user_version(5). These only look something up.
PRAGMA_LOOKUPS = {"table_info", "table_xinfo", "table_list", "index_list", "index_info", "index_xinfo",
                  "foreign_key_list", "foreign_key_check", "integrity_check", "quick_check"}
# These only mark their text as SQL: execute(text("SELECT 1")).
SQL_WRAPPERS = {"sqlalchemy": "text", "sqlmodel": "text", "psycopg": "SQL", "psycopg2": "SQL"}

# Methods built-in types have too. Not matched against project methods when the object is plainly not the project's.
BUILTIN_NAMES = {"get", "items", "keys", "values", "join", "split", "format", "strip", "lower", "upper",
                 "append", "extend", "encode", "decode", "replace", "startswith", "endswith"}
BUILTIN_MAKERS = {"str", "bytes", "dict", "list", "set", "frozenset", "tuple", "sorted", "repr", "format", "input"}
LITERALS = (ast.Constant, ast.JoinedStr, ast.Dict, ast.List, ast.Set, ast.Tuple, ast.DictComp, ast.ListComp, ast.SetComp)


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.sources = source_roots(root)
        self.imported: set[str] = set()  # top names of everything the modules read so far import
        self._modules: dict = {}
        self._files: dict = {}
        self._facts: dict = {}
        self._methods: dict | None = None

    def methods(self, name: str) -> list[tuple[str, str]]:
        """Every project method with this name, as (file, "Class.method")."""
        if self._methods is None:
            self._methods = {}
            for path in python_files(self.root):
                relative = path.relative_to(self.root).as_posix()
                module = self.module(relative)
                for key in module.functions if module else []:
                    if "." in key:
                        self._methods.setdefault(key.split(".")[1], []).append((relative, key))
        return self._methods.get(name, [])

    def module(self, file: str):
        if file not in self._modules:
            try:
                tree = ast.parse((self.root / file).read_bytes())
            except (OSError, SyntaxError, ValueError):
                self._modules[file] = None
            else:
                self._modules[file] = _Module(self, file, tree)
        return self._modules[file]

    def module_file(self, parts: tuple[str, ...]) -> str | None:
        """The project file behind "a.b.c", if there is one."""
        if parts not in self._files:
            self._files[parts] = None
            for source in self.sources:
                base = source.joinpath(*parts)
                for candidate in (base.parent / f"{base.name}.py", base / "__init__.py"):
                    if self._files[parts] is None and candidate.is_file() \
                            and not NOT_CODE & set(candidate.relative_to(self.root).parts):
                        self._files[parts] = candidate.relative_to(self.root).as_posix()
        return self._files[parts]

    def owns(self, top: str) -> bool:
        return any((source / top).is_dir() or (source / f"{top}.py").is_file() for source in self.sources)

    def locate(self, dotted: str, depth: int = 0) -> list[tuple[str, str]]:
        """The project functions a dotted name stands for, through re-exports. A class stands for its constructor."""
        parts = tuple(dotted.replace("()", "").split("."))
        for end in range(len(parts) - 1, 0, -1):
            if file := self.module_file(parts[:end]):
                return self._member(file, parts[end:], depth)
        return []

    def _member(self, file: str, rest: tuple[str, ...], depth: int) -> list[tuple[str, str]]:
        module = self.module(file)
        if module is None or depth > 8:
            return []
        if ".".join(rest) in module.functions:
            return [(file, ".".join(rest))]
        if rest[0] in module.classes:
            return self.constructor(file, rest[0], depth) if len(rest) == 1 else []
        if rest[0] in module.names:  # imported there, so it lives somewhere else
            return self.locate(".".join([module.names[rest[0]], *rest[1:]]), depth + 1)
        for star in module.stars:
            if found := self.locate(".".join([star, *rest]), depth + 1):
                return found
        return []

    def constructor(self, file: str, name: str, depth: int = 0) -> list[tuple[str, str]]:
        module = self.module(file)
        found = [(file, f"{name}.{method}") for method in CONSTRUCTORS if f"{name}.{method}" in module.functions]
        for base in module.classes[name].bases if depth <= 8 else []:
            if isinstance(base, ast.Name) and base.id in module.classes and base.id != name:
                found += self.constructor(file, base.id, depth + 1)
            elif module.is_imported(base):
                found += self.locate(module.dotted(base), depth + 1)
        return found

    def facts(self, file: str, function: str) -> tuple[list, list]:
        """(detected effects, project functions it calls or passes on) for one function."""
        if (file, function) not in self._facts:
            module = self.module(file)
            definition = module.functions.get(function) if module else None
            self._facts[file, function] = self._read(module, definition) if definition else ([], [])
        return self._facts[file, function]

    def _read(self, module, definition) -> tuple[list, list]:
        effects, targets = [], []
        # A decorator from this project wraps the function, so its code runs too. Others, such as
        # @router.delete, are not something the function does.
        for decorator in definition.decorator_list:
            targets += module.resolve(decorator.func if isinstance(decorator, ast.Call) else decorator)
        local = _assigned(ast.walk(definition), definition)
        library = module.library_variables(definition)
        items = [child for statement in definition.body for child in ast.walk(statement)]
        called = {id(item.func) for item in items if isinstance(item, ast.Call)}
        for item in items:
            effects += module.effects(item, local)
            if isinstance(item, ast.Call):
                matches = module.resolve(item.func)
                receiver = item.func.value if isinstance(item.func, ast.Attribute) else None
                if not matches and receiver is not None and not (
                        isinstance(receiver, ast.Name) and receiver.id in library):
                    matches = self.methods(item.func.attr)
                    if matches and item.func.attr in BUILTIN_NAMES:
                        matches = [] if module.not_ours(receiver, local) else [
                            (file, name) for file, name in matches if _fits(self.module(file).functions[name], item)]
                targets += matches
            elif id(item) not in called:
                passed, kinds = module.reference(item, local)
                targets += passed
                effects += kinds
        return effects, list(dict.fromkeys(targets))

    def tree(self, file: str, function: str, shown: set | None = None) -> dict:
        """The function, its detected effects, and the project functions it calls. Each is expanded once."""
        shown = set() if shown is None else shown
        node = {"name": f"{file}:{function}", "effects": [], "calls": []}
        if (file, function) in shown:
            return node
        shown.add((file, function))
        effects, targets = self.facts(file, function)
        node["effects"] = effects
        node["calls"] = [self.tree(f, name, shown) for f, name in targets if (f, name) != (file, function)]
        return node

    def kinds(self, file: str, function: str) -> list[str]:
        return sorted({kind for kind, _, _ in self._reached([(file, function)])})

    def _reached(self, queue: list) -> list:
        """The effects of these functions and everything they lead to."""
        seen, found = set(queue), []
        while queue:
            effects, targets = self.facts(*queue.pop())
            found += effects
            queue += [t for t in targets if t not in seen]
            seen.update(targets)
        return found

    def startup(self, file: str) -> list[str]:
        """Changes made by code outside functions. It runs again on every call, because each call is a new process."""
        queue, seen, found = [self.root / file], set(), []
        while queue:
            path = queue.pop(0)
            relative = path.relative_to(self.root).as_posix()
            module = None if relative in seen else self.module(relative)
            seen.add(relative)
            if module is None:
                continue
            queue += imported_files(self.root, path, module.tree)
            for item in outside_functions(module.tree):
                if isinstance(item, ast.Call):
                    reached = module.effects(item, {}) + self._reached(module.resolve(item.func))
                    kinds = sorted({k for k, _, _ in reached} & CHANGES - {"state-write", "library-write"})
                    found += [f"{', '.join(kinds)}: {module.dotted(item.func)} ({relative} line {item.lineno})"] if kinds else []
        return list(dict.fromkeys(found))


def _assigned(items, definition=None) -> dict[str, list]:
    """What each variable is set to: name -> values. None stands for a value that cannot be read off."""
    found: dict[str, list] = {}

    def note(target, value):
        if isinstance(target, ast.Name):
            found.setdefault(target.id, []).append(value)
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self":
            found.setdefault(f"self.{target.attr}", []).append(value)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                note(item, None)
        elif isinstance(target, ast.Starred):
            note(target.value, None)

    if definition is not None:
        given = definition.args
        for arg in [*given.posonlyargs, *given.args, *given.kwonlyargs, given.vararg, given.kwarg]:
            if arg is not None:
                note(ast.Name(arg.arg), _of_type(arg.annotation))
    for node in items:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                note(target, node.value)
        elif isinstance(node, ast.AnnAssign):
            note(node.target, node.value or _of_type(node.annotation))
        elif isinstance(node, ast.NamedExpr):
            note(node.target, node.value)
        elif isinstance(node, ast.withitem) and node.optional_vars:
            note(node.optional_vars, node.context_expr)
        elif isinstance(node, (ast.AugAssign, ast.For, ast.AsyncFor, ast.comprehension)):
            note(node.target, None)
    return found


def _fits(method, call: ast.Call) -> bool:
    """Could this call be to this method, going by its arguments? d.get("a", 0) is not a get(self, key)."""
    given, names = method.args, {keyword.arg for keyword in call.keywords}
    if method.decorator_list or None in names or any(isinstance(a, ast.Starred) for a in call.args):
        return True
    listed = [a.arg for a in [*given.posonlyargs, *given.args]][1:]  # without self
    required = {*listed[:max(len(listed) - len(given.defaults), 0)],
                *(a.arg for a, default in zip(given.kwonlyargs, given.kw_defaults, strict=True) if default is None)}
    known = {*listed, *(a.arg for a in given.kwonlyargs)}
    return (given.vararg is not None or len(call.args) <= len(listed)) and (given.kwarg is not None or names <= known) \
        and required <= names | set(listed[:len(call.args)])


def _of_type(annotation):
    """"client: httpx.Client" says as much as "client = httpx.Client()"."""
    if isinstance(annotation, ast.BinOp):  # X | None
        annotation = annotation.left
    if isinstance(annotation, ast.Subscript) and isinstance(annotation.value, ast.Name) \
            and annotation.value.id in BUILTIN_MAKERS:  # dict[str, int]
        annotation = annotation.value
    return ast.Call(annotation, [], []) if isinstance(annotation, (ast.Name, ast.Attribute)) else None


class _Module:
    def __init__(self, project: Project, file: str, tree: ast.Module):
        self.project, self.root, self.file, self.tree = project, project.root, file, tree
        outside = list(outside_functions(tree, main=True))
        self.functions = {n.name: n for n in outside if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.classes = {n.name: n for n in outside if isinstance(n, ast.ClassDef)}
        for cls in self.classes.values():
            for n in cls.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.functions[f"{cls.name}.{n.name}"] = n
        self.names: dict = {}  # local name -> dotted name it stands for
        self.stars: list[str] = []  # from x import *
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
                    if alias.name == "*":
                        self.stars.append(".".join(base))
                    else:
                        self.names[alias.asname or alias.name] = ".".join([*base, alias.name])
        project.imported |= {name.split(".")[0] for name in self.names.values()}
        self.globals = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                        for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
        self.values = _assigned(outside)
        inside = _assigned(ast.walk(tree))
        self.values.update({name: values for name, values in inside.items() if name.startswith("self.")})

    def is_imported(self, node) -> bool:
        while isinstance(node, ast.Attribute):
            node = node.value
        return isinstance(node, ast.Name) and node.id in self.names

    def dotted(self, node) -> str:
        if isinstance(node, ast.Name):
            return self.names.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return f"{self.dotted(node.value)}.{node.attr}"
        if isinstance(node, ast.Call):
            return f"{self.dotted(node.func)}()"
        return "?"

    def expand(self, node, local: dict, depth: int = 0) -> str:
        """dotted(), with variables replaced by what made them: s.post -> requests.Session().post."""
        if isinstance(node, ast.Await):
            return self.expand(node.value, local, depth)
        if isinstance(node, ast.Call):
            return f"{self.expand(node.func, local, depth)}()"
        if isinstance(node, ast.Name):
            if node.id in local:
                return self._made_by(local[node.id], local, depth) or node.id
            if node.id in self.names:
                return self._elsewhere(self.names[node.id], depth)
            return self._made_by(self.values.get(node.id, []), {}, depth) or node.id
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                return self._made_by(self.values.get(f"self.{node.attr}", []), {}, depth) or f"self.{node.attr}"
            return self._elsewhere(f"{self.expand(node.value, local, depth)}.{node.attr}", depth)
        return "?"

    def _made_by(self, values: list, local: dict, depth: int) -> str:
        """When a variable has several values, one that comes from an import says the most."""
        found = [self.expand(value, local, depth + 1) for value in values
                 if isinstance(value, (ast.Call, ast.Name, ast.Attribute, ast.Await))] if depth < 6 else []
        return next((name for name in found if name.split(".")[0] in self.project.imported), found[0] if found else "")

    def _elsewhere(self, dotted: str, depth: int) -> str:
        """A variable imported from another project file, replaced by what made it there."""
        *module, name = dotted.split(".")
        file = self.project.module_file(tuple(module)) if module and "()" not in dotted and depth < 6 else None
        other = self.project.module(file) if file else None
        if other is None or other is self or name not in other.values and name not in other.names:
            return dotted
        return other.expand(ast.Name(name), {}, depth + 1)

    def resolve(self, function) -> list[tuple[str, str]]:
        """If a call goes to a function or class of this project, where is it?"""
        if isinstance(function, ast.Name):
            if function.id in self.functions:
                return [(self.file, function.id)]
            if function.id in self.classes:
                return self.project.constructor(self.file, function.id)
        # Only an imported name can stand for a module; a variable that happens to
        # share a file's name (any letter case, on Windows) cannot.
        if self.is_imported(function):
            return self.project.locate(self.dotted(function))
        if isinstance(function, ast.Name):
            for star in self.stars:
                if found := self.project.locate(f"{star}.{function.id}"):
                    return found
        return []

    def reference(self, node, local: dict, depth: int = 0) -> tuple[list, list]:
        """A function handed on instead of called, as in map(os.remove, paths) or {"wipe": wipe}. Assume it is called."""
        if not isinstance(node, (ast.Name, ast.Attribute)) or not isinstance(node.ctx, ast.Load):
            return [], []
        if isinstance(node, ast.Name):
            if node.id in local:
                return [], []
            if node.id in self.functions:
                return [(self.file, node.id)], []
            if node.id in ("eval", "exec"):
                return [], [("dynamic", node.id, node.lineno)]
            if node.id not in self.names:
                return self._listed(node.id, depth)
        if not self.is_imported(node) or self._base(node) in local:
            return [], []
        name = self.dotted(node)
        head, last = name.split(".")[0], name.split(".")[-1]
        kind = _named_kind(name) or ("network-write" if head in HTTP_LIBRARIES and last in HTTP_WRITE else None)
        targets = [(file, function) for file, function in self.project.locate(name)
                   if function.split(".")[-1] not in CONSTRUCTORS]
        return targets, [(kind, name, node.lineno)] if kind else []

    def _listed(self, name: str, depth: int) -> tuple[list, list]:
        """The functions kept in a module-level variable: ACTIONS = {"refund": refund, "wipe": wipe}."""
        targets, effects = [], []
        for value in self.values.get(name, []) if depth < 3 else []:
            items = list(ast.walk(value)) if value is not None else []
            called = {id(item.func) for item in items if isinstance(item, ast.Call)}
            for item in items:
                if id(item) not in called:
                    more, kinds = self.reference(item, {}, depth + 1)
                    targets, effects = targets + more, effects + kinds
        return targets, effects

    @staticmethod
    def _base(node) -> str:
        while isinstance(node, ast.Attribute):
            node = node.value
        return node.id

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

    def not_ours(self, node, local: dict, seen: frozenset = frozenset()) -> bool:
        """Is this plainly a built-in value or something from a library? Then x.get() is not a project's get()."""
        if isinstance(node, LITERALS):
            return True
        if isinstance(node, ast.Await):
            return self.not_ours(node.value, local, seen)
        if isinstance(node, (ast.BoolOp, ast.BinOp, ast.IfExp)):  # x or {}, a + b, a if x else b
            sides = node.values if isinstance(node, ast.BoolOp) else (
                [node.left, node.right] if isinstance(node, ast.BinOp) else [node.body, node.orelse])
            return all(self.not_ours(side, local, seen) for side in sides)
        if isinstance(node, ast.Call):
            function = node.func
            if isinstance(function, ast.Name) and function.id in BUILTIN_MAKERS:
                return not (function.id in local or function.id in self.names or function.id in self.functions
                            or function.id in self.classes or function.id in self.values)
            if isinstance(function, ast.Attribute) and function.attr in BUILTIN_NAMES - {"get"}:  # x.strip().lower()
                return self.not_ours(function.value, local, seen)
            return self._from_library(function, local) or self._returns_built_in(function, local)
        key = node.id if isinstance(node, ast.Name) else self.dotted(node) if isinstance(node, ast.Attribute) else ""
        if key in seen:  # x = x.strip()
            return True
        values = local.get(key) or self.values.get(key)
        if values:
            scope = local if key in local else {}
            return all(value is not None and self.not_ours(value, scope, seen | {key}) for value in values)
        return self._from_library(node, local)

    def _returns_built_in(self, function, local: dict) -> bool:
        """A project function that says it returns one: def load() -> dict."""
        if not isinstance(function, (ast.Name, ast.Attribute)) or isinstance(function, ast.Name) and function.id in local:
            return False
        found = [self.project.module(file).functions[name] for file, name in self.resolve(function)]
        made = [_of_type(d.returns) for d in found if d.name not in CONSTRUCTORS]
        return bool(made) and len(made) == len(found) and all(
            m is not None and isinstance(m.func, ast.Name) and m.func.id in BUILTIN_MAKERS for m in made)

    def _from_library(self, node, local: dict) -> bool:
        return self.is_imported(node) and self._base(node) not in local \
            and not self.project.owns(self.names[self._base(node)].split(".")[0])

    def _from_standard_library(self, value) -> bool:
        if not isinstance(value, ast.Call) or not self.is_imported(value.func):
            return False
        top = self.names[self._base(value.func)].split(".")[0]
        return top in sys.stdlib_module_names and not self.project.owns(top)

    def effects(self, node, local: dict) -> list[tuple[str, str, int]]:
        if isinstance(node, ast.Global):
            return [("state-write", f"global {', '.join(node.names)}", node.lineno)]
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
            targets = [node.target] if isinstance(node, ast.AugAssign) else node.targets
            return [("state-write", f"changes {t.value.id}", node.lineno) for t in targets
                    if isinstance(t, (ast.Subscript, ast.Attribute)) and isinstance(t.value, ast.Name)
                    and t.value.id in self.globals]
        if not isinstance(node, ast.Call):
            return []
        written, full = self.dotted(node.func), self.expand(node.func, local)
        for name in dict.fromkeys((full, written)):
            if kind := self._call_kind(node, name, local):
                return [(kind, name, node.lineno)]
        kind = self._library_kind(full)
        return [(kind, full, node.lineno)] if kind else []

    def _library_kind(self, name: str) -> str | None:
        """A call into an installed library. Its code is not read, so its name has to do."""
        head, last = name.split(".")[0], name.split(".")[-1].removesuffix("()")
        if head not in self.project.imported or head in sys.stdlib_module_names or head in PLAIN_LIBRARIES \
                or self.project.owns(head):
            return None
        words = last.split("_")
        return "library-write" if words[0] in WRITE_VERBS and words[-1] not in IN_MEMORY else "library-call"

    def _call_kind(self, node: ast.Call, name: str, local: dict) -> str | None:
        head, last = name.split(".")[0], name.split(".")[-1]
        method = isinstance(node.func, ast.Attribute)
        if kind := _named_kind(name):
            return kind
        # getattr(thing, name)(), directly or through a variable
        if name == "getattr()":
            return "dynamic"
        if last in ("unlink", "rmdir"):
            return "delete"
        if head in HTTP_LIBRARIES or name.startswith("http.client."):
            if last in ("request", "stream", "urlopen") and node.args and isinstance(node.args[0], ast.Constant) \
                    and str(node.args[0].value).upper() in ("GET", "HEAD", "OPTIONS"):
                return "network-read"
            return "network-write" if last in HTTP_WRITE else "network-read"
        if name in ("urllib.request.urlopen", "urllib.request.Request"):
            sends = len(node.args) > 1 or any(k.arg in ("data", "method") for k in node.keywords)
            return "network-write" if sends else "network-read"
        if head in NETWORK_LIBRARIES:
            return "network-write"
        if name == "os.open":
            flags = node.args[1] if len(node.args) > 1 else None
            return None if flags is not None and self.dotted(flags) == "os.O_RDONLY" else "file-write"
        if name in ("open", "zipfile.ZipFile"):
            return self._open_kind(node, 1)
        if last == "open" and method and head != "webbrowser":
            # gzip.open(file, mode) against Path(file).open(mode)
            return self._open_kind(node, 1 if self.is_imported(node.func) and self._base(node.func) not in local else 0)
        if last in FILE_WRITE_METHODS or last in EXPORTS and (node.args or node.keywords):
            return "file-write"
        # Path.rename(target) and Path.replace(target). Text and tables take other arguments.
        if last in ("rename", "replace") and method and len(node.args) == 1 and not node.keywords:
            return "file-write"
        if last in ("execute", "executemany", "executescript"):
            return "database-read" if last == "execute" and self._only_reads(node, local) else "database-write"
        if last in DOCUMENT_WRITES or last == "delete" and method or last == "add" and head.lower() in ("session", "db"):
            return "database-write"
        if last in ("post", "patch") and method:  # a client that was passed in
            return "network-write"
        if last in MUTATORS and method and isinstance(node.func.value, ast.Name) and node.func.value.id in self.globals:
            return "state-write"
        return None

    def _only_reads(self, node: ast.Call, local: dict) -> bool:
        """execute() with SQL that is written out and only reads, directly or through a variable."""
        first = node.args[0] if node.args else None
        if isinstance(first, ast.Call) and first.args:
            # Only a known wrapper. A function of the project could return any SQL.
            head, _, rest = self.expand(first.func, local).partition(".")
            if head in SQL_WRAPPERS and rest.split(".")[-1] == SQL_WRAPPERS[head] and not self.project.owns(head):
                first = first.args[0]
        texts = [first]
        if isinstance(first, ast.Name):
            texts = local[first.id] if first.id in local else self.values.get(first.id, [])
        return bool(texts) and all(isinstance(t, ast.Constant) and isinstance(t.value, str) and sql_only_reads(t.value)
                                   for t in texts)

    def _open_kind(self, node: ast.Call, position: int) -> str | None:
        mode = node.args[position] if len(node.args) > position else None
        mode = next((k.value for k in node.keywords if k.arg == "mode"), mode)
        if mode is None:
            return None
        if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
            return "file-write" if set("wax+") & set(mode.value) else None
        return "file-write"


def _named_kind(name: str) -> str | None:
    """What a function does, when its full name alone says so."""
    if name in DYNAMIC or name.startswith("ctypes."):
        return "dynamic"
    if name in PROCESS or name.startswith(("os.exec", "os.spawn")) or \
            name.startswith("subprocess.") and name.removeprefix("subprocess.") in SUBPROCESS:
        return "process"
    if name in DELETE:
        return "delete"
    return "file-write" if name in FILE_WRITE else None


def sql_only_reads(sql: str) -> bool:
    """One statement that cannot change anything. When in doubt, no."""
    raw = sql.strip().rstrip("; \n\t").lower()
    # Databases disagree on what is a comment and what is quoted, so a ; counts wherever it is.
    if ";" in raw:
        return False
    sql = re.sub(r"--[^\n]*|/\*.*?\*/", " ", raw, flags=re.DOTALL).strip()
    if sql.startswith("explain"):
        # EXPLAIN ANALYZE really runs the statement.
        rest = re.sub(r"^explain\s*(query\s+plan)?\s*", "", sql)
        return not re.match(r"(\([^)]*)?\banaly[sz]e\b", rest) or bool(
            re.search(r"\bselect\b", rest)) and not re.search(r"\b(insert|update|delete|merge|into|create)\b", raw)
    if sql.startswith("pragma"):
        words = re.findall(r"\w+", sql.partition("(")[0])
        return "=" not in raw and not PRAGMA_WRITES & set(words) and ("(" not in raw or words[-1] in PRAGMA_LOOKUPS)
    return bool(re.match(r"select\b", sql)) and not re.search(r"\binto\b", raw)


def candidates(root: Path, exclude=()) -> list[dict]:
    """Public top-level functions that are not marked with @tool yet."""
    project, found = Project(root), []
    for path in python_files(root):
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
