import json

from .repo_packer import count

QUESTIONS = {
    "is_real_bug": {
        "type": "noul",
        "instructions": "Based strictly on the provided code snippet and finding description, is this a genuine, actionable defect rather than a harmless pattern or hallucination?",
        "criteria": {
            "true": "Real defect directly supported by the code snippet",
            "false": "False positive, unreachable edge case, mitigated locally, or unsubstantiated",
        },
    },
    "false_positive_risk": {
        "type": "noul",
        "instructions": "Is there a meaningful chance this finding is a false positive caused by missing framework guards or intentional design?",
        "criteria": {
            "true": "Likely intentional or commonly guarded elsewhere",
            "false": "Clearly flawed even with typical framework conventions",
        },
    },
    "impact_score": {
        "type": "score",
        "instructions": "Rate the realistic operational impact if this defect reaches production.",
        "criteria": [
            "Negligible: minor hygiene or low-probability edge case",
            "Moderate: degraded UX, flaky behavior, or localized error",
            "High: outage, data corruption, or significant unauthorized action",
            "Critical: remote compromise, secret/data breach, or complete bypass",
        ],
    },
    "remediation_effort": {
        "type": "score",
        "instructions": "Estimate how much engineering effort is required to safely fix and test this issue.",
        "criteria": [
            "Trivial: one-line or local config change",
            "Small: single function or file change with unit test",
            "Medium: multi-file change or migration needed",
            "Large: architectural redesign or cross-service rollout",
        ],
    },
    "fix_urgency": {
        "type": "choice",
        "instructions": "Assign the recommended triage SLA.",
        "criteria": {
            "block_release": "Must fix immediately before merging or deploying",
            "this_sprint": "High priority fix in the current sprint",
            "backlog": "Schedule for upcoming maintenance",
            "wont_fix_review": "Confirm with owner whether this is acceptable risk",
        },
    },
}


def state_for(f, files):
    path = f["file_path"]
    lines = files.get(path, [])
    i = max(0, f["start_line"] - 41)
    end = min(f["end_line"] + 40, i + 500)
    snippet = "\n".join(f"{j} | {line[:2000]}" for j, line in enumerate(lines[i : max(i, end)], i + 1))
    state = dict(
        finding_summary=(f["title"] + "\n" + f["description"])[:4000],
        category=f["category"],
        severity=f["severity"],
        file_path=path[:1024],
        lines_snippet_with_40_line_context=snippet[:60000],
        related_excerpts_trimmed={
            p: "\n".join(files[p][:80])[:4000] for p in f["related_files"][:10] if p in files
        },
    )
    while count(json.dumps(state, ensure_ascii=False)) > 100000:
        if state["related_excerpts_trimmed"]:
            state["related_excerpts_trimmed"].popitem()
        else:
            text = state["lines_snippet_with_40_line_context"]
            if not text:
                raise ValueError("Calibration metadata exceeds budget")
            state["lines_snippet_with_40_line_context"] = text[: len(text) // 2]
    return state


def validate_distributions(probabilities):
    for field in ("impact_score", "remediation_effort", "fix_urgency"):
        dist = probabilities.get(field)
        expected = set(QUESTIONS[field]["criteria"]) if field == "fix_urgency" else {"0", "1", "2", "3"}
        if (
            not isinstance(dist, dict)
            or set(dist) != expected
            or any(type(x) not in (float, int) or not 0 <= x <= 1 for x in dist.values())
            or abs(sum(dist.values()) - 1) > 0.001
        ):
            raise ValueError("Invalid Snap probability distribution")


def calibrate(f, result):
    a = result["answers"]
    p = a["is_real_bug"]["noul"]
    impact = a["impact_score"]["score"]
    confidence = a["impact_score"]["confidence"]
    values = [
        (p, 1),
        (impact, 3),
        (confidence, 1),
        (a["false_positive_risk"]["noul"], 1),
        (a["remediation_effort"]["score"], 3),
    ]
    if (
        any(type(v) not in (int, float) or not 0 <= v <= limit for v, limit in values)
        or a["fix_urgency"]["choice"] not in QUESTIONS["fix_urgency"]["criteria"]
    ):
        raise ValueError("Invalid calibration")
    verified = f["evidence_verified"]
    probabilities = {k: v["probabilities"] for k, v in a.items() if "probabilities" in v}
    if probabilities:
        validate_distributions(probabilities)
    risk = (0.55 * impact / 3 + 0.45 * p) * [1, 1.15, 1.30][f["agreement_count"] - 1]
    f.update(
        is_real_bug=p,
        false_positive_risk=a["false_positive_risk"]["noul"],
        impact_score=impact,
        impact_confidence=confidence,
        exploitability_impact=impact / 3,
        remediation_effort=a["remediation_effort"]["score"],
        fix_urgency=a["fix_urgency"]["choice"],
        probabilities=probabilities,
        needs_human_review=0.35 <= p <= 0.65 or confidence < 0.60 or not verified,
        composite_risk_score=min(100, round(90 * risk + 5 if verified else 60 * risk)),
    )
