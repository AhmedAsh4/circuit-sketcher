import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
DEPLOY_DIR = ROOT / "deploy"
DEPLOY_SH = DEPLOY_DIR / "deploy.sh"
RESTORE_SH = DEPLOY_DIR / "restore.sh"
BACKUP_SH = DEPLOY_DIR / "backup.sh"
BOOTSTRAP_SH = DEPLOY_DIR / "bootstrap.sh"
CADDYFILE = DEPLOY_DIR / "Caddyfile"
CSP_HEADER = (
    "Content-Security-Policy \"default-src 'self'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "font-src 'self' data:; media-src 'self' data: blob:; "
    "worker-src 'self' blob:; connect-src 'self'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'self'\""
)


def _find_bash() -> str:
    if os.name == "nt":
        git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
        if git_bash.exists():
            return str(git_bash)
    found = shutil.which("bash")
    if not found:
        pytest.skip("bash executable is not installed")
    return found


def _extract_guard_block() -> str:
    text = DEPLOY_SH.read_text(encoding="utf-8")
    start_marker = "# >>> guard"
    end_marker = "# <<< guard"
    assert start_marker in text and end_marker in text, "deploy.sh must wrap guard helpers in # >>> guard / # <<< guard"
    start = text.index(start_marker)
    end = text.index(end_marker, start) + len(end_marker)
    return text[start:end]


def _run_may_activate(tmp_path: Path, env_lines: list[str], *, with_store: bool) -> subprocess.CompletedProcess[str]:
    env_file = tmp_path / "env"
    env_file.write_text("\n".join(env_lines) + ("\n" if env_lines else ""), encoding="utf-8", newline="\n")
    rel_dir = tmp_path / "rel"
    rel_dir.mkdir(parents=True, exist_ok=True)
    if with_store:
        store_path = rel_dir / "src" / "circuit_sketcher" / "api" / "store.py"
        store_path.parent.mkdir(parents=True, exist_ok=True)
        store_path.write_text("# stub\n", encoding="utf-8", newline="\n")

    guard_code = _extract_guard_block()
    script = f"set -euo pipefail\n{guard_code}\nmay_activate \"$1\"\n"
    env = os.environ.copy()
    env["SUDO"] = ""
    env["ENV_FILE"] = env_file.as_posix()
    bash = _find_bash()
    return subprocess.run(
        [bash, "-c", script, "_", rel_dir.as_posix()],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_shell_scripts_use_lf_and_pass_bash_syntax_check():
    bash = _find_bash()
    for path in (DEPLOY_SH, RESTORE_SH, BACKUP_SH, BOOTSTRAP_SH):
        assert b"\r\n" not in path.read_bytes(), f"{path.name} must use LF line endings"
        res = subprocess.run([bash, "-n", path.as_posix()], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"bash -n failed on {path.name}: {res.stderr}"


def test_guard_blocks_pre_auth_release_when_live_runs_on(tmp_path: Path):
    res_no_store = _run_may_activate(tmp_path, ["LIVE_RUNS=1"], with_store=False)
    assert res_no_store.returncode != 0

    res_with_store = _run_may_activate(tmp_path, ["LIVE_RUNS=1"], with_store=True)
    assert res_with_store.returncode == 0, res_with_store.stderr


@pytest.mark.parametrize(
    "env_lines",
    [
        [],
        ["LIVE_RUNS="],
        ["LIVE_RUNS=0"],
        ['LIVE_RUNS="0"'],
    ],
)
def test_guard_allows_any_release_when_live_runs_off(tmp_path: Path, env_lines: list[str]):
    assert _run_may_activate(tmp_path, env_lines, with_store=False).returncode == 0
    assert _run_may_activate(tmp_path, env_lines, with_store=True).returncode == 0


def test_guard_reads_last_quoted_or_unquoted_live_runs_assignment(tmp_path: Path):
    override_res = _run_may_activate(tmp_path, ["LIVE_RUNS=0", "LIVE_RUNS=1"], with_store=False)
    assert override_res.returncode != 0

    quoted_res = _run_may_activate(tmp_path, ['LIVE_RUNS="1"'], with_store=False)
    assert quoted_res.returncode != 0


def test_deploy_and_restore_wire_guard_auth_setup_and_eight_tables():
    deploy_txt = DEPLOY_SH.read_text(encoding="utf-8")
    assert "SUDO=${SUDO-sudo}" in deploy_txt
    assert 'may_activate "$rel"' in deploy_txt
    assert 'may_activate "$prev"' in deploy_txt
    assert deploy_txt.index('may_activate "$rel"') < deploy_txt.index('step "api deps" build_api')
    assert "circuit_sketcher.api.store setup" in deploy_txt
    assert "/api/config" in deploy_txt
    assert "/api/auth/me" in deploy_txt
    assert "/api/threads" in deploy_txt
    assert "/privacy" in deploy_txt
    assert "/does-not-exist" in deploy_txt

    restore_txt = RESTORE_SH.read_text(encoding="utf-8")
    for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes", "users", "oauth_states", "sessions", "threads", "daily_runs"):
        assert table in restore_txt


def test_caddyfile_preserves_csp_and_defines_security_maintenance_and_error_handlers():
    caddy = CADDYFILE.read_text(encoding="utf-8")
    assert "(security_headers)" in caddy
    assert "import security_headers" in caddy
    assert CSP_HEADER in caddy
    assert "try_files {path} {path}.html {path}/index.html" in caddy
    assert "maintenance.on" in caddy
    assert "/maintenance.html" in caddy
    assert "/404.html" in caddy
    assert "/500.html" in caddy
    assert "handle_errors" in caddy


def test_smoke_skips_auth_and_public_page_checks_for_pre_auth_release(tmp_path: Path):
    deploy_txt = DEPLOY_SH.read_text(encoding="utf-8")
    guard_code = _extract_guard_block()
    smoke_start = deploy_txt.index("smoke() {")
    smoke_end = deploy_txt.index("\ncheck() {", smoke_start)
    smoke_fn = deploy_txt[smoke_start:smoke_end]

    env_file = tmp_path / "env"
    env_file.write_text("SITE_HOST=example.test\nLIVE_RUNS=0\n", encoding="utf-8", newline="\n")
    rel_dir = tmp_path / "rel"
    rel_dir.mkdir()
    py_exe = Path(sys.executable).as_posix()

    # Override curl as a bash function (works cleanly on both Windows Git Bash and POSIX).
    script = (
        f"set -euo pipefail\n{guard_code}\n"
        f'python3() {{ "{py_exe}" "$@"; }}\n'
        'curl() {\n'
        '  local url="${!#}"\n'
        '  case "$url" in\n'
        '    */api/config) printf \'{"live_runs":false,"providers":[]}\' ;;\n'
        '    */api/health) printf \'{"ok":true}\' ;;\n'
        '    */privacy|*/does-not-exist|*/api/auth/me) echo "unexpected URL $url" >&2; return 22 ;;\n'
        '    *) return 0 ;;\n'
        '  esac\n'
        '}\n'
        f"{smoke_fn}\n"
        "check() { return 0; }\n"
        'rel="$1"\n'
        "smoke\n"
    )
    env = os.environ.copy()
    env["SUDO"] = ""
    env["ENV_FILE"] = env_file.as_posix()
    bash = _find_bash()
    res = subprocess.run([bash, "-c", script, "_", rel_dir.as_posix()], capture_output=True, text=True, env=env, check=False)
    assert res.returncode == 0, res.stderr + res.stdout
