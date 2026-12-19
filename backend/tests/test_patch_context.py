import subprocess

from app.evidence_verifier import safe_patch


def test_restore_git_context(tmp_path):
    source = ["start", "old", "middle", "next", "old2", "end"]
    (tmp_path / "code.txt").write_bytes(("\n".join(source) + "\n").encode())
    diff = "--- a/code.txt\n+++ b/code.txt\n@@ -2,1 +2,2 @@\n-old\n+one\n+two\n@@ -5,1 +6,1 @@\n-old2\n+three"
    finding = {"fix_diff": diff, "evidence_verified": True}
    patch = safe_patch(finding, {"code.txt": source})
    assert patch == safe_patch({**finding, "fix_diff": patch}, {"code.txt": source})
    subprocess.run(["git", "apply", "-"], input=patch.encode(), cwd=tmp_path, check=True)
    assert (tmp_path / "code.txt").read_text().splitlines() == [
        "start",
        "one",
        "two",
        "middle",
        "next",
        "three",
        "end",
    ]
    assert not safe_patch(finding, {"code.txt": ["incorrect"]})
    assert not safe_patch({**finding, "evidence_verified": False}, {"code.txt": source})
