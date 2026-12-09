#!/usr/bin/env bash
# Restore a backup into a named database, creating it if missing. Used for the restore drill.
# Usage on the VM, as root:  restore.sh <backup.dump.gz | backup.dump> [database]
# The database defaults to circuit_restore, never the live one: restoring into `circuit` needs
# RESTORE_INTO_LIVE=yes. Into an existing database pg_restore runs with --clean --if-exists, so a
# rerun replaces the objects; a database it just created gets a plain restore.
set -euo pipefail

file=${1:?usage: restore.sh <backup.dump.gz|backup.dump> [database]}
db=${2:-circuit_restore}
[ -r "$file" ] || { echo "cannot read $file" >&2; exit 1; }
case $db in
	*[!a-z0-9_]* | '' | [0-9]*) echo "database name must be lowercase letters, digits and _" >&2; exit 1 ;;
esac
if [ "$db" = circuit ] && [ "${RESTORE_INTO_LIVE:-}" != yes ]; then
	echo "refusing to overwrite the live database; set RESTORE_INTO_LIVE=yes to do it on purpose" >&2
	exit 1
fi

as_pg() {  # tool and args, run as postgres over the local socket (cd /: postgres cannot read /root)
	(cd / && runuser -u postgres -- "$@")
}

# --clean only for a database that already exists: in a fresh one the drops have nothing to
# act on and can fail on objects like schema public, which makes pg_restore exit non-zero.
# (--if-exists is only valid together with --clean.)
restore_flags=(--clean --if-exists)
if [ -z "$(as_pg psql -X -q -t -A -c "SELECT 1 FROM pg_database WHERE datname = '$db'")" ]; then
	as_pg createdb --owner circuit "$db"
	restore_flags=()
fi

# Streamed through stdin, so the file needs no permissions for the postgres user.
case $file in
	*.gz) gzip -dc "$file" ;;
	*) cat "$file" ;;
esac | as_pg pg_restore "${restore_flags[@]}" --dbname "$db"

echo "restored $(basename "$file") into $db"
missing_cp=0
for table in checkpoints checkpoint_blobs checkpoint_writes; do
	if [ "$(as_pg psql -X -q -t -A -d "$db" -c "SELECT to_regclass('public.$table') IS NOT NULL")" = t ]; then
		echo "$table: $(as_pg psql -X -q -t -A -d "$db" -c "SELECT count(*) FROM $table") rows"
	else
		echo "$table: missing"
		missing_cp=1
	fi
done
[ "$missing_cp" = 0 ] || { echo "a checkpoint table is missing from the restore" >&2; exit 1; }

auth_present=0
auth_missing=0
for table in users oauth_states sessions threads daily_runs; do
	if [ "$(as_pg psql -X -q -t -A -d "$db" -c "SELECT to_regclass('public.$table') IS NOT NULL")" = t ]; then
		echo "$table: $(as_pg psql -X -q -t -A -d "$db" -c "SELECT count(*) FROM $table") rows"
		auth_present=$((auth_present + 1))
	else
		echo "$table: missing"
		auth_missing=$((auth_missing + 1))
	fi
done
if [ "$auth_present" -gt 0 ] && [ "$auth_missing" -gt 0 ]; then
	echo "partial auth schema in restore ($auth_present of 5 tables present)" >&2
	exit 1
fi
