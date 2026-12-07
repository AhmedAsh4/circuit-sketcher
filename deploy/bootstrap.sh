#!/usr/bin/env bash
# One-time VM setup. Idempotent: a second run changes nothing.
# Run from the repo root on the owner's PC:  ssh cs-vm 'sudo bash -s' < deploy/bootstrap.sh
# The Caddyfile and the API unit are installed by deploy.sh, which ships them with each deploy.
# The web app is built on the owner's PC, so the VM needs no Node.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

DEPLOY_USER=${SUDO_USER:-ubuntu}
BASE=/srv/circuit-sketcher

apt_repo() {  # name, key url, keyring path, sources line
	[ -f "/etc/apt/sources.list.d/$1.list" ] && return 0
	install -m 0755 -d "$(dirname "$3")"
	curl -fsSL "$2" | gpg --dearmor --yes -o "$3"
	echo "$4" > "/etc/apt/sources.list.d/$1.list"
}

# Swap: the Micro VM has 1 GB of memory, and the uv sync and docker build need more.
if ! swapon --show=NAME --noheadings | grep -qx /swapfile; then
	if [ ! -f /swapfile ]; then
		fallocate -l 2G /swapfile
		chmod 600 /swapfile
		mkswap /swapfile >/dev/null
	fi
	swapon /swapfile
fi
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

# Packages
. /etc/os-release
arch=$(dpkg --print-architecture)
apt-get update -qq
apt-get install -y -qq ca-certificates curl gnupg git rsync debconf-utils openssl
apt_repo caddy-stable https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
	/usr/share/keyrings/caddy-stable-archive-keyring.gpg \
	"deb [signed-by=/usr/share/keyrings/caddy-stable-archive-keyring.gpg] https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main"
apt_repo docker https://download.docker.com/linux/ubuntu/gpg /etc/apt/keyrings/docker.gpg \
	"deb [arch=$arch signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $VERSION_CODENAME stable"
echo "iptables-persistent iptables-persistent/autosave_v4 boolean true" | debconf-set-selections
echo "iptables-persistent iptables-persistent/autosave_v6 boolean true" | debconf-set-selections
apt-get update -qq
apt-get install -y -qq caddy docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
	docker-compose-plugin iptables-persistent
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh \
	| env UV_INSTALL_DIR=/usr/local/bin INSTALLER_NO_MODIFY_PATH=1 sh
# uv installs the API's Python, so it does not depend on the image's. It goes outside /home
# (the API unit has ProtectHome=yes); deploy.sh builds the venv against it.
UV_PYTHON_INSTALL_DIR=/opt/uv-python uv python install --no-bin 3.12

# User and folders. The deploy user writes releases; the service user only reads them.
id circuit >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin circuit
install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" -m 0755 "$BASE" "$BASE/releases" "$BASE/web"
install -d -m 0750 -g circuit /etc/circuit-sketcher

# Postgres 16 (Ubuntu 24.04's own package), native, on loopback only. It holds the LangGraph
# checkpoints. The password and DATABASE_URL are never printed: they only go to psql's stdin and
# the env file.
apt-get install -y -qq postgresql-16
pg_conf=/etc/postgresql/16/main/conf.d/circuit-sketcher.conf
want=$(cat <<'EOF'
# Written by deploy/bootstrap.sh.
listen_addresses = 'localhost'
# The VM has 1 GB of memory shared with Caddy, uvicorn and the sim-worker container, so keep
# Postgres small: one 4-connection pool and a few checkpoint rows need no more than this.
shared_buffers = 64MB
effective_cache_size = 192MB
work_mem = 4MB
maintenance_work_mem = 32MB
max_connections = 20
EOF
)
if [ "$(cat "$pg_conf" 2>/dev/null)" != "$want" ]; then
	mkdir -p "$(dirname "$pg_conf")"
	printf '%s\n' "$want" > "$pg_conf"
	chmod 0644 "$pg_conf"
	systemctl restart postgresql@16-main
fi
systemctl enable postgresql >/dev/null 2>&1
for _ in $(seq 30); do pg_isready -q && break; sleep 1; done
pg_isready -q

pg() {  # psql as the postgres superuser over the local socket; cd /, as postgres cannot read /root
	(cd / && runuser -u postgres -- psql -X -q -t -A -v ON_ERROR_STOP=1 "$@")
}
env_file=/etc/circuit-sketcher/env
# Owner and mode first, so a secret is never appended to a file others can read.
[ -e "$env_file" ] || install -m 0640 -o root -g circuit /dev/null "$env_file"
chown root:circuit "$env_file"
chmod 0640 "$env_file"

has_url=$(grep -c '^DATABASE_URL=' "$env_file" || true)
if [ "$has_url" != 0 ]; then
	# Keep the password the env file already has; the role is only touched if it is missing.
	pw=$(sed -nE 's#^DATABASE_URL=postgres(ql)?://circuit:([A-Za-z0-9]+)@.*#\2#p' "$env_file" | head -n 1)
	if [ -z "$pw" ]; then
		echo "DATABASE_URL in $env_file is not postgresql://circuit:<letters and digits>@host/db; fix or remove it" >&2
		exit 1
	fi
else
	pw=$(openssl rand -hex 24)
fi
role=$(pg -c "SELECT 1 FROM pg_roles WHERE rolname = 'circuit'")
if [ -z "$role" ] || [ "$has_url" = 0 ]; then
	verb=CREATE
	[ -z "$role" ] || verb=ALTER  # a role with no URL on file: the password is reset to the new one
	# The SETs keep the statement, which holds the password, out of the server log if it fails.
	printf "SET log_statement = 'none';\nSET log_min_error_statement = 'panic';\n%s ROLE circuit LOGIN PASSWORD '%s';\n" \
		"$verb" "$pw" | pg
fi
[ -n "$(pg -c "SELECT 1 FROM pg_database WHERE datname = 'circuit'")" ] \
	|| pg -c "CREATE DATABASE circuit OWNER circuit"
if [ "$has_url" = 0 ]; then
	if [ -s "$env_file" ] && [ -n "$(tail -c 1 "$env_file")" ]; then echo >> "$env_file"; fi
	printf 'DATABASE_URL=postgresql://circuit:%s@127.0.0.1:5432/circuit\n' "$pw" >> "$env_file"
fi
unset pw

# Oracle's Ubuntu image REJECTs everything but SSH in its own INPUT chain.
for port in 80 443; do
	rule=(INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT)
	iptables -C "${rule[@]}" 2>/dev/null && continue
	pos=$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" { print $1; exit }')
	iptables -I "${rule[0]}" "${pos:-1}" "${rule[@]:1}"
done
netfilter-persistent save >/dev/null

# Caddy gets SITE_HOST only, from its own file. The app's env file holds DATABASE_URL and the
# model keys, which must stay out of the internet-facing process. Same sed as deploy.sh's smoke.
site=$(sed -n 's/^SITE_HOST=//p' "$env_file" | tail -n 1)
case $site in
	'' | *[!A-Za-z0-9.-]*)
		echo "SITE_HOST in $env_file is missing or not a host name; see deploy/README.md owner step 5" >&2
		exit 1 ;;
esac
caddy_env=/etc/circuit-sketcher/caddy.env
restart_caddy=no
# Written before the drop-in, so the drop-in never points at a missing file.
if [ "$(cat "$caddy_env" 2>/dev/null)" != "SITE_HOST=$site" ]; then
	printf 'SITE_HOST=%s\n' "$site" > "$caddy_env"
	restart_caddy=yes
fi
chown root:root "$caddy_env"
chmod 0644 "$caddy_env"
install -d /etc/systemd/system/caddy.service.d
dropin=/etc/systemd/system/caddy.service.d/circuit-sketcher.conf
# Rewriting the whole file also drops the old EnvironmentFile=/etc/circuit-sketcher/env line.
want=$'[Service]\nEnvironmentFile=/etc/circuit-sketcher/caddy.env'
if [ "$(cat "$dropin" 2>/dev/null)" != "$want" ]; then
	printf '%s\n' "$want" > "$dropin"
	systemctl daemon-reload
	restart_caddy=yes
fi
systemctl enable --now docker caddy >/dev/null
# A restart, not a reload: the running process keeps its old environment until it is replaced.
[ "$restart_caddy" = no ] || systemctl restart caddy
echo "bootstrap ok"
