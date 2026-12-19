"""Best-effort imports over included files only. Never load repository code."""

import ast
import posixpath as posix
import re
import warnings
from collections import defaultdict

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
# Strip comments and skip string literals as complete tokens. Relative
# specifiers are recognized only after an import, export-from or require.
LEX = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|`(?:\\.|[^`\\])*`|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[\w$]+|[^\s]"""
)


def js_paths(text):
    tokens = [t for t in LEX.findall(text) if not t.startswith(("//", "/*"))]
    for i, t in enumerate(tokens):
        if not t.startswith(("'./", '"./', "'../", '"../')):
            continue
        if (i and tokens[i - 1] in ("from", "import")) or (
            i >= 2 and tokens[i - 1] == "(" and tokens[i - 2] in ("require", "import")
        ):
            yield t[1:-1]


def python_paths(path, text, files):
    folder = posix.dirname(path)
    root = folder
    while root and posix.join(root, "__init__.py") in files:
        root = posix.dirname(root)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        relative = getattr(node, "level", 0)
        bases = [root, "", "src"]
        if relative:
            if relative > len(folder.split("/")) or not folder:
                continue
            bases = ["/".join(folder.split("/")[: len(folder.split("/")) - relative + 1])]
        for alias in node.names:
            names = [alias.name]
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}", node.module] if node.module else [alias.name]
            candidates = (
                posix.join(base, name.replace(".", "/")) + ext
                for name in names
                for base in bases
                for ext in (".py", "/__init__.py", ".pyi")
            )
            if target := next((p for p in candidates if p in files), None):
                yield target


def static_edges(files):
    modules = {}
    packages = defaultdict(list)
    pairs = set()
    for p, lines in files.items():
        if posix.basename(p) == "go.mod":
            if m := re.search(r"(?m)^module\s+(\S+)", "\n".join(lines)):
                modules[m[1]] = posix.dirname(p)
        if p.endswith(".go") and not p.endswith("_test.go"):
            packages[posix.dirname(p)].append(p)

    def resolve(path, text):
        folder = posix.dirname(path)
        if path.endswith((".py", ".pyi")):
            yield from python_paths(path, text, files)
        elif path.endswith(JS_EXT):
            for spec in js_paths(text):
                base = posix.normpath(posix.join(folder, spec))
                stem, ext = posix.splitext(base)
                choices = [base] + [base + s for s in JS_EXT]
                if ext in (".js", ".jsx", ".mjs", ".cjs"):
                    choices.extend(stem + s for s in (".ts", ".tsx", ".mts", ".cts"))
                choices.extend(base + "/index" + s for s in JS_EXT)
                if target := next((p for p in choices if p in files), None):
                    yield target
        elif path.endswith(".go"):
            for block in re.findall(r"(?m)^\s*import\s+(\([^)]*\)|[^\n]+)", text):
                for spec in re.findall(r'"([^"\s]+)"', re.sub(r"//[^\n]*", "", block)):
                    for module, root in modules.items():
                        if spec == module or spec.startswith(module + "/"):
                            dest = posix.join(root, spec[len(module) :].lstrip("/")).rstrip("/")
                            yield from packages.get(dest, ())
        elif path.endswith(".rs"):
            root = (
                path.rpartition("/src/")[0] + "/src"
                if "/src/" in path
                else ("src" if path.startswith("src/") else "")
            )
            here = folder if posix.basename(path) in ("mod.rs", "main.rs", "lib.rs") else path[:-3]
            for decl in re.finditer(r"(?m)^\s*(?:pub(?:\(\w+\))?\s+)?(mod|use)\s+([\w:]+)\s*;", text):
                parts = decl[2].split("::")
                base = here
                if parts[0] == "crate":
                    base = root
                    parts.pop(0)
                elif parts[0] == "self":
                    parts.pop(0)
                while parts and parts[0] == "super":
                    parts.pop(0)
                    base = posix.dirname(base)
                while parts:
                    prefix = posix.join(base, *parts)
                    target = next((prefix + x for x in (".rs", "/mod.rs") if prefix + x in files), None)
                    if target:
                        yield target
                        break
                    parts.pop()

    for path, lines in files.items():
        if path.endswith((*JS_EXT, ".go", ".rs", ".py", ".pyi")):
            for target in resolve(path, "\n".join(lines)):
                if target != path:
                    pairs.add((path, target))
    return [
        dict(
            source_file=s, target_file=t, relation="Imports", finding_ids=[], edge_source="static_import"
        )
        for s, t in sorted(pairs)
    ]


def merge_edges(files, traces):
    merged = {(e["source_file"], e["target_file"]): e for e in static_edges(files)}
    for trace in traces:
        pair = (trace["source_file"], trace["target_file"])
        if any(p not in files for p in pair):
            continue
        prior = merged.get(pair, {})
        merged[pair] = {
            **trace,
            "finding_ids": sorted(set(prior.get("finding_ids", []) + trace["finding_ids"])),
            "edge_source": "both"
            if prior.get("edge_source") in ("both", "static_import")
            else "finding_trace",
        }
    return [merged[k] for k in sorted(merged)]
