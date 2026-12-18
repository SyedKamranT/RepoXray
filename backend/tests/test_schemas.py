from app.schemas import JUDGE_SCHEMA, PASS_SCHEMA


def check(node):
    if node["type"] == "object":
        assert node["additionalProperties"] is False
        assert set(node["required"]) == set(node["properties"])
        for v in node["properties"].values():
            check(v)
    if node["type"] == "array":
        check(node["items"])


def test_schemas():
    for root in [PASS_SCHEMA, JUDGE_SCHEMA]:
        assert root["type"] == "object"
        check(root)
