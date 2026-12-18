"""Persistent, source-versioned cache for independent balance battles."""

import ast
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

SCHEMA_VERSION = 2


def _source_files(root):
    return {path.stem: path for path in root.glob("*.py")
            if not path.name.startswith("test_")}


def _all_sources_digest(files):
    digest = hashlib.sha256()
    for name, path in sorted(files.items()):
        digest.update(name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


class _Imports(ast.NodeVisitor):
    """Find local imports, including imports inside functions."""
    def __init__(self, module):
        self.module = module
        self.names = set()
        self.dynamic = False
        self.tag_access = False

    def visit_FunctionDef(self, node):
        # These properties are for catalog inspection and are not used by combat.
        if self.module in {"two_tone", "runes"} and node.name == "content_tags":
            return
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Import(self, node):
        for alias in node.names:
            name = alias.name.split(".")[0]
            self.names.add(name)
            if name == "importlib":
                self.dynamic = True

    def visit_ImportFrom(self, node):
        if node.level:
            self.dynamic = True
        if node.module:
            self.names.add(node.module.split(".")[0])
            if node.module == "importlib":
                self.dynamic = True

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in {"__import__", "exec", "eval"}:
            self.dynamic = True
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if node.attr == "content_tags":
            self.tag_access = True
        self.generic_visit(node)


def _wrapper_inputs(tree, function_name):
    """Fingerprint the batch wrapper and any local helpers it references."""
    functions = {n.name: n for n in tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    imports = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                imports[alias.asname or alias.name] = node.module.split(".")[0]
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports[alias.asname or alias.name] = alias.name.split(".")[0]
    if function_name not in functions:
        raise ValueError("Missing cache batch wrapper")
    pending, used, modules = [function_name], set(), set()
    while pending:
        name = pending.pop()
        if name in used:
            continue
        used.add(name)
        names = {n.id for n in ast.walk(functions[name]) if isinstance(n, ast.Name)}
        pending.extend(names.intersection(functions) - used)
        modules.update(imports[n] for n in names if n in imports)
    # Include module-level imports and assignments so changed globals and aliases
    # cannot silently reuse results produced by an older wrapper.
    body = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    body.extend(functions[name] for name in sorted(used))
    return ast.dump(ast.Module(body=body, type_ignores=[])), modules


def source_fingerprint(root, kind):
    """Fingerprint the code used by one cached battle kind.

    Unknown/dynamic imports fall back to all source files for safety.
    """
    root = Path(root)
    files = _source_files(root)
    all_digest = _all_sources_digest(files)
    wrappers = {"combat": ("phase1_balance_benchmark", "_combat_batch"),
                "reference": ("phase1_balance_benchmark", "_reference_batch"),
                "shortlist": ("rune_shortlist_benchmark", "_battle_batch")}
    digest = hashlib.sha256(f"{SCHEMA_VERSION}:{sys.version}:{kind}".encode())
    if kind not in wrappers:
        digest.update(all_digest.encode())
        return digest.hexdigest()
    try:
        module, function = wrappers[kind]
        wrapper_tree = ast.parse(files[module].read_text())
        wrapper, pending = _wrapper_inputs(wrapper_tree, function)
        digest.update(wrapper.encode())
        pending = set(pending) | {"balance_cache"}
        visited = set()
        while pending:
            name = min(pending)
            pending.remove(name)
            if name in visited or name not in files:
                continue
            visited.add(name)
            data = files[name].read_bytes()
            digest.update(name.encode())
            digest.update(data)
            imports = _Imports(name)
            imports.visit(ast.parse(data, filename=str(files[name])))
            if imports.dynamic:
                raise ValueError("Dynamic import")
            pending.update(imports.names - visited)
            if imports.tag_access:
                pending.add("content_tags")
    except (KeyError, OSError, SyntaxError, ValueError):
        digest = hashlib.sha256(f"{SCHEMA_VERSION}:{sys.version}:{kind}:{all_digest}".encode())
    return digest.hexdigest()


def prepare_cache(path):
    """Initialize the cache and fingerprint combat and reference dependencies."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent
    versions = {kind: source_fingerprint(root, kind)
                for kind in ("combat", "reference", "shortlist", "all")}
    with closing(sqlite3.connect(path, timeout=60)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS battles (
            version TEXT NOT NULL, job TEXT NOT NULL, seed INTEGER NOT NULL,
            result TEXT NOT NULL, PRIMARY KEY (version, job, seed))""")
        db.commit()
    return str(path), versions


def cached_batch(cache, identity, seeds, compute):
    """Compute missing seeds only, preserving the caller's seed order."""
    if cache is None:
        return [compute(seed) for seed in seeds]
    path, versions = cache
    kind = identity[0] if isinstance(identity, (list, tuple)) and identity else "all"
    version = versions.get(kind, versions["all"])
    job = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    seeds = list(seeds)
    with closing(sqlite3.connect(path, timeout=60)) as db:
        rows = db.execute("SELECT seed, result FROM battles WHERE version=? AND job=?",
                          (version, job)).fetchall()
        found = {seed: json.loads(value) for seed, value in rows}
        missing = [(seed, compute(seed)) for seed in seeds if seed not in found]
        if missing:
            with db:
                db.executemany("INSERT OR REPLACE INTO battles VALUES (?, ?, ?, ?)",
                               [(version, job, seed, json.dumps(value))
                                for seed, value in missing])
            found.update(missing)
    return [found[seed] for seed in seeds]
