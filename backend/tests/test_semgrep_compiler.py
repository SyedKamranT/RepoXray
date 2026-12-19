import json
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from app import main
from app import semgrep_compiler as compiler

VALID = """rules:
- id: repoxray-f1
  languages: [python]
  severity: WARNING
  message: Use async sleep
  pattern: time.sleep(...)
"""


def test_yaml_fallback(monkeypatch):
    monkeypatch.setattr(compiler.shutil, "which", lambda exe: None)
    assert compiler.validate_rule(VALID) == "yaml_schema_check"
    assert compiler.parse_rule(VALID.replace("  pattern:", "  patterns:\n    - pattern:"))[
        "languages"
    ] == ["python"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "malformed: [",
        "rules: []",
        "rules: [1]",
        VALID.replace("pattern:", "x-pattern:"),
        VALID.replace("WARNING", "bad"),
        VALID + "  id: overwrite\n",
        VALID + "  fix: replace\n",
        VALID.replace("time.sleep(...)", ""),
        "!!python/object/apply:os.system []",
        "rules: &x [*x]",
    ],
)
def test_invalid(text):
    with pytest.raises(compiler.InvalidRule):
        compiler.parse_rule(text)


def test_cli(monkeypatch):
    monkeypatch.setattr(compiler.shutil, "which", lambda exe: "semgrep")

    def command(cmd, **options):
        assert cmd[:3] == ["semgrep", "--validate", "--config"]
        assert "SUBQ_API_KEY" not in options["env"]
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(compiler.subprocess, "run", command)
    assert compiler.validate_rule(VALID) == "semgrep_cli"
    monkeypatch.setattr(compiler.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1))
    with pytest.raises(compiler.InvalidRule):
        compiler.validate_rule(VALID)


async def test_compilation_recovery(monkeypatch):
    monkeypatch.setattr(compiler.shutil, "which", lambda exe: None)
    calls = []

    class Limited:
        def __init__(self, key):
            pass

        async def analyze_long_context(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise compiler.OutputLimit({})
            return dict(
                parsed=dict(
                    rule_id="different",
                    language="py",
                    severity="INFO",
                    message="short",
                    yaml_content=VALID,
                    explanation="Use asynchronous sleep",
                    enforceability="medium",
                )
            )

        async def close(self):
            pass

    monkeypatch.setattr(compiler, "SubQEngine", Limited)
    run = dict(mode="live", pass4_response_id="judge", run_id="r", history_tokens=1000)
    finding = dict(id="F2", file_path="a.py", verbatim_excerpt="time.sleep(1)", evidence_verified=True)
    r = await compiler.compile_rule(run, finding, "test-credential")
    assert [c["max_output_tokens"] for c in calls] == [32768, 65536]
    assert all(c["previous_response_id"] == "judge" for c in calls)
    assert compiler.parse_rule(r["yaml_content"])["id"] == r["rule_id"] == "repoxray-f2"
    assert r["language"] == "python" and r["message"] == "Use async sleep" and r["severity"] == "WARNING"


def test_rule_api_and_cache(tmp_path, monkeypatch):
    monkeypatch.delenv("REPOXRAY_DB", raising=False)
    monkeypatch.setattr(main, "store", main.Store(tmp_path))
    monkeypatch.setattr(main.cfg, "KEY", "test-credential")
    monkeypatch.setattr(compiler.shutil, "which", lambda exe: None)
    calls = []

    class Engine:
        def __init__(self, key):
            assert key == "test-credential"

        async def analyze_long_context(self, **kwargs):
            calls.append(kwargs)
            return dict(
                parsed=dict(
                    rule_id="repoxray-f1",
                    language="python",
                    severity="WARNING",
                    message="Use async sleep",
                    yaml_content=VALID,
                    explanation="Check blocking wait",
                    enforceability="medium",
                )
            )

        async def close(self):
            pass

    monkeypatch.setattr(compiler, "SubQEngine", Engine)
    run = dict(
        run_id="r",
        mode="live",
        status="completed",
        pass4_response_id="judge",
        history_tokens=500,
        findings=[
            dict(id="f1", file_path="app.py", evidence_verified=True, verbatim_excerpt="time.sleep(2)"),
            dict(id="f2", evidence_verified=False),
        ],
    )

    async def lookup(request, rid):
        return run

    monkeypatch.setattr(main, "lookup", lookup)
    with TestClient(main.app) as client:
        url = "/api/runs/r"
        assert client.get(url + "/export/semgrep").status_code == 409
        assert client.post(url + "/findings/f2/semgrep").status_code == 409
        for _ in range(2):
            assert (
                client.post(url + "/findings/f1/semgrep").json()["validation_method"]
                == "yaml_schema_check"
            )
        assert len(calls) == 1 and calls[0]["previous_response_id"] == "judge"
        assert calls[0]["cache_key"] == "repoxray:r" and calls[0]["instructions"]
        assert yaml.safe_load(client.get(url + "/export/semgrep").text) == yaml.safe_load(VALID)
        assert "test-credential" not in json.dumps(client.get(url).json())
    assert b"test-credential" not in (tmp_path / "runs.sqlite").read_bytes()
