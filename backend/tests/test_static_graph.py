from app.static_graph import merge_edges, static_edges


def pairs(files):
    result = static_edges(files)
    assert result == static_edges(dict(reversed(list(files.items()))))
    return {(e["source_file"], e["target_file"]) for e in result}


def test_python_ast():
    files = {
        "src/pkg/__init__.py": [],
        "src/pkg/api.py": [
            "from . import impl",
            "import pkg.base as other",
            "import json",
            "from pkg.types import T",
        ],
        "src/pkg/impl.py": [],
        "src/pkg/base.py": [],
        "src/pkg/types.py": [],
        "src/pkg/sub/file.py": ["from ..impl import main"],
        "invalid.py": ["import ("],
    }
    assert pairs(files) == {
        ("src/pkg/api.py", "src/pkg/impl.py"),
        ("src/pkg/api.py", "src/pkg/base.py"),
        ("src/pkg/api.py", "src/pkg/types.py"),
        ("src/pkg/sub/file.py", "src/pkg/impl.py"),
    }


def test_ts_js_and_merge():
    files = {
        "lib/a.ts": [
            "import { b } from '../b.js';",
            "export * from './dir';",
            "const d = require('./d');",
            "// import './skip'",
            "const s=\"require('./skip')\";",
        ],
        "b.ts": [],
        "lib/dir/index.tsx": [],
        "lib/d.js": [],
        "lib/skip.ts": [],
    }
    assert pairs(files) == {("lib/a.ts", p) for p in ("b.ts", "lib/dir/index.tsx", "lib/d.js")}
    trace = dict(source_file="lib/a.ts", target_file="b.ts", relation="Calls", finding_ids=["a"])
    edges = merge_edges(
        files,
        [
            trace,
            {**trace, "finding_ids": ["b", "a"]},
            {**trace, "target_file": "lib/skip.ts"},
            {**trace, "target_file": "outside.ts"},
        ],
    )
    assert len(edges) == 4 and edges[0]["finding_ids"] == ["a", "b"]
    assert [e["edge_source"] for e in edges] == [
        "both",
        "static_import",
        "static_import",
        "finding_trace",
    ]


def test_go_rust():
    files = {
        "go.mod": ["module example.org/demo"],
        "main.go": ["import (", '"fmt"', 'x "example.org/demo/sub"', ")"],
        "sub/file.go": [],
        "sub/file_test.go": [],
        "src/lib.rs": ["pub mod widget;"],
        "src/widget/mod.rs": ["use crate::helper::f;"],
        "src/helper.rs": [],
    }
    assert pairs(files) == {
        ("main.go", "sub/file.go"),
        ("src/lib.rs", "src/widget/mod.rs"),
        ("src/widget/mod.rs", "src/helper.rs"),
    }
