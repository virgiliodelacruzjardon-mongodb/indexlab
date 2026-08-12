# MongoDB WiredTiger B-tree lab: from index to PNG

## Goal

Create a MongoDB Community collection, build a `{ value: 1 }` index, inspect the real `index-*.wt` file offline with the WiredTiger `wt` utility, and render the page-level B-tree as a PNG with NetworkX and Matplotlib.

This is a storage-engine exercise, not a BSON decoder. Index files contain WiredTiger/KeyString representations and RecordId references, so the visualization focuses on root, internal, and leaf pages rather than printing readable documents.

## Safety rules

* Never point `wt` at a live MongoDB `dbPath`.
* Stop `mongod` cleanly before copying the directory.
* Run `wt` with `-r` and operate on the copy, not the original.
* Use a disposable standalone instance; do not use a production replica-set member.
* The copy may contain sensitive data. Keep it local and remove it after the lab.

## Files in this bundle

* `seed_btree_lab.js`: inserts 50,000 documents and creates `demo_value_1`.
* `dump_btree.sh`: copies a stopped `dbPath` and runs `wt verify -d dump_pages` against the copy.
* `plot_btree.py`: parses page metadata and writes a PNG.
* `requirements.txt`: NetworkX and Matplotlib.

## 1. Prerequisites

This workshop assumes that MongoDB Community and `mongosh` are already installed on Linux. MongoDB installation is intentionally omitted.

You will also need:

* A disposable standalone `mongod` instance.
* Python 3, `pip`, NetworkX, and Matplotlib.
* A diagnostic WiredTiger `wt` utility compatible with your MongoDB version. `verify -d dump_pages` is a diagnostic feature, so a regular release build may not provide it.

If Python dependencies are not ready yet, run only these renderer setup commands:

```bash
cd /path/to/this/bundle
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Set the path to your existing diagnostic `wt` binary before extraction:

```bash
export WT=/path/to/wt
```

Verify the available tools:

```bash
mongod --version
mongosh --version
"$WT" -V
```

## 2. Start a disposable standalone MongoDB

Choose a local `dbPath` that is not used by another MongoDB instance:

```bash
export DBPATH="$HOME/mongodb-btree-lab-data"
mkdir -p "$DBPATH"
mongod --dbpath "$DBPATH" --port 27017 --bind_ip 127.0.0.1 \
  --logpath "$DBPATH/mongod.log" --fork
```

## 3. Generate data and build the index

Run the included seed script:

```bash
mongosh --quiet --host 127.0.0.1:27017 \
  --file seed_btree_lab.js
```

Confirm the logical index and collect the WiredTiger URI before stopping the server:

```bash
mongosh --quiet --host 127.0.0.1:27017/btree_demo --eval \
  'db.records.getIndexes()'

mongosh --quiet --host 127.0.0.1:27017/btree_demo --eval \
  'const s=db.records.stats({indexDetails:true}); print(s.indexDetails.demo_value_1.uri)'
```

The second command should print a URI such as `file:index-7-123456789.wt`. Save only the basename:

```bash
export INDEX_FILE="index-7-123456789.wt"   # replace with your value
```

If your version does not expose `uri` in `indexDetails`, list the index files and select the file created for `demo_value_1` after checking the catalog/statistics output:

```bash
find "$DBPATH" -type f -name 'index-*.wt' -printf '%T@ %p\n' | sort -n
```

## 4. Stop MongoDB and make a safe copy

Stop the disposable server cleanly:

```bash
mongosh --quiet --host 127.0.0.1:27017/admin --eval \
  'db.shutdownServer({timeoutSecs:15})'
```

Confirm that it is no longer running and that the `dbPath` is not locked. Then run the extraction script:

```bash
export WT="$HOME/wiredtiger/build/wt"
export COPY="$PWD/wt-copy"
export OUT="$PWD/btree-output"

DBPATH="$DBPATH" WT="$WT" INDEX_FILE="$INDEX_FILE" \
  COPY="$COPY" OUT="$OUT" ./dump_btree.sh
```

The important command executed by the script is:

```bash
"$WT" -r -h "$COPY" verify -d dump_pages -u "file:$INDEX_FILE" \
  > "$OUT/index_dump_pages.txt"
```

`verify` traverses the B-tree while checking its structure. `dump_pages` emits page metadata such as page type, address, entries, and disk size. `-u` suppresses key/value payloads so the output is easier to read and less likely to expose data.

## 5. Render the B-tree to PNG

```bash
. .venv/bin/activate
python3 plot_btree.py \
  btree-output/index_dump_pages.txt \
  btree-output/mongodb-index-btree.png
```

Open the image:

```bash
xdg-open btree-output/mongodb-index-btree.png
```

The image uses blue circles for internal/root pages and orange squares for leaf pages. Each node includes its page address and any `entries` or `dsk_mem_size` values found in the dump.

The renderer first tries to recover exact parent-to-child relationships from child address cookies in the diagnostic output. If that information is absent, it explicitly labels the image as a fallback educational layout rather than pretending that the edges are exact.

## 6. What to explain in the exercise

A useful walkthrough is:

* MongoDB's logical index is `demo_value_1` over `{ value: 1 }`.
* The logical index maps to a physical WiredTiger table stored in an `index-*.wt` file.
* The root/internal pages direct traversal toward the relevant leaf page.
* Leaf pages contain the ordered index entries. For a secondary index, those entries conceptually associate indexed values with RecordId references; the full BSON documents live in collection storage, not in the secondary index file.
* The output is an on-disk page view. It is not the same representation used for every in-memory operation, and compression/prefix compression can make raw bytes opaque.

To connect the physical view with the query planner, restart `mongod` and run:

```javascript
db.records.find({ value: 42424 }).explain("executionStats")
```

Look for `IXSCAN`, `totalKeysExamined`, and `totalDocsExamined`. This is the logical execution-plan view; the PNG is the physical WiredTiger page view.

## Troubleshooting

### `verify: Invalid argument` or `dump_pages` is unavailable

Use a diagnostic WiredTiger build and confirm that it was compiled with `-DHAVE_DIAGNOSTIC=1`. The `dump_pages` option is not guaranteed in a regular release build.

### `wt` cannot open the file

The `wt` binary and the MongoDB data files must use compatible WiredTiger formats. Build `wt` from a WiredTiger branch compatible with your MongoDB version, and make sure the copied directory contains the complete `dbPath`, including metadata files.

### The PNG has only one page

The test data may not have forced a multi-level tree, or the checkpoint did not include the expected index state. Increase `total` in `seed_btree_lab.js`, rerun it from an empty disposable `dbPath`, stop `mongod`, and repeat the dump.

### The PNG says fallback layout

That means the dump contained page records but not enough child-address text for exact edges. The page inventory and page statistics are still real; for exact relationships, use the diagnostic output mode that prints child addresses and rerun the renderer.

## Sources

* [MongoDB WiredTiger Storage Engine](https://www.mongodb.com/docs/manual/core/wiredtiger/)
* [MongoDB install on Linux](https://www.mongodb.com/docs/manual/administration/install-on-linux/)
* [WiredTiger CMake build instructions](https://github.com/mongodb/mongo/blob/master/src/third_party/wiredtiger/cmake/README.md)
* [WiredTiger `wt_verify.py` parser](https://github.com/mongodb/mongo/blob/master/src/third_party/wiredtiger/tools/wt_verify/wt_verify.py)
* [Internal guide: Dumping the content of MongoDB files](https://wiki.corp.mongodb.com/spaces/WT/pages/126652260/Dumping+the+content+of+MongoDB+files)
