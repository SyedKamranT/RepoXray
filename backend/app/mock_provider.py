"""Deterministic UI fixtures. No network or model calls."""

import difflib
import re

from .repo_packer import count
from .schemas import SPECIALISTS


def example(
    files,
    path,
    line,
    title,
    description,
    fix,
    category="reliability",
    severity="medium",
    votes=2,
    related=(),
    replacement=None,
):
    lines = files[path]
    diff = ""
    if replacement is not None:
        after = lines.copy()
        after[line - 1] = replacement
        diff = (
            "\n".join(difflib.unified_diff(lines, after, "a/" + path, "b/" + path, lineterm="")) + "\n"
        )
    return dict(
        title=title,
        category=category,
        severity=severity,
        detected_by=list(SPECIALISTS[-votes:]),
        agreement_count=votes,
        file_path=path,
        start_line=line,
        end_line=line,
        verbatim_excerpt=lines[line - 1],
        related_files=list(related),
        description=description,
        attack_or_failure_scenario=description,
        fix_guidance=fix,
        fix_diff=diff,
        cwe_or_tag=category,
        cross_file_hop_count=len(related),
    )


def examples(files):
    found = []
    seen = set()
    for path, lines in files.items():
        for i, s in enumerate(lines, 1):
            if not s.strip():
                continue

            def add(kind, *args, **kw):
                if kind not in seen:
                    seen.add(kind)
                    found.append(example(files, path, i, *args, **kw))

            if "time.sleep(" in s and any("async def " in x for x in lines[:i]):
                add(
                    "sleep",
                    "Blocking sleep in an async module",
                    "A synchronous wait can stall other work if called on the event loop.",
                    "Use await asyncio.sleep in async functions.",
                    "concurrency",
                    "high",
                    3,
                )
            if re.search(r"(?:TODO|FIXME)\b", s):
                add(
                    "note",
                    "Unresolved implementation note",
                    "A deferred change may leave behavior inconsistent with expectations.",
                    "Confirm the intended behavior and cover it in a focused test.",
                    "contract_drift",
                    votes=1,
                )
            if s.strip() == "except:":
                add(
                    "catch",
                    "Bare exception handler",
                    "Cancel and exit signals can be swallowed by this handler.",
                    "Catch only the expected exceptions.",
                    "logic",
                    "high",
                    3,
                    replacement=s.replace("except:", "except Exception:"),
                )
            if s.rstrip() != s and not path.endswith(".md"):
                add(
                    "space",
                    "Trailing whitespace",
                    "Strict whitespace checks can fail on this line.",
                    "Remove trailing whitespace.",
                    "config_infra",
                    "low",
                    1,
                    replacement=s.rstrip(),
                )
        if len(seen) == 4:
            break
    if not found:
        path = next(iter(files))
        i = next(i for i, s in enumerate(files[path], 1) if s.strip())
        found.append(
            example(
                files,
                path,
                i,
                "Confirm coverage of the entry point",
                "This offline example uses the first non-empty line as a review anchor. It does not establish a defect.",
                "Check expected inputs and outcomes in an integration test.",
                severity="low",
                votes=1,
            )
        )
    return found


def mock_review(packed, fixtures=None):
    findings = fixtures or examples(packed.files)
    edges = []
    for i, f in enumerate(findings, 1):
        f["id"] = f"RX-{i:02}"
        for path in f["related_files"]:
            edges.append(
                dict(
                    source_file=f["file_path"],
                    target_file=path,
                    relation="Related context",
                    finding_ids=[f["id"]],
                )
            )
    rejected = dict(
        title="Module has no dedicated test",
        origin_pass="architecture_drift",
        reason_rejected="A filename alone cannot establish missing coverage. Integration tests may exercise this module.",
    )
    result = dict(
        executive_summary="Illustrative review of "
        + packed.manifest["repo"]
        + ". Citations are checked against the packed files. Votes, grades, probabilities and model usage are simulated.",
        health_grade="C"
        if any(f["severity"] == "high" for f in findings)
        else "B"
        if any(f["severity"] == "medium" for f in findings)
        else "A",
        findings=findings,
        rejected_candidates=[rejected],
        dependency_edges=edges,
    )
    passes = []
    for specialist in SPECIALISTS:
        items = [
            dict(
                temp_id=f["id"],
                **{
                    k: v
                    for k, v in f.items()
                    if k
                    not in ("id", "detected_by", "agreement_count", "fix_diff", "cross_file_hop_count")
                },
            )
            for f in findings
            if specialist in f["detected_by"]
        ]
        if specialist == "architecture_drift":
            items.append({**items[0], "title": rejected["title"], "temp_id": "discarded"})
        passes.append(dict(specialist=specialist, summary="Offline review fixture", findings=items))
    return passes + [result]


def mock_score(f, state):
    p = [0.54, 0.84, 0.97][f["agreement_count"] - 1]
    impact = {"low": 0.5, "medium": 1.4, "high": 2.2, "critical": 2.9}[f["severity"]]
    return dict(
        answers=dict(
            is_real_bug=dict(noul=p),
            false_positive_risk=dict(noul=round(1 - p, 2)),
            impact_score=dict(score=impact, confidence=p),
            remediation_effort=dict(score=0.4 if f["fix_diff"] else 1.6),
            fix_urgency=dict(choice="this_sprint" if impact > 2 else "backlog"),
        ),
        usage=dict(input_tokens=count(str(state))),
    )


def offline_answer(f, prompt):
    ref = f"`{f['file_path']}:{f['start_line']}`"
    if "test" in prompt.lower():
        return f"Regression test plan for {ref}\n\n1. Arrange the condition: {f['attack_or_failure_scenario']}\n2. Exercise the affected behavior and capture the result.\n3. Assert the corrected behavior: {f['fix_guidance']}\n\nRunnable test generation requires a live run."
    if "comment" in prompt.lower():
        return f"**Review suggestion** at {ref}\n\n{f['description']} Could we address this before merging? {f['fix_guidance']}"
    related = " → ".join(f["related_files"] + [ref])
    return f"**{f['title']}**\n\n{related}\n\n{f['description']}\n\n{f['fix_guidance']}"
