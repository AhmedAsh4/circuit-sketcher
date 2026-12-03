"""Parser for ngspice ASCII raw files. Pure functions, no I/O."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Plot:
    name: str
    complex: bool
    variables: tuple[str, ...]
    data: dict[str, list[complex]]


@dataclass(frozen=True)
class SimResult:
    op: dict[str, float] | None
    ac: Plot | None
    tran: Plot | None


def _value(token: str, is_complex: bool) -> complex:
    if is_complex:
        re_part, _, im_part = token.partition(",")
        return complex(float(re_part), float(im_part))
    return complex(float(token), 0.0)


def _parse_block(lines: list[str], i: int) -> tuple[Plot, int]:
    """Parse one plot starting after its `Title:` line. Returns the plot and the next line index."""
    header: dict[str, str] = {}
    while lines[i].strip() != "Variables:":
        key, _, value = lines[i].partition(":")
        header[key.strip()] = value.strip()
        i += 1
    n_vars, n_points = int(header["No. Variables"]), int(header["No. Points"])
    i += 1
    names = []
    for _ in range(n_vars):
        names.append(lines[i].split()[1].lower())
        i += 1
    if lines[i].strip() != "Values:":
        raise ValueError("expected a Values: section")
    i += 1
    is_complex = "complex" in header.get("Flags", "").lower()
    data: dict[str, list[complex]] = {name: [] for name in names}
    for _ in range(n_points):
        for k, name in enumerate(names):
            tokens = lines[i].split()
            data[name].append(_value(tokens[1] if k == 0 else tokens[0], is_complex))
            i += 1
    return Plot(name=header["Plotname"], complex=is_complex, variables=tuple(names), data=data), i


def parse_raw_ascii(text: str) -> list[Plot]:
    """Parse every plot in an ASCII raw file. Raises ValueError if the file is cut short or malformed."""
    lines = text.splitlines()
    plots: list[Plot] = []
    i = 0
    while i < len(lines):
        if not lines[i].startswith("Title:"):
            i += 1
            continue
        try:
            plot, i = _parse_block(lines, i + 1)
        except (IndexError, KeyError, ValueError) as err:
            raise ValueError(f"the simulator output is cut short or malformed: {err!r}") from None
        plots.append(plot)
    return plots


def _op_key(name: str) -> str:
    """ngspice names saved device currents `i(@d_d1[id])`; the op dict uses the bare `@d_d1[id]`."""
    return name[2:-1] if name.startswith("i(@") and name.endswith(")") else name


def sim_result(plots: list[Plot]) -> SimResult:
    def find(label: str) -> Plot | None:
        return next((p for p in plots if label in p.name), None)

    op = find("Operating Point")
    return SimResult(
        op={_op_key(name): values[0].real for name, values in op.data.items()} if op else None,
        ac=find("AC Analysis"),
        tran=find("Transient Analysis"),
    )
