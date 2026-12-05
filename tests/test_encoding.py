"""Guard against the Windows encoding bug.

On Linux and macOS, open(path, "w") writes UTF-8. On Windows it writes the
system code page, usually cp1252, which cannot represent the arrows the
adaptive-path column uses. A whole ladder run crashed at the very last step
with UnicodeEncodeError on a machine where every other step worked.

Found by running on a real Windows laptop, not here. Hence this test.
"""
import ast
import pathlib

SRC = sorted(pathlib.Path("vtf").glob("*.py"))


def _bare_opens(tree):
    """Calls to the builtin open() in text mode with no encoding given.

    Parsed rather than pattern-matched: a regex cannot see past the nested
    brackets in open(os.path.join(a, b), "w", encoding="utf-8").
    """
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "open"):
            continue                       # Image.open is an Attribute, so skipped
        kw = {k.arg for k in node.keywords}
        mode = ""
        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
            mode = str(node.args[1].value)
        for k in node.keywords:
            if k.arg == "mode" and isinstance(k.value, ast.Constant):
                mode = str(k.value.value)
        if "b" in mode:                    # binary: encoding does not apply
            continue
        if "encoding" not in kw:
            out.append(node.lineno)
    return out


def test_every_text_open_sets_encoding():
    offenders = []
    for path in SRC:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        offenders += [f"{path}:{n}" for n in _bare_opens(tree)]
    assert not offenders, (
        "these opens fall back to the platform default encoding and will crash "
        "on Windows for non-ASCII content: " + ", ".join(offenders))


def test_the_check_would_catch_a_bare_open():
    """A control: the detector must actually detect."""
    bad = ast.parse('open("x.txt", "w").write("▲")')
    good = ast.parse('open("x.txt", "w", encoding="utf-8").write("▲")')
    binary = ast.parse('open("x.png", "rb").read()')
    assert _bare_opens(bad) and not _bare_opens(good) and not _bare_opens(binary)


def test_the_adaptive_arrows_are_still_non_ascii():
    """If the arrows were ever removed, the bug could creep back unnoticed."""
    src = pathlib.Path("vtf/report78.py").read_text(encoding="utf-8")
    assert "▲" in src and "▼" in src


def test_reports_round_trip_as_utf8(tmp_path):
    from vtf.pipeline import build
    from vtf.report import build_report
    build(13, per_kind=1, scenes=1, out_dir=str(tmp_path))
    out = tmp_path / "report.html"
    build_report(str(tmp_path), str(out))
    assert "Visual Task Factory" in out.read_text(encoding="utf-8")
