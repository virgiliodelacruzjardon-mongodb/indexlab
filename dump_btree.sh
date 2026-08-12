#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   DBPATH=$HOME/mongodb-data WT=$HOME/wiredtiger/build/wt \
#   INDEX_FILE=index-123-456.wt ./dump_btree.sh

DBPATH="${DBPATH:-$HOME/mongodb-data}"
WT="${WT:-$HOME/wiredtiger/build/wt}"
INDEX_FILE="${INDEX_FILE:-}"
COPY="${COPY:-$PWD/wt-copy}"
OUT="${OUT:-$PWD/btree-output}"

if [[ -z "$INDEX_FILE" ]]; then
  echo "Set INDEX_FILE to the index file reported by stats(), for example index-7-123.wt" >&2
  exit 2
fi

if [[ ! -x "$WT" ]]; then
  echo "wt utility not found or not executable: $WT" >&2
  exit 2
fi
if [[ ! -d "$DBPATH" ]]; then
  echo "MongoDB dbPath not found: $DBPATH" >&2
  exit 2
fi
if [[ -e "$DBPATH/mongod.lock" ]]; then
  echo "Refusing to read a live dbPath. Stop mongod and remove/confirm the lock before retrying." >&2
  exit 3
fi

rm -rf "$COPY"
mkdir -p "$COPY" "$OUT"
cp -a "$DBPATH/." "$COPY/"

# dump_pages is a diagnostic/debug feature. -u suppresses key/value payloads
# while keeping the page/tree metadata readable.
"$WT" -r -h "$COPY" verify -d dump_pages -u "file:$INDEX_FILE" \
  > "$OUT/index_dump_pages.txt" \
  2> "$OUT/index_verify.stderr"

printf 'Dump written to %s\n' "$OUT/index_dump_pages.txt"
printf 'Verification stderr written to %s\n' "$OUT/index_verify.stderr"
printf 'Next: python3 plot_btree.py %s/index_dump_pages.txt %s/btree.png\n' "$OUT" "$OUT"
