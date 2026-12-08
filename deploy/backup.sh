#!/usr/bin/env bash
# Nightly database backup: pg_dump -Fc | gzip into the VM's own disk, keeping 14 days.
# Run by circuit-sketcher-backup.timer as the postgres user. systemd creates the directory
# (StateDirectory=circuit-sketcher-backups, so /var/lib/circuit-sketcher-backups, mode 0700,
# owned by postgres) and passes it as STATE_DIRECTORY.
#
# ponytail: same disk as the database, so this covers a bad deploy or a dropped table, not a
# lost VM. Add an off-VM copy when the data is worth paying for (ruling 2026-12-08).
set -euo pipefail

dir=${STATE_DIRECTORY:?STATE_DIRECTORY not set: run through circuit-sketcher-backup.service}
db=circuit
keep_days=14
name="$db-$(date -u +%Y%m%dT%H%M%SZ).dump.gz"

# Write to a temporary name and rename only after a full dump: with pipefail and errexit a
# failed dump stops here, and the .partial file is removed, so a listed backup is always whole.
trap 'rm -f "$dir/$name.partial"' EXIT
pg_dump -Fc "$db" | gzip > "$dir/$name.partial"
size=$(stat -c %s "$dir/$name.partial")
[ "$size" -gt 0 ] || { echo "backup is empty; nothing kept" >&2; exit 1; }
mv "$dir/$name.partial" "$dir/$name"

find "$dir" -maxdepth 1 -name "$db-*.dump.gz" -mtime +$((keep_days - 1)) -delete
echo "backup ok: $dir/$name, $size bytes, $(find "$dir" -maxdepth 1 -name "$db-*.dump.gz" | wc -l) kept"
