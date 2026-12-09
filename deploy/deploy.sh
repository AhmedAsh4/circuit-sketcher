#!/usr/bin/env bash
# Deploy a git ref to the VM over SSH. Nothing is pushed to GitHub.
# Usage, from the repo root on the owner's PC:  deploy/deploy.sh <git-ref>
# Rollback is the same command with an earlier ref. DEPLOY_HOST overrides the SSH host.
set -euo pipefail
ref=${1:?usage: deploy/deploy.sh <git-ref>}
host=${DEPLOY_HOST:-cs-vm}
cd "$(git rev-parse --show-toplevel)"
sha=$(git rev-parse --short "$ref^{commit}")

t=$SECONDS
# The web app and CircuitJS build here, not on the VM: a 1 GB Micro VM runs out of memory
# building them. The build uses a clean export of the ref, never the working tree.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git archive --format=tar "$sha" | tar -x -C "$tmp"
cjs=web/public/circuitjs
if [ -d "$cjs" ] && cmp -s third_party/circuitjs/VERSION "$tmp/third_party/circuitjs/VERSION"; then
	mkdir -p "$tmp/web/public"
	cp -a "$cjs" "$tmp/$cjs"  # the same pinned build as this checkout's
else
	uv run --no-project python "$tmp/scripts/build_circuitjs.py"
fi
(cd "$tmp/web" && npm ci --no-audit --no-fund && npm run build)
echo "local build: $((SECONDS - t)) s"

t=$SECONDS
git archive --format=tar "$sha" | ssh "$host" \
	"set -e; d=/srv/circuit-sketcher/releases/$sha; rm -rf \$d; mkdir -p \$d; tar -x -C \$d"
tar -c -C "$tmp/web" dist | ssh "$host" "tar -x -C /srv/circuit-sketcher/releases/$sha/web"
# Config comes from this checkout, so a rollback to a ref older than deploy/ still works.
tar -c deploy/Caddyfile deploy/backup.sh deploy/restore.sh deploy/systemd | ssh "$host" \
	"set -e; d=/srv/circuit-sketcher/config; rm -rf \$d; mkdir -p \$d; tar -x -C \$d --strip-components=1"
echo "upload: $((SECONDS - t)) s"

ssh "$host" bash -s -- "$sha" <<'REMOTE'
set -euo pipefail
sha=$1
base=/srv/circuit-sketcher
rel=$base/releases/$sha
prev=$(readlink -f "$base/current" 2>/dev/null || true)
[ "$prev" = "$rel" ] && prev=""  # redeploying the live release: nothing to fall back to

# >>> guard
SUDO=${SUDO-sudo}
ENV_FILE=${ENV_FILE:-/etc/circuit-sketcher/env}
env_value() {
	local name=$1 val
	val=$($SUDO sed -n "s/^${name}=//p" "$ENV_FILE" | tail -n 1 | tr -d '\r')
	val=${val#\"}
	val=${val%\"}
	val=${val#\'}
	val=${val%\'}
	printf '%s' "$val"
}
live_on() {
	[ "$(env_value LIVE_RUNS)" = 1 ]
}
has_auth_store() {
	[ -f "$1/src/circuit_sketcher/api/store.py" ]
}
may_activate() {
	! live_on || has_auth_store "$1"
}
# <<< guard

step() {  # name, command...
	local name=$1 t=$SECONDS
	shift
	# Explicit: errexit is off inside `if ! step ...`, so a failure must be returned by hand.
	"$@" || return $?
	echo "$name: $((SECONDS - t)) s"
}

build_api() {
	# Bootstrap's uv Python in /opt and copied files, so the venv has nothing under /home
	# (ProtectHome=yes).
	UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_PYTHON_PREFERENCE=only-managed UV_PYTHON_DOWNLOADS=never \
		UV_LINK_MODE=copy uv sync --frozen --no-dev --python 3.12 --project "$rel"
}

setup_db() {
	# A one-off systemd unit as the service user with the service's env file, so DATABASE_URL
	# arrives exactly as it does for the API and the deploy user never reads the env file. It runs
	# the venv's python, the one the API unit runs. Idempotent: it only creates missing tables.
	sudo systemd-run --quiet --pipe --wait --collect \
		-p User=circuit -p Group=circuit -p EnvironmentFile=/etc/circuit-sketcher/env \
		-p WorkingDirectory="$rel" -p ProtectSystem=strict -p ProtectHome=yes -p PrivateTmp=yes \
		-p NoNewPrivileges=yes -p RuntimeMaxSec=90 \
		"$rel/.venv/bin/python" -m circuit_sketcher.graph.checkpoint setup
	if has_auth_store "$rel"; then
		sudo systemd-run --quiet --pipe --wait --collect \
			-p User=circuit -p Group=circuit -p EnvironmentFile=/etc/circuit-sketcher/env \
			-p WorkingDirectory="$rel" -p ProtectSystem=strict -p ProtectHome=yes -p PrivateTmp=yes \
			-p NoNewPrivileges=yes -p RuntimeMaxSec=90 \
			"$rel/.venv/bin/python" -m circuit_sketcher.api.store setup
	fi
}

start_worker() {
	sudo docker compose -p circuit-sketcher -f "$rel/docker-compose.yml" up -d --build sim-worker
}

activate() {  # release dir
	ln -sfn "$1" "$base/current.new"
	mv -T "$base/current.new" "$base/current"
	rsync -a --delete "$1/web/dist/" "$base/web/"
	sudo install -m 0644 "$base/config/Caddyfile" /etc/caddy/Caddyfile
	sudo install -m 0644 "$base/config/systemd/circuit-sketcher-api.service" \
		"$base/config/systemd/circuit-sketcher-backup.service" \
		"$base/config/systemd/circuit-sketcher-backup.timer" /etc/systemd/system/
	# Root runs these, so they live where the deploy user cannot edit them.
	sudo install -d -m 0755 /usr/local/lib/circuit-sketcher
	sudo install -m 0755 "$base/config/backup.sh" "$base/config/restore.sh" /usr/local/lib/circuit-sketcher/
	sudo systemctl daemon-reload
	sudo systemctl enable circuit-sketcher-api >/dev/null 2>&1
	sudo systemctl enable --now circuit-sketcher-backup.timer >/dev/null 2>&1
	sudo systemctl reload-or-restart caddy
	sudo systemctl restart circuit-sketcher-api
}

smoke() {
	local site url i cfg live_flag auth_me status_code tmp_404
	site=$(env_value SITE_HOST)
	url="https://$site"
	live_flag=$(live_on && echo 1 || echo 0)
	# --resolve: hit Caddy on this host, so the check does not depend on NAT hairpinning.
	for i in $(seq 45); do  # the first deploy waits for Caddy to get its certificate
		curl -fsS --resolve "$site:443:127.0.0.1" "$url/api/health" >/dev/null 2>&1 && break
		sleep 2
	done
	curl -fsS --resolve "$site:443:127.0.0.1" "$url/api/health" || return 1
	echo
	cfg=$(curl -fsS --resolve "$site:443:127.0.0.1" "$url/api/config") || return 1
	python3 - "$cfg" "$live_flag" <<'PY' || return 1
import json, sys
data = json.loads(sys.argv[1])
want_live = sys.argv[2] == "1"
assert data.get("live_runs") is want_live, f"live_runs expected {want_live}, got {data}"
if want_live:
    assert data.get("providers"), f"live_runs=true requires non-empty providers, got {data}"
PY
	echo "config: $cfg"
	if has_auth_store "$rel"; then
		auth_me=$(curl -fsS --resolve "$site:443:127.0.0.1" "$url/api/auth/me") || return 1
		printf '%s' "$auth_me" | grep -qF '"user":null' || return 1
		status_code=$(curl -sS -o /dev/null -w "%{http_code}" --resolve "$site:443:127.0.0.1" -X POST \
			-H 'Content-Type: application/json' -d '{}' "$url/api/threads") || return 1
		if [ "$live_flag" = 1 ]; then
			[ "$status_code" = 401 ] || { echo "POST /api/threads expected 401, got $status_code" >&2; return 1; }
		else
			[ "$status_code" = 403 ] || { echo "POST /api/threads expected 403, got $status_code" >&2; return 1; }
		fi
	fi
	# Every check ends in `|| return 1`: smoke runs under `if !`, where errexit is off.
	check led_no_resistor.xml LED_NO_RESISTOR || return 1
	check led_ok.xml '"sim":{"ok":true' || return 1  # the sim worker answers
	if has_auth_store "$rel"; then
		[ "$(curl -sS -o /dev/null -w "%{http_code}" --resolve "$site:443:127.0.0.1" "$url/privacy")" = 200 ] || return 1
		tmp_404=$(mktemp) || return 1
		status_code=$(curl -sS -o "$tmp_404" -w "%{http_code}" --resolve "$site:443:127.0.0.1" "$url/does-not-exist") || { rm -f "$tmp_404"; return 1; }
		[ "$status_code" = 404 ] || { echo "404 page expected status 404, got $status_code" >&2; rm -f "$tmp_404"; return 1; }
		grep -qF "Page not found" "$tmp_404" || { rm -f "$tmp_404"; return 1; }
		rm -f "$tmp_404"
	fi
}

check() {  # fixture, text the response must contain
	python3 -c 'import json, sys; print(json.dumps({"circuitjs": open(sys.argv[1]).read()}))' \
		"$rel/tests/fixtures/circuitjs/$1" \
		| curl -fsS --resolve "$site:443:127.0.0.1" -H 'Content-Type: application/json' \
			--data-binary @- "$url/api/check" | grep -qF "$2" || return 1
	echo "check: $1 has $2"
}

prune() {  # keep the newest 3 releases, never the live one
	ls -1t "$base/releases" | tail -n +4 | while read -r old; do
		[ "$base/releases/$old" = "$(readlink -f "$base/current")" ] || rm -rf "${base:?}/releases/$old"
	done
}

total=$SECONDS
may_activate "$rel" || { echo "refusing: LIVE_RUNS=1 and $sha has no auth store" >&2; exit 1; }
step "api deps" build_api
# Before anything is switched: if the tables cannot be made, the live release is untouched.
step "database setup" setup_db || { echo "database setup failed; nothing was activated" >&2; exit 1; }
step "sim-worker" start_worker
step "activate" activate "$rel"
if ! step "smoke" smoke; then
	echo "smoke check failed" >&2
	if [ -n "$prev" ]; then
		if may_activate "$prev"; then
			echo "rolling back to $prev" >&2
			rel=$prev
			start_worker  # the previous release's worker image, not the one just built
			activate "$prev"
		else
			sudo systemctl stop circuit-sketcher-api
			echo "API stopped: will not roll back to a pre-auth release with LIVE_RUNS=1" >&2
		fi
	fi
	exit 1
fi
touch "$rel"  # newest by mtime, for prune
step "prune" prune
echo "deployed $sha in $((SECONDS - total)) s on the VM"
REMOTE
echo "total: $((SECONDS - t)) s"
