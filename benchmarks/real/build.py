"""Turn real standard library functions into 100, 500 and 1000 tool projects, and write test requests.

Names, parameter names and docstrings are the real ones. Bodies are stubs, and every
parameter is typed str. Requests are written by gpt-4o-mini and saved to queries.json.
"""

import ast
import json
import random
import shutil
import sys
import sysconfig
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import services

HERE = Path(__file__).parent
PROJECTS = HERE / "projects"
SIZES = (100, 500, 1000)
QUERIES = 200
SKIP = {"test", "tests", "idlelib", "tkinter", "turtledemo", "site-packages", "ensurepip", "__phello__", "lib2to3"}


def real_functions() -> list[dict]:
    """Public functions, then public methods, with a usable docstring."""
    library = Path(sysconfig.get_paths()["stdlib"])
    functions, methods, seen = [], [], set()
    for path in sorted(library.rglob("*.py")):
        relative = path.relative_to(library)
        if SKIP & set(relative.parts) or any(p.startswith("_") for p in relative.with_suffix("").parts if p != "__init__"):
            continue
        try:
            tree = ast.parse(path.read_bytes())
        except (SyntaxError, ValueError):
            continue
        module = ".".join(p for p in relative.with_suffix("").parts if p != "__init__")
        found = [(functions, node.name, node) for node in tree.body if isinstance(node, ast.FunctionDef)]
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef) and not n.name.startswith("_")):
            found += [(methods, f"{cls.name}_{n.name}", n) for n in cls.body if isinstance(n, ast.FunctionDef)]
        for target, name, node in found:
            doc = ast.get_docstring(node) or ""
            summary = " ".join(doc.split("\n\n")[0].split())
            if node.name.startswith("_") or len(summary) < 25 or summary.lower() in seen:
                continue
            seen.add(summary.lower())
            parameters = [a.arg for a in [*node.args.args, *node.args.kwonlyargs] if a.arg not in ("self", "cls")]
            target.append({"module": module, "name": name, "doc": doc[:600], "parameters": parameters})
    random.Random(7).shuffle(functions)
    random.Random(7).shuffle(methods)
    return functions + methods


def write_project(folder: Path, chosen: list[dict]) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    modules: dict = {}
    for item in chosen:
        modules.setdefault(item["module"], []).append(item)
    for module, items in modules.items():
        path = folder / "lib" / Path(*module.split(".")).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        code = ["from toolscout import tool", ""]
        for item in items:
            arguments = ", ".join(f"{p}: str = ''" for p in item["parameters"])
            code += ["", "@tool", f"def {item['name']}({arguments}):", f"    {item['doc']!r}", "    return 'ok'", ""]
        path.write_text("\n".join(code), encoding="utf-8")


def tool_id(item: dict) -> str:
    return f"lib.{item['module']}:{item['name']}"


def write_request(item: dict) -> dict:
    prompt = (f"A Python function `{item['module']}.{item['name']}` is documented as:\n{item['doc'][:400]}\n\n"
              "Write ONE request a developer might type to an assistant when they need exactly this. Everyday words, "
              "under 20 words. Do not use the function name or module name. Reply with the request only.")
    reply = services.openai("/chat/completions", {"model": "gpt-4o-mini", "temperature": 0.7,
                                                  "messages": [{"role": "user", "content": prompt}]})
    return {"query": reply["choices"][0]["message"]["content"].strip().strip('"'), "answer": tool_id(item)}


def main() -> None:
    available = real_functions()
    print(f"python {sys.version.split()[0]}: {len(available)} documented functions and methods available")
    unique, taken = [], set()
    for item in available:
        if tool_id(item) not in taken:
            taken.add(tool_id(item))
            unique.append(item)
    for size in SIZES:
        write_project(PROJECTS / str(size), unique[:size])
        print(f"project with {size} tools written")
    target = HERE / "queries.json"
    if not target.exists():
        # Targets come from the first 500, so the same requests work at 500 and 1000 tools.
        chosen = random.Random(11).sample(unique[:500], QUERIES)
        with ThreadPoolExecutor(8) as pool:
            requests = list(pool.map(write_request, chosen))
        target.write_text(json.dumps(requests, indent=1), encoding="utf-8")
    print(f"{len(json.loads(target.read_text(encoding='utf-8')))} requests in queries.json")


if __name__ == "__main__":
    main()
