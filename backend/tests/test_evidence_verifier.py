import pytest

from app.evidence_verifier import verify


@pytest.mark.parametrize(
    "snippet,a,b,expected",
    [
        ("  x = 1\ny()", 1, 2, True),
        ("x  = 1", 1, 1, True),
        ("x = 2", 1, 1, False),
        ("y()", 0, 2, False),
        ("y()", 2, 3, False),
    ],
)
def test_verify(snippet, a, b, expected):
    f = dict(file_path="a", start_line=a, end_line=b, verbatim_excerpt=snippet, related_files=[])
    assert verify(f, {"a": ["  x = 1", "y()"]})[0] is expected
    assert not verify(f, {})[0]
