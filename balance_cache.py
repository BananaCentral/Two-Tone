"""Persistent, source-versioned cache for independent balance battles."""

import ast
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys

SCHEMA_VERSION = 4


def _balance_values(root):
    """Read only literal tuning data. Unknown code falls back to whole-file hashing."""
    try:
        tree = ast.parse((Path(root) / "balance_parameters.py").read_text())
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            if (not isinstance(node, ast.Assign) or len(node.targets) != 1
                    or not isinstance(node.targets[0], ast.Name)):
                return None
            name = node.targets[0].id
            if name not in {"CHARACTER_STATS", "CHARACTER_TUNING", "RUNE_TUNING"} or name in values:
                return None
            values[name] = ast.literal_eval(node.value)
        if set(values) != {"CHARACTER_STATS", "CHARACTER_TUNING", "RUNE_TUNING"}:
            return None
        stats, kits, runes = values["CHARACTER_STATS"], values["CHARACTER_TUNING"], values["RUNE_TUNING"]
        if not isinstance(stats, dict) or not isinstance(runes, dict):
            return None
        if any(not isinstance(k, str) or not isinstance(v, (tuple, list)) or len(v) != 6
               or any(type(n) is not int for n in v[:5])
               or type(v[5]) not in (int, float) for k, v in stats.items()):
            return None
        if not isinstance(kits, dict) or set(kits) != set(stats):
            return None
        if any(not isinstance(k, str) or not isinstance(v, dict)
               or any(not isinstance(field, str) or type(n) is not int for field, n in v.items())
               for k, v in kits.items()):
            return None
        if not isinstance(runes, dict) or any(not isinstance(k, str) or not isinstance(v, dict) or "cooldown" not in v
               or any(not isinstance(field, str) or type(n) is not int for field, n in v.items())
               for k, v in runes.items()):
            return None
        return values
    except (OSError, SyntaxError, ValueError, TypeError):
        return None


def _scoped_values(values, characters, runes):
    if values is None:
        return None
    stats, kits, tuning = values["CHARACTER_STATS"], values["CHARACTER_TUNING"], values["RUNE_TUNING"]
    # Unknown IDs use the complete data so additions cannot produce stale hits.
    if any(n not in stats for n in characters) or any(n not in tuning for n in runes):
        return values
    return {"characters": {n: (stats[n], kits[n]) for n in sorted(set(characters))},
            "runes": {n: tuning[n] for n in sorted(set(runes))}}


def _source_files(root):
    return {path.stem: path for path in root.glob("*.py")
            if not path.name.startswith("test_")}


def _all_sources_digest(files):
    digest = hashlib.sha256()
    for name, path in sorted(files.items()):
        digest.update(name.encode())
        digest.update(path.read_bytes())
    root = next(iter(files.values())).parent if files else None
    if root:
        digest.update(_native_digest(root))
    return digest.hexdigest()


def _native_digest(root):
    """Invalidate cached results when the optional native code changes."""
    digest = hashlib.sha256()
    digest.update(str(bool(os.environ.get("TWOTONE_DISABLE_NATIVE"))).encode())
    source = root / "twotone_fast.c"
    if source.exists():
        digest.update(source.read_bytes())
    for pattern in ("_twotone_fast*.so", "_twotone_fast*.pyd"):
        for binary in sorted(root.glob(pattern)):
            digest.update(binary.name.encode())
            digest.update(binary.read_bytes())
    return digest.digest()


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


def source_fingerprint(root, kind, *, files=None, all_digest=None):
    """Fingerprint the code used by one cached battle kind.

    Unknown/dynamic imports fall back to all source files for safety.
    """
    root = Path(root)
    files = _source_files(root) if files is None else files
    all_digest = _all_sources_digest(files) if all_digest is None else all_digest
    wrappers = {"win_only_v1": ("rune_shortlist_benchmark", "_battle_batch"),
                "win_only_v2": ("rune_shortlist_benchmark", "_battle_batch")}
    digest = hashlib.sha256(f"{SCHEMA_VERSION}:{sys.version}:{kind}".encode())
    digest.update(_native_digest(root))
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
            if name == "balance_parameters" and kind == "win_only_v2" and _balance_values(root) is not None:
                digest.update(b"scoped-literal-balance-values-v1")
            else:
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


def prepare_cache(path, *, source_root=None):
    """Initialize the cache and fingerprint battle dependencies."""
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(source_root) if source_root else Path(__file__).resolve().parent
    files = _source_files(root)
    all_digest = _all_sources_digest(files)
    versions = {kind: source_fingerprint(root, kind, files=files, all_digest=all_digest)
                for kind in ("win_only_v1", "win_only_v2", "all")}
    versions["balance_values"] = _balance_values(root)
    with closing(sqlite3.connect(path, timeout=60)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS battles (
            version TEXT NOT NULL, job TEXT NOT NULL, seed INTEGER NOT NULL,
            result TEXT NOT NULL, PRIMARY KEY (version, job, seed))""")
        db.commit()
    return str(path), versions


def cached_batch(cache, identity, seeds, compute, *, balance_scope=None):
    """Compute missing seeds only, preserving the caller's seed order."""
    if cache is None:
        return [compute(seed) for seed in seeds]
    path, versions = cache
    kind = identity[0] if isinstance(identity, (list, tuple)) and identity else "all"
    version = versions.get(kind, versions["all"])
    if kind == "win_only_v2":
        values = versions.get("balance_values")
        scoped = (_scoped_values(values, *balance_scope) if balance_scope
                  else values)
        identity = [identity, scoped]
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

