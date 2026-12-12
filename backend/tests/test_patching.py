from app.agent.patching import PatchApplyError, apply_patch, replace_function

SOURCE = """
import sqlite3

def collection_total(conn, as_of):
    total = 0
    return total


def other():
    return 1
"""

DECORATED = """
def outer():
    return 0

@wrap
def collection_total(conn, as_of):
    return 1
"""


def test_replace_function_keeps_the_rest_of_the_file():
    updated = replace_function(SOURCE, "collection_total", "def collection_total(conn, as_of):\n    return 1650\n")
    assert "return 1650" in updated
    assert "def other()" in updated
    assert "import sqlite3" in updated
    assert updated.count("def collection_total") == 1


def test_replace_includes_decorator_lines():
    updated = replace_function(DECORATED, "collection_total", "def collection_total(conn, as_of):\n    return 2\n")
    assert "@wrap" not in updated
    assert "def outer()" in updated
    assert "return 2" in updated


def test_small_file_falls_back_to_whole_source():
    small = "x = 1\n"
    updated = apply_patch(small, function_name="missing", new_function="def missing():\n    return 1\n", new_source="y = 2\n")
    assert updated.strip() == "y = 2"


def test_large_missing_function_is_rejected():
    large = "\n".join(f"x{i} = {i}" for i in range(160)) + "\n"
    try:
        apply_patch(large, function_name="missing", new_function="def missing():\n    return 1\n", new_source="y = 2\n")
    except PatchApplyError:
        return
    raise AssertionError("expected PatchApplyError")


def test_missing_function_does_not_replace_the_file():
    small = "def other():\n    return 1\n"
    try:
        apply_patch(small, function_name="missing", new_function="def missing():\n    return 2\n")
    except PatchApplyError:
        return
    raise AssertionError("named function must not wipe a small file")
