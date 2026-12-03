"""Netlist allow list.

The sim worker holds a byte-identical copy of this file (sim-worker/validate.py);
tests/test_netlist_allowlist.py keeps the two in sync. Standard library only.
"""

_ELEMENT_LETTERS = frozenset("rclvidqbxegfh")
_DOT_CARDS = frozenset({".model", ".subckt", ".ends", ".op", ".ac", ".tran", ".dc", ".save", ".end", ".param"})


def _problem(line: str) -> str | None:
    if any(ord(ch) < 32 or ord(ch) > 126 for ch in line):
        return "contains a control or non-ASCII character"
    if "`" in line or "$(" in line:
        return "contains a shell escape"
    s = line.strip().lower()
    if s.startswith(("*#", "*ng")):
        # ngspice runs "*#" lines as commands and treats a deck starting "*ng_script" as a command script
        return "comment lines may not start with *# or *ng"
    if not s or s.startswith("*"):
        return None
    if s.startswith("."):
        card = s.split()[0]
        return None if card in _DOT_CARDS else f"card {card} is not allowed"
    return None if s[0] in _ELEMENT_LETTERS else f"a line starting with {s[0]!r} is not an allowed element"


def validate_netlist(text: str) -> None:
    """Raise ValueError naming the first line that is not on the allow list."""
    for number, line in enumerate(text.split("\n"), start=1):
        problem = _problem(line)
        if problem:
            raise ValueError(f"line {number}: {problem}")
