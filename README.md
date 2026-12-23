# OpenSearch vs Elasticsearch on one 8 GB node

Scripts, configs and raw results of a single-node benchmark of the two engines, run by Selfhost.dev.

Tested on 23 December 2026 in AWS ap-south-1 (Mumbai).

## What was compared

| Part | What we used |
|---|---|
| OpenSearch | Selfhost.dev Managed OpenSearch 3.8.0 (Lucene 10.5.0), single node, m7g.large (2 vCPU, 8 GB, arm64), 100 GB gp3 |
| Elasticsearch | Official Docker image 9.6.0 (Lucene 10.5.2), single node on EC2 m7g.large, 100 GB gp3, Ubuntu 24.04 |
| Template run | Elasticsearch 8.19.0 with a 512 MB heap on a second m7g.large |
| Client | One c7g.2xlarge (8 vCPU, 16 GB), Ubuntu 24.04, same availability zone (ap-south-1a), Python 3.12 with urllib3 |
| Log data | The first 10,000,000 documents of Rally's `http_logs` (`documents-181998`, then `documents-191998`) |
| Vector data | `cohere_small_100k` from VectorDBBench: 100,000 vectors, 768 dimensions, 1,000 held-out queries |

OpenSearch ran as a managed service installed from the Debian package. Elasticsearch ran in Docker.
Both used the same instance type, disk, zone, client, data and request scripts.
`configs/profiles.md` lists every setting in each profile.

## Layout

```
configs/   compose files, the managed database options, the settings of each profile
scripts/   data preparation, load, search and vector benchmarks, the stage runner, the summariser, tests
results/   one CSV per test, summary CSVs, memory samples, and results/raw with every JSON line
```

## Running it

Start Elasticsearch on its own server, inside `configs/`. Put these lines in `configs/.env`, which git ignores:

```
ELASTIC_PASSWORD=<password>
BIND_ADDRESS=<private-ip>
```

Without `BIND_ADDRESS` the port is published on 127.0.0.1 only. Then:

```sh
chmod 600 .env
sudo sysctl -w vm.max_map_count=1048576
docker compose -f elasticsearch-9-out-of-the-box.yml up -d
```

On the client (Linux on arm64, Python 3.12), inside `scripts/`:

```sh
python3 -m venv v && v/bin/pip install --require-hashes -r requirements.txt
v/bin/python -m unittest
v/bin/python prepare_data.py 10000000
(umask 077; cat > es9.env)
```

Type the target file and end it with Ctrl-D. It is read as plain `KEY=VALUE` lines, not as shell, so don't quote values:

```
URL=https://<host>:9200
USER=<user>
PASSWORD=<password>
```

Make one such file for each server, named after its label: `es9.env` and `os.env` here. Then run the stages:

```sh
bash run_stage.sh es9 oob 0,1 elasticsearch
BENCH_ALLOW_DESTRUCTIVE=1 bash run_stage.sh es9 matched 0,1 elasticsearch
bash run_stage.sh os oob 4,5 opensearch
```

The arguments are the label (which also names the `.env` file), the profile, the client CPU cores and
the engine. Copy the `out-*.jsonl` files to `results/raw/` and run `python3 summarize.py ../results`.

### Safety

- **Use an empty test node.** The scripts create the indexes `logs`, `logs_bulk` and `vectors`. If one
  already exists they stop, unless `BENCH_ALLOW_DESTRUCTIVE=1` is set. With it, they delete the index first.
- **TLS certificates are checked.** For a private CA, add `CA_CERT=<path>` to the target file. The certificate
  that the Elasticsearch image creates for itself may not list your server's address. On a private test network
  you can add `INSECURE_TLS=1` to skip the check. The recorded runs skipped it.
- **The Elasticsearch 8 files serve plain HTTP**, because that is the template that was tested. Use them only
  on a private network.
- **Downloads are checked** against the SHA-256 values in `prepare_data.py`.

The target file, the certificate check, the delete guard, the checksums, the pinned dependencies and
`BIND_ADDRESS` were added after the recorded runs. The load, search and vector requests and their timers did
not change. The force merge wait was corrected during the runs (see "Merge time" below).

## Method

- One target per server. The three servers were tested at the same time from separate client cores.
- Load: 4 workers, 1,000 documents per `_bulk` request. The clock stops after a final `_refresh`.
- Before searching: `_forcemerge` to 1 segment, then a warm-up pass.
- Search: each query type runs for 6 seconds per pass, 3 passes, at 1 and 8 clients, with
  `request_cache=false`. The summary shows the median of the passes and the lowest and highest p50.
- Vectors: 8 seconds per pass, 3 passes. Recall@10 is measured on all 1,000 queries against exact
  cosine search in numpy.
- `sort_timestamp` rows in the raw files mix ascending and descending sorts. They are kept for
  completeness and replaced by `sort_newest` and `sort_oldest`.

## Known issues in the raw data

- **Time range queries.** The first `range_histogram` and `terms_agg_filtered` rows sent numeric bounds
  without a format. Elasticsearch read them as milliseconds and matched nothing. Those rows have no
  `sample_hits` field. They stay in `search.csv` and `results/raw`, and `search_summary.csv` leaves them out.
  The rows it uses come from the `-fix` files and from stages that started after the fix. For the other
  query types, a missing `sample_hits` only means that the row is older than the field.
  `bench_search.py` now stops if a query type matches no documents.
- **`out-es9-oob-fix.jsonl`** is a fresh load on a new default container, because the original container
  had been removed. It adds one more default-profile load and the valid time range rows. `out-es9-oob-fresh.jsonl` has the sorts from
  the same container.
- **`out-es8-template-fix.jsonl`** ran with the 512 MB heap on the index loaded during the 3 GB run.
- **Merge time.** `merge_seconds` for `os-oob` in `load.csv` (235.5 s) is wrong. The script was waiting
  for an idle shard to refresh after the merge had finished. The other merge times are not affected.
- **`sort_timestamp` rows** mix both sort directions and are left out of `search_summary.csv`.
- **Extra query.** One profiled aggregation ran by hand during the second 8-client pass of `os-oob`.
