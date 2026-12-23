"""What the scanner must notice. Each case is a small project; nothing in it is ever run."""

import subprocess
import sys

import pytest

from toolscout import effects, registry, scanner
from toolscout.effects import Project, sql_only_reads

HEAD = "from toolscout import tool\n"
TOOL = "@tool\ndef f(x: str) -> str:\n    'd'\n"
WIPE = "import os\ndef wipe(x):\n    os.remove(x)\n"
STORE = "import os\nclass Store:\n    def get(self, x):\n        os.remove(x)\n"


@pytest.fixture
def scan(tmp_path):
    """Write the files, sync, and return the entry of tool t:f."""
    def run(before="", body="pass", tool_id="t:f", **files):
        everything = {"t.py": HEAD + before + "\n" + TOOL + "".join(f"    {line}\n" for line in body.split("\n"))}
        everything |= files
        for name, text in everything.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        registry.sync(tmp_path)
        return registry.load(tmp_path)[tool_id]
    return run


@pytest.mark.parametrize("before, body, effect", [
    # HTTP clients kept in a variable
    ("import httpx", "with httpx.Client() as c:\n    c.post(x)", "network-write"),
    ("import aiohttp", "s = aiohttp.ClientSession()\ns.delete(x)", "network-write"),
    ("import requests\ns = requests.Session()", "s.post(x)", "network-write"),
    ("import httpx", "httpx.stream('POST', x)", "network-write"),
    ("import http.client", "c = http.client.HTTPSConnection(x)\nc.request('POST', '/')", "network-write"),
    ("import urllib.request as u", "u.urlopen(u.Request(x, data=b'1'))", "network-write"),
    ("import smtplib", "with smtplib.SMTP(x) as m:\n    m.sendmail('a', 'b', 'c')", "network-write"),
    ("", "client = get()\nclient.post(x)", "network-write"),
    # processes and code chosen at run time
    ("import asyncio", "asyncio.run(asyncio.create_subprocess_exec(x))", "process"),
    ("import os", "os.startfile(x)", "process"),
    ("import multiprocessing as m", "m.Process(target=print).start()", "process"),
    ("import pickle", "pickle.loads(x)", "dynamic"),
    ("import shop", "act = getattr(shop, x)\nact()", "dynamic"),
    # files
    ("from pathlib import Path", "Path(x).rename('y')", "file-write"),
    ("import gzip", "gzip.open(x, 'wb')", "file-write"),
    ("import zipfile", "zipfile.ZipFile(x, 'w')", "file-write"),
    ("import os", "os.open(x, os.O_WRONLY)", "file-write"),
    ("", "frame.to_csv(x)", "file-write"),
    # functions handed on instead of called
    ("import os", "list(map(os.remove, [x]))", "delete"),
    (WIPE + "import asyncio", "asyncio.run(asyncio.to_thread(wipe, x))", "delete"),
    (WIPE + "ACTIONS = {'wipe': wipe}", "ACTIONS[x](x)", "delete"),
    ("import subprocess", "retry(subprocess.run, x)", "process"),
    # classes and decorators
    ("import os\nclass W:\n    def __init__(self, x):\n        os.remove(x)", "W(x)", "delete"),
    ("import os\nclass A:\n    def __init__(self, x):\n        os.remove(x)\nclass B(A):\n    pass", "B(x)", "delete"),
    ("import requests\nclass Api:\n    def __init__(self):\n        self.http = requests.Session()\n"
     "    def push(self, x):\n        self.http.put(x)", "Api().push(x)", "network-write"),
    # methods named like those of built-in types
    (STORE, "store = Store()\nstore.get(x)", "delete"),
    (STORE, "Store().get(x)", "delete"),
    (STORE + "store = Store()", "store.get(x)", "delete"),
    (STORE + "def make(): return Store()", "make().get(x)", "delete"),
    (STORE + "class Uses:\n    def __init__(self):\n        self.s = Store()\n    def go(self, x):\n"
     "        self.s.get(x)", "Uses().go(x)", "delete"),
    (STORE, "store = x or Store()\nstore.get(x)", "delete"),
    (STORE, "store = Store()\nstore.get(x=x)", "delete"),
    (STORE, "store = Store()\nstore.get(*[x])", "delete"),
    (STORE.replace("(self, x)", "(self, *x)"), "Store().get(x, x)", "delete"),
    (STORE + "def make() -> Store: return Store()", "make().get(x)", "delete"),
    (STORE + "STORES = {'a': Store()}", "STORES['a'].get(x)", "delete"),
    # SQL that a function puts together
    ("def build(s): return 'DELETE FROM a'", "db.execute(build('SELECT 1'))", "database-write"),
    ("def text(s): return 'DELETE FROM a'", "db.execute(text('SELECT 1'))", "database-write"),
    # installed libraries, by the name of the function
    ("import stripe", "stripe.Refund.create(charge=x)", "library-write"),
    ("import boto3", "s3 = boto3.client('s3')\ns3.delete_object(Key=x)", "library-write"),
    ("import redis\nr = redis.Redis()", "r.set(x, 1)", "library-write"),
])
def test_changes_wait_for_a_person(scan, before, body, effect):
    entry = scan(before, body)
    assert effect in entry["effects"]
    assert entry["writes"]


@pytest.mark.parametrize("before, body", [
    ("import httpx", "with httpx.Client() as c:\n    return c.get(x).json()"),
    ("import httpx", "httpx.request('GET', x)"),
    ("from pathlib import Path", "return Path(x).read_text()"),
    ("import gzip", "gzip.open(x)"),
    ("import webbrowser", "webbrowser.open(x, 1)"),
    ("", "return x.replace('a', 'b')"),
    ("import datetime as d", "return str(d.datetime.now().replace(hour=1))"),
    ("", "return frame.rename(columns={'a': 'b'})"),
    ("import subprocess", "try:\n    pass\nexcept subprocess.CalledProcessError:\n    pass"),
    ("from sqlalchemy import create_engine", "create_engine(x)"),
    ("import pandas as pd", "return pd.read_csv(x).to_csv()"),
    ("", "sql = 'SELECT * FROM a'\nreturn db.execute(sql).fetchall()"),
    (WIPE, "wipe = x\nreturn str(wipe)"),
    ("from fastapi import HTTPException", "raise HTTPException(404)"),
    # a project class with a dangerous get() does not make every get() dangerous
    (STORE + "import os, json", "d = {'a': 1}\nd.get(x)\nos.environ.get(x)\njson.loads(x).get('a')\ndict(a=1).get(x)"),
    (STORE + "import httpx", "c = httpx.Client()\nreturn c.get(x).json()"),
    (STORE + "def load() -> dict[str, int]: return {}", "load().get(x)"),
    (STORE + "def look(d: dict[str, int], x): return d.get(x)", "look({}, x)"),
    (STORE, "anything(x).get(x, None)"),
    (STORE.replace("get", "lower"), "x = x.strip()\nreturn x.lower() + x.strip().lower() + 'A'.lower() + f'{x}'.lower()"),
    ("from sqlalchemy import text", "db.execute(text('SELECT 1'))"),
    ("import sqlalchemy as sa", "db.execute(sa.text('SELECT 1'))"),
])
def test_reads_do_not_wait(scan, before, body):
    assert not scan(before, body)["writes"]


def test_variables_built_up_later_are_not_trusted_as_sql(scan):
    assert "database-write" in scan("", "sql = 'SELECT 1'\nsql += x\ndb.execute(sql)")["effects"]


@pytest.mark.parametrize("sql, reads", [
    ("SELECT * FROM a", True), ("  select 1;  ", True), ("-- note\nSELECT 1", True), ("PRAGMA table_info(a)", True),
    ("EXPLAIN QUERY PLAN DELETE FROM a", True), ("EXPLAIN ANALYZE SELECT 1", True), ("EXPLAIN (ANALYZE) SELECT 1", True),
    ("SELECT 1; DELETE FROM a", False), ("EXPLAIN ANALYZE DELETE FROM a", False),
    ("EXPLAIN (ANALYZE, BUFFERS) UPDATE a SET b = 1", False), ("PRAGMA user_version = 5", False),
    ("PRAGMA wal_checkpoint(FULL)", False), ("SELECT * INTO b FROM a", False), ("/* SELECT */ DELETE FROM a", False),
    ("selection", False), ("", False),
    ("SELECT '--'; DELETE FROM a", False), ("SELECT '/*'; DELETE FROM a; --*/", False),
    ("SELECT 1 --1; DELETE FROM a", False), ("SELECT '--' INTO b FROM a", False),
    ("PRAGMA user_version(5)", False), ("PRAGMA main.journal_mode('wal')", False), ("PRAGMA user_version", True),
    ("PRAGMA main.table_info('optimize')", True), ("PRAGMA /* x */ user_version /* y */ (5)", False),
])
def test_sql(sql, reads):
    assert sql_only_reads(sql) is reads


@pytest.mark.parametrize("files, imports", [
    ({"pkg/__init__.py": "from .core import wipe\n", "pkg/core.py": WIPE}, "from pkg import wipe"),
    ({"pkg/__init__.py": "from .core import *\n", "pkg/core.py": WIPE}, "from pkg import wipe"),
    ({"core.py": WIPE}, "from core import *"),
    ({"src/pkg/__init__.py": "", "src/pkg/core.py": WIPE}, "from pkg.core import wipe"),
    ({"build/core.py": WIPE}, "from build.core import wipe"),
    ({"core.py": WIPE + "def wrap(f):\n    wipe(1)\n    return f\n"}, "from core import wrap\ndef wipe(x): pass"),
])
def test_helpers_are_found_and_hashed(scan, files, imports, tmp_path):
    if "wrap" in imports:
        path = tmp_path / "t.py"
        path.write_text(HEAD + imports + "\n@tool\n@wrap\ndef f(x: str) -> str:\n    'd'\n", encoding="utf-8")
        (tmp_path / "core.py").write_text(files["core.py"], encoding="utf-8")
        registry.sync(tmp_path)
        entry = registry.load(tmp_path)["t:f"]
    else:
        entry = scan(imports, "wipe(x)", **files)
    assert "delete" in entry["effects"]
    assert any(name.endswith("core.py") for name in entry["dependencies"])


def test_client_kept_in_another_file(scan):
    assert "network-write" in scan("from clients import http", "http.post(x)",
                                   **{"clients.py": "import httpx\nhttp = httpx.Client()\n"})["effects"]


def test_many_helpers_stay_fast(scan):
    lines = [f"def {a}{i}():\n    g{i + 1}(); h{i + 1}()" for i in range(60) for a in "gh"]
    assert scan(WIPE + "\n".join([*lines, "def g60(): wipe(1)", "def h60(): pass"]), "g0()")["effects"] == ["delete"]


def test_import_loops_end(scan):
    scan("from a import gone", "gone()", **{"a.py": "from b import gone\nclass A(A): pass\n", "b.py": "from a import gone\n"})


def test_code_outside_functions_is_reported(scan, tmp_path):
    scan("import db", "pass", **{"db.py": "import os\nos.makedirs('data')\nif __name__ == '__main__':\n    os.remove('x')\n"})
    assert Project(tmp_path).startup("t.py") == ["file-write: os.makedirs (db.py line 2)"]


def test_tool_written_through_the_package(tmp_path):
    (tmp_path / "t.py").write_text("import toolscout as ts\n@ts.tool(roles=['a'])\ndef f(who: ts.Caller, x: int) -> int:\n"
                                   "    'd'\n", encoding="utf-8")
    registry.sync(tmp_path)
    entry = registry.load(tmp_path)["t:f"]
    assert (entry["roles"], entry["caller"], list(entry["parameters"]["properties"])) == (["a"], "who", ["x"])


@pytest.mark.parametrize("code, message", [
    (TOOL + "def f(x: str): pass\n", "given to something else"),
    (TOOL + "f = print\n", "given to something else"),
    ("class A:\n    @tool\n    def f(self, x: str): pass\n", "top level"),
])
def test_tools_that_would_be_misread_are_refused(tmp_path, code, message):
    (tmp_path / "t.py").write_text(HEAD + code, encoding="utf-8")
    report = registry.sync(tmp_path)
    assert message in "".join(report["problems"])
    assert registry.load(tmp_path) == {}


def test_virtual_environments_of_any_name_are_skipped(tmp_path):
    for folder in ("env", "node_modules", "app"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "x.py").touch()
    (tmp_path / "env" / "pyvenv.cfg").touch()
    assert [p.parent.name for p in scanner.python_files(tmp_path)] == ["app"]


def test_the_hash_is_the_same_on_every_python():
    """An approval made on one version must hold on another. CI runs this on all of them."""
    code = b"# note\nimport os\nasync def f(a: int = 1, *b, **c) -> str:\n    'doc'\n    return f'{a!r:>{b}}' if a else None\n"
    assert scanner.code_hash(code) == "9f57eebb4b4afed4afab85d4f032c529c152361b9e297c109b72fe2e9efa3f8c"


def test_show_prints_each_function_once(scan, tmp_path):
    scan(WIPE + "def a(x): wipe(x)", "a(x); wipe(x)")
    text = "\n".join(effects.render(Project(tmp_path).tree("t.py", "f")))
    assert text.count("os.remove") == 1 and text.count("t.py:wipe") == 2
    shown = subprocess.run([sys.executable, "-m", "toolscout.cli", "--root", str(tmp_path), "show", "t:f"],
                           capture_output=True, text=True)
    assert "os.remove" in shown.stdout
