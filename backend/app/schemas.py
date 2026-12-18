from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

Specialist = Literal["security", "logic_concurrency", "architecture_drift"]
SPECIALISTS = ("security", "logic_concurrency", "architecture_drift")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Citation(Strict):
    title: str
    category: Literal[
        "security",
        "concurrency",
        "logic",
        "contract_drift",
        "performance",
        "reliability",
        "config_infra",
    ]
    severity: Literal["critical", "high", "medium", "low"]
    file_path: str
    start_line: int
    end_line: int
    verbatim_excerpt: str
    related_files: list[str]
    description: str
    attack_or_failure_scenario: str
    fix_guidance: str
    cwe_or_tag: str


class Candidate(Citation):
    temp_id: str


class PassFindings(Strict):
    specialist: Specialist
    summary: str
    findings: list[Candidate]


class Finding(Citation):
    id: str
    detected_by: list[Specialist]
    agreement_count: int
    fix_diff: str
    cross_file_hop_count: int

    @model_validator(mode="after")
    def validate_votes(self):
        if (
            not self.detected_by
            or len(set(self.detected_by)) != self.agreement_count
            or len(self.detected_by) != self.agreement_count
        ):
            raise ValueError("Inconsistent consensus votes")
        return self


class Rejection(Strict):
    title: str
    origin_pass: str
    reason_rejected: str


class Edge(Strict):
    source_file: str
    target_file: str
    relation: str
    finding_ids: list[str]


class Consensus(Strict):
    executive_summary: str
    health_grade: Literal["A", "B", "C", "D", "F"]
    findings: list[Finding]
    rejected_candidates: list[Rejection]
    dependency_edges: list[Edge]

    @model_validator(mode="after")
    def unique_ids(self):
        if len({f.id for f in self.findings}) != len(self.findings) or len(self.findings) > 30:
            raise ValueError("Invalid finding IDs or count")
        return self


def schema(model):
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def inline(obj):
        if isinstance(obj, dict):
            if "$ref" in obj:
                return inline(defs[obj["$ref"].split("/")[-1]])
            return {k: inline(v) for k, v in obj.items() if k != "title" or isinstance(v, dict)}
        return obj

    return inline(raw)


PASS_SCHEMA = schema(PassFindings)
JUDGE_SCHEMA = schema(Consensus)
