#!/usr/bin/env bash
# Nightly database backup: pg_dump -Fc | gzip, uploaded with curl to an OCI Object Storage
# pre-authenticated request (write-only). Run by circuit-sketcher-backup.timer as root, which
# loads BACKUP_PAR_URL from /etc/circuit-sketcher/backup.env (mode 0600) through EnvironmentFile.
# BACKUP_PAR_URL is a bucket-level PAR URL ending in /o/ ; the object name is appended.
#
# The URL is a secret. It is never printed and never put on a command line: curl reads it from
# stdin as a config line, there is no set -x, and curl's own errors name the host, not the path.
set -euo pipefail

: "${BACKUP_PAR_URL:?BACKUP_PAR_URL is not set; it comes from /etc/circuit-sketcher/backup.env}"
case $BACKUP_PAR_URL in
	https://*) ;;
	*) echo "BACKUP_PAR_URL must start with https://" >&2; exit 1 ;;
esac
db=circuit

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
name="$db-$(date -u +%Y%m%dT%H%M%SZ).dump.gz"

# Dump to a file first: with pipefail and errexit a failed dump stops here, so a partial dump
# is never uploaded (a streamed upload would already have started).
(cd / && runuser -u postgres -- pg_dump -Fc "$db") | gzip > "$tmp/$name"
size=$(stat -c %s "$tmp/$name")
[ "$size" -gt 0 ] || { echo "backup is empty; nothing uploaded" >&2; exit 1; }

# The only place the URL is used, fed to curl on stdin.
printf 'url = "%s/%s"\n' "${BACKUP_PAR_URL%/}" "$name" \
	| curl --silent --show-error --fail --retry 3 --retry-delay 10 \
		--connect-timeout 20 --max-time 900 --output /dev/null -T "$tmp/$name" -K -
echo "backup ok: $name, $size bytes"
