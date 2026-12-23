import argparse
import json
import mmap
import multiprocessing as mp
import time

import numpy as np

from benchlib import Client

MAPPINGS = {
    "properties": {
        "@timestamp": {"type": "date", "format": "epoch_second"},
        "clientip": {"type": "ip"},
        "request": {"type": "text", "fields": {"raw": {"type": "keyword", "ignore_above": 256}}},
        "status": {"type": "integer"},
        "size": {"type": "integer"},
    }
}


def worker(args, chunks, results):
    client = Client(args.target)
    offsets = np.load("bulk_offsets.npy")
    rejected, errors = 0, []
    with open("bulk.bin", "rb") as handle:
        data = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        for i in chunks:
            body = data[offsets[i]:offsets[i + 1]]
            while True:
                try:
                    reply = client.raw("POST", f"/{args.index}/_bulk?filter_path=errors,items.*.error", body)
                except RuntimeError as error:
                    if " 429 " not in str(error):
                        raise
                    rejected += 1
                    if len(errors) < 3:
                        errors.append(str(error))
                    time.sleep(0.5)
                    continue
                if b'"errors":true' in reply:
                    raise RuntimeError(reply[:800])
                break
    results.put((rejected, errors))


def main():
    p = argparse.ArgumentParser()
    for name in ("target", "label", "profile", "index"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--refresh", default="default")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--chunks", type=int, default=0)
    p.add_argument("--merge", action="store_true")
    p.add_argument("--drop-after", action="store_true")
    args = p.parse_args()
    client = Client(args.target)
    client.clear(args.index)
    settings = {}
    if args.profile == "matched":
        settings = {"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "1s"}
    if args.refresh == "-1":
        settings["refresh_interval"] = "-1"
    client.call("PUT", f"/{args.index}", {"settings": {"index": settings}, "mappings": MAPPINGS})
    total = args.chunks or len(np.load("bulk_offsets.npy")) - 1
    before = client.node()
    results = mp.Queue()
    started = time.time()
    procs = [mp.Process(target=worker, args=(args, range(w, total, args.workers), results)) for w in range(args.workers)]
    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join()
    if any(proc.exitcode for proc in procs):
        raise SystemExit("a bulk worker failed")
    bulk_seconds = time.time() - started
    client.call("POST", f"/{args.index}/_refresh")
    seconds = time.time() - started
    after = client.node()
    outcomes = [results.get() for _ in procs]
    docs = client.call("GET", f"/{args.index}/_count")["count"]
    row = {
        "test": "load", "label": args.label, "profile": args.profile, "refresh": args.refresh, "docs": docs,
        "bulk_size": 1000, "workers": args.workers, "bulk_seconds": round(bulk_seconds, 1), "seconds": round(seconds, 1),
        "docs_per_second": round(docs / seconds), "rejected": sum(o[0] for o in outcomes),
        "errors": sum((o[1] for o in outcomes), [])[:3], "gc_ms": after["gc_ms"] - before["gc_ms"],
        "breakers_tripped": after["breakers_tripped"] - before["breakers_tripped"],
    }
    if args.merge:
        client.call("PUT", f"/{args.index}/_settings", {"index": {"refresh_interval": "1s" if args.profile == "matched" else None}})
        client.call("POST", f"/{args.index}/_flush")
        row["store_before_merge"] = client.store_bytes(args.index)
        row["segments_before_merge"] = client.segments(args.index)
        row["merge_seconds"] = round(client.force_merge(args.index), 1)
        row["store_after_merge"] = client.store_bytes(args.index)
        row["segments_after_merge"] = client.segments(args.index)
    print(json.dumps(row), flush=True)
    if args.drop_after:
        client.drop(args.index)


if __name__ == "__main__":
    main()
