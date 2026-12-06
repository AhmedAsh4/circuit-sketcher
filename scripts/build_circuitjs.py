"""Build CircuitJS1 from source at the pinned ref and copy it to web/public/circuitjs/.

Steps: fetch the ref into build/circuitjs-src/, apply our one patch, run `npm ci` and
`npm run build` in ts/, then copy the build plus the license, notice and patch.
Exits non-zero if the patch does not apply or the entry HTML is missing.
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THIRD_PARTY = ROOT / "third_party" / "circuitjs"
SRC = ROOT / "build" / "circuitjs-src"
OUT = ROOT / "web" / "public" / "circuitjs"
PATCH = THIRD_PARTY / "remove-dropbox.patch"


def read_version() -> tuple[str, str, str]:
    url, ref, entry = THIRD_PARTY.joinpath("VERSION").read_text(encoding="utf-8").split()[:3]
    return url, ref, entry


def run(*args: str, cwd: Path) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, cwd=cwd, check=True)


def fetch(url: str, ref: str) -> None:
    git = shutil.which("git") or sys.exit("git not found")
    if not (SRC / ".git").is_dir():
        SRC.mkdir(parents=True, exist_ok=True)
        run(git, "init", "-q", cwd=SRC)
        run(git, "remote", "add", "origin", url, cwd=SRC)
    # LF everywhere, so the patch applies the same way on Windows and Linux.
    run(git, "config", "core.autocrlf", "false", cwd=SRC)
    run(git, "fetch", "-q", "--depth", "1", "origin", ref, cwd=SRC)
    run(git, "checkout", "-q", "-f", "FETCH_HEAD", cwd=SRC)
    run(git, "reset", "-q", "--hard", "FETCH_HEAD", cwd=SRC)
    result = subprocess.run([git, "apply", str(PATCH)], cwd=SRC)
    if result.returncode != 0:
        sys.exit(f"the patch {PATCH.name} does not apply to {ref}")


def build() -> None:
    npm = shutil.which("npm") or sys.exit("npm not found")
    run(npm, "ci", "--no-audit", "--no-fund", cwd=SRC / "ts")
    run(npm, "run", "build", cwd=SRC / "ts")


def copy_out(entry: str) -> None:
    dist = SRC / "ts" / "dist"
    if not (dist / entry).is_file():
        sys.exit(f"the build has no entry file {entry}")
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(dist, OUT)
    for extra in (SRC / "COPYING.txt", THIRD_PARTY / "NOTICE.md", PATCH, THIRD_PARTY / "VERSION"):
        shutil.copy2(extra, OUT / extra.name)
    print(f"CircuitJS copied to {OUT}")


def main() -> None:
    url, ref, entry = read_version()
    fetch(url, ref)
    build()
    copy_out(entry)


if __name__ == "__main__":
    main()
