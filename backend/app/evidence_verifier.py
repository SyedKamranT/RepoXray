import re

from unidiff import PatchSet
from unidiff.patch import Line


def verify(f, files):
    lines = files.get(f["file_path"], [])
    start, end = f["start_line"], f["end_line"]
    if not 1 <= start <= end <= len(lines):
        return False, "Path or range outside snapshot"
    if any(p not in files for p in f["related_files"]):
        return False, "Missing related file"
    source = "\n".join(lines[start - 1 : end])
    excerpt = f["verbatim_excerpt"].replace("\r\n", "\n")
    if not excerpt.strip():
        return False, "Empty excerpt"
    if source == excerpt:
        return True, "Exact"

    def normalize(s):
        return [re.sub(r"[ \t]+", " ", v.strip()) for v in s.split("\n")]

    if normalize(source) == normalize(excerpt):
        return True, "Whitespace normalized"
    return False, "Excerpt mismatch"


def safe_patch(f, files):
    """Only export plain text patches matching known paths and original lines."""
    diff = f["fix_diff"]
    if not diff or not f["evidence_verified"] or not diff.startswith("--- a/"):
        return ""
    try:
        patches = PatchSet(diff.rstrip("\n") + "\n")
        if not patches:
            return ""
        out = []
        for patch in patches:
            path = patch.path
            if (
                not patch
                or patch.patch_info
                or path not in files
                or patch.source_file != "a/" + path
                or patch.target_file != "b/" + path
            ):
                return ""
            previous_end = 0
            for j, h in enumerate(patch):
                old = [line.value.rstrip("\r\n") for line in h if not line.is_added]
                i = h.source_start - 1
                end = i + len(old)
                lines = files[path]
                if i < previous_end or not old or lines[i:end] != old:
                    return ""
                # Git interprets missing edge context as a file boundary. Supply
                # unchanged neighboring lines without altering any proposed edit.
                if not h[0].is_context and i > previous_end and h.target_start > 1:
                    h.insert(0, Line(lines[i - 1] + "\n", " "))
                    h.source_start -= 1
                    h.target_start -= 1
                    h.source_length += 1
                    h.target_length += 1
                next_start = patch[j + 1].source_start - 1 if j + 1 < len(patch) else len(lines)
                if not h[-1].is_context and end < next_start and end < len(lines):
                    h.append(Line(lines[end] + "\n", " "))
                    h.source_length += 1
                    h.target_length += 1
                    end += 1
                previous_end = end
            out.append(str(patch).rstrip("\n") + "\n")
        return "".join(out)
    except Exception:
        return ""
