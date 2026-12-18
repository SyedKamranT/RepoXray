import json
from urllib.parse import quote


def public(run):
    return {k: v for k, v in run.items() if k not in ("pass4_response_id", "history_tokens")}


def summary(r):
    f = r.get("findings", [])
    m = r.get("manifest", {})
    progress = r.get("progress", {})
    counts = progress.get("counts", {})
    t = r.get("telemetry") or progress.get("telemetry") or {}
    return dict(
        run_id=r["run_id"],
        repo=m.get("repo", r.get("repo", "Repository")),
        tokens=m.get("tokens", counts.get("tokens", 0)),
        files=m.get("files_included", counts.get("included", 0)),
        count=len(f),
        consensus=sum(x["agreement_count"] == 3 for x in f),
        verified=t.get("verified_pct"),
        grade=r.get("health_grade"),
        cost=t.get("cost"),
        status=r["status"],
        created_at=r["created_at"],
        mode=r["mode"],
    )


def sarif(run):
    rules = {}
    results = []
    for f in run["findings"]:
        rule = "repoxray/" + f["category"]
        rules[rule] = dict(id=rule, shortDescription={"text": f["category"].replace("_", " ")})
        item = dict(
            ruleId=rule,
            level={"critical": "error", "high": "error", "medium": "warning", "low": "note"}[
                f["severity"]
            ],
            message={"text": f["title"] + ": " + f["description"] + " " + f["fix_guidance"]},
            properties=dict(
                evidenceVerified=f["evidence_verified"],
                agreement=f["agreement_count"],
                risk=f["composite_risk_score"],
            ),
        )
        if f["evidence_verified"]:
            item["locations"] = [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": quote(f["file_path"])},
                        "region": {"startLine": f["start_line"], "endLine": f["end_line"]},
                    }
                }
            ]
        else:
            item["level"] = "note"
            item["message"]["text"] = "Unverified: " + item["message"]["text"]
        results.append(item)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            dict(tool={"driver": {"name": "RepoXray", "rules": list(rules.values())}}, results=results)
        ],
    }


def export(run, fmt):
    if fmt == "sarif":
        return json.dumps(sarif(run), indent=2), "application/sarif+json", "sarif"
    if fmt == "json":
        return json.dumps(public(run), indent=2), "application/json", "json"
    if fmt == "patch":
        return "".join(dict.fromkeys(f["fix_diff"] for f in run["findings"])), "text/x-diff", "patch"
    m = run["manifest"]
    lines = [
        f"# RepoXray: {m['repo']} @ {m['commit']}",
        run["executive_summary"],
        f"Grade {run['health_grade']} | {m['files_included']} files | {m['tokens']:,} tokens",
    ]
    for f in run["findings"]:
        lines.extend(
            [
                f"## {f['severity'].title()}: {f['title']}",
                f"`{f['file_path']}:{f['start_line']}-{f['end_line']}` | {f['agreement_count']}/3 | Evidence: {f['match']} | Risk: {f['composite_risk_score']}/100",
                f["description"],
                "**Recommendation:** " + f["fix_guidance"],
            ]
        )
    return "\n\n".join(lines) + "\n", "text/markdown", "md"
