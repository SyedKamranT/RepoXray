import re

from unidiff import PatchSet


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
        patches = PatchSet(diff)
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
            for h in patch:
                old = [line.value.rstrip("\r\n") for line in h if not line.is_added]
                i = h.source_start - 1
                if i < 0 or not old or files[path][i : i + len(old)] != old:
                    return ""
            out.append(str(patch).rstrip("\n") + "\n")
        return "".join(out)
    except Exception:
        return ""
