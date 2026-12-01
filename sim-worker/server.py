"""Sandboxed ngspice worker. Accepts only allow-listed netlists, never a shell."""
import os
import subprocess
import uuid
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel, Field

from validate import validate_netlist

WORK_DIR = Path(os.environ.get("SIM_WORK_DIR", "/work"))
TIMEOUT_S = 10
MAX_NETLIST_CHARS = 200_000
MAX_RAW_BYTES = 20_000_000
LOG_TAIL_CHARS = 4000

app = FastAPI(title="sim-worker")


class SimRequest(BaseModel):
    netlist: str = Field(max_length=MAX_NETLIST_CHARS)


def _reply(ok: bool, raw: str | None = None, log: str = "", error: str | None = None) -> dict:
    return {"ok": ok, "raw": raw, "log": log, "error": error}


def _summary(log: str) -> str:
    lines = [ln.strip() for ln in log.splitlines() if ln.strip()]
    hits = [ln for ln in lines if any(w in ln.lower() for w in ("error", "singular", "abort"))]
    return " | ".join((hits or lines)[-3:]) or "ngspice produced no output"


def _env() -> dict[str, str]:
    # No secrets: the child gets a PATH and the ASCII raw-file switch, nothing else.
    return {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "SPICE_ASCIIRAWFILE": "1"}


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/simulate")
def simulate(req: SimRequest) -> dict:
    try:
        validate_netlist(req.netlist)
    except ValueError as err:
        return _reply(False, error=str(err))
    job = uuid.uuid4().hex
    cir, raw = WORK_DIR / f"{job}.cir", WORK_DIR / f"{job}.raw"
    try:
        cir.write_text(req.netlist, encoding="ascii")
        try:
            done = subprocess.run(
                ["ngspice", "-b", "-r", str(raw), str(cir)],
                capture_output=True, text=True, timeout=TIMEOUT_S, cwd=WORK_DIR, env=_env(),
            )
        except subprocess.TimeoutExpired:
            return _reply(False, error=f"timeout after {TIMEOUT_S} s")
        log = (done.stdout + done.stderr)[-LOG_TAIL_CHARS:]
        if done.returncode != 0 or not raw.exists() or raw.stat().st_size == 0:
            return _reply(False, log=log, error=_summary(log))
        if raw.stat().st_size > MAX_RAW_BYTES:
            return _reply(False, log=log, error="the result is too large")
        return _reply(True, raw=raw.read_text(encoding="ascii", errors="replace"), log=log)
    finally:
        cir.unlink(missing_ok=True)
        raw.unlink(missing_ok=True)
