import json
from types import SimpleNamespace

import pytest

from app import ablation, prompts
from app.repo_packer import Packed
from scripts import precompute_showcase as showcase


async def test_resume_uses_exact_packed_input(monkeypatch, tmp_path):
    repo = "https://github.com/example/library"
    output = tmp_path / "library.json"
    args = SimpleNamespace(
        branch="", checkpoint_dir=tmp_path / "checkpoints", with_ablation=True, compile_top_semgrep=0
    )
    packed = Packed("original", {}, {"commit": "1234567", "tokens": 12000})
    calls = []

    async def review(rid, load, key, emit, **kwargs):
        calls.append("review")
        return dict(
            run_id=rid,
            mode="live",
            manifest=load().manifest,
            findings=[],
            telemetry={"verified_pct": 100},
            history_tokens=100,
            pass4_response_id="private-history",
        )

    async def baseline(run, source, key, elapsed):
        calls.append("baseline")
        assert source.prefix == "original"
        if calls.count("baseline") == 1:
            raise TimeoutError
        return {"baseline_finding_count": 0}

    monkeypatch.setattr(showcase, "KEY", "test-credential")
    monkeypatch.setattr(showcase, "from_github", lambda *_: packed)
    monkeypatch.setattr(showcase, "audit", review)
    monkeypatch.setattr(showcase, "measure", baseline)
    with pytest.raises(TimeoutError):
        await showcase.generate(repo, output, args)
    assert not output.exists()
    packed.prefix = "modified"
    with pytest.raises(ValueError, match="Mismatch"):
        await showcase.generate(repo, output, args)
    packed.prefix = "original"
    await showcase.generate(repo, output, args)
    assert calls == ["review", "baseline", "baseline"]
    text = output.read_text(encoding="utf-8")
    assert "private-history" not in text and "history_tokens" not in text
    assert json.loads(text)["ablation_metrics"]["baseline_finding_count"] == 0
    output.unlink()
    await showcase.generate(repo, output, args)
    assert calls == ["review", "baseline", "baseline"]


def test_reject_credential_before_write(monkeypatch, tmp_path):
    monkeypatch.setattr(showcase, "KEY", "test-credential")
    with pytest.raises(ValueError, match="Credential"):
        showcase.save(tmp_path / "review.private", {"nested": ["test-credential"]})
    assert not list(tmp_path.iterdir())


async def test_baseline_uses_same_prefix_and_cache_key(monkeypatch):
    packed = Packed("numbered snapshot\n", {}, {})
    calls = []

    class Engine:
        def __init__(self, key):
            pass

        async def analyze_long_context(self, **kwargs):
            calls.append(kwargs)
            return dict(
                parsed={"summary": "No findings", "findings": []},
                usage=dict(input_tokens=100, cached_tokens=80, output_tokens=15, reasoning_tokens=4),
            )

        async def close(self):
            pass

    monkeypatch.setattr(ablation, "SubQEngine", Engine)
    run = dict(
        run_id="example",
        rejected_candidates=[],
        findings=[],
        telemetry=dict(candidate_count=0, verified_pct=None, cache_hit=75, cost=0.01),
    )
    result = await ablation.measure(run, packed, "test-credential", 10)
    assert len(calls) == 1
    call = calls[0]
    assert call["instructions"] == prompts.SHARED
    assert call["user_input"].startswith(packed.prefix + "\n\nEND SNAPSHOT\n")
    assert call["cache_key"] == "repoxray:example"
    assert "previous_response_id" not in call
    assert result["baseline_usage"]["cached_tokens"] == 80
    assert result["baseline_evidence_verified_pct"] is None
