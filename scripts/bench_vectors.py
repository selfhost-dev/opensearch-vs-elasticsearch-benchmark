import argparse
import json
import multiprocessing as mp
import time

import numpy as np

from benchlib import Client, percentile, recall

K = 10


def index_body(engine, profile):
    if engine == "elasticsearch":
        field = {"type": "dense_vector", "dims": 768, "index": True, "similarity": "cosine"}
        if profile == "matched":
            field["index_options"] = {"type": "hnsw", "m": 16, "ef_construction": 100}
        settings = {}
    else:
        field = {"type": "knn_vector", "dimension": 768, "space_type": "cosinesimil"}
        if profile == "matched":
            field["method"] = {"name": "hnsw", "engine": "lucene", "parameters": {"m": 16, "ef_construction": 100}}
        settings = {"knn": True}
    settings.update({"number_of_shards": 1, "number_of_replicas": 0})
    return {"settings": {"index": settings}, "mappings": {"properties": {"v": field}}}


def query_body(engine, profile, vector):
    if engine == "elasticsearch":
        knn = {"field": "v", "query_vector": vector, "k": K}
        if profile == "matched":
            knn["num_candidates"] = 100
        return {"size": K, "_source": False, "knn": knn}
    knn = {"vector": vector, "k": K}
    if profile == "matched":
        knn["method_parameters"] = {"ef_search": 100}
    return {"size": K, "_source": False, "query": {"knn": {"v": knn}}}


def load_worker(args, start, step):
    client = Client(args.target)
    vectors = np.load("vectors.npy", mmap_mode="r")
    for low in range(start * 250, len(vectors), step * 250):
        lines = []
        for i in range(low, min(low + 250, len(vectors))):
            lines.append(json.dumps({"index": {"_id": str(i)}}))
            lines.append(json.dumps({"v": [round(float(x), 7) for x in vectors[i]]}))
        reply = client.raw("POST", f"/{args.index}/_bulk?filter_path=errors,items.*.error", ("\n".join(lines) + "\n").encode())
        if b'"errors":true' in reply:
            raise RuntimeError(reply[:800])


def search_worker(args, seed, seconds, results):
    client = Client(args.target)
    queries = np.load("queries.npy")
    bodies = [json.dumps(query_body(args.engine, args.profile, [float(x) for x in q])).encode() for q in queries]
    client.call("GET", "/")
    latencies, i = [], seed * 97
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        started = time.perf_counter()
        client.raw("POST", f"/{args.index}/_search?request_cache=false", bodies[i % len(bodies)])
        latencies.append((time.perf_counter() - started) * 1000)
        i += 1
    results.put(latencies)


def run(args, clients, seconds):
    results = mp.Queue()
    procs = [mp.Process(target=search_worker, args=(args, i, seconds, results)) for i in range(clients)]
    for proc in procs:
        proc.start()
    latencies = sum((results.get() for _ in procs), [])
    for proc in procs:
        proc.join()
    return latencies


def main():
    p = argparse.ArgumentParser()
    for name in ("target", "label", "profile", "index", "engine"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--seconds", type=float, default=8)
    p.add_argument("--passes", type=int, default=3)
    args = p.parse_args()
    client = Client(args.target)
    client.clear(args.index)
    client.call("PUT", f"/{args.index}", index_body(args.engine, args.profile))
    mapping = client.call("GET", f"/{args.index}/_mapping")[args.index]["mappings"]
    started = time.time()
    procs = [mp.Process(target=load_worker, args=(args, i, 4)) for i in range(4)]
    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join()
    if any(proc.exitcode for proc in procs):
        raise SystemExit("a vector load worker failed")
    client.call("POST", f"/{args.index}/_refresh")
    load_seconds = time.time() - started
    merge_seconds = client.force_merge(args.index)
    base = {"test": "vector", "label": args.label, "profile": args.profile}
    queries, truth = np.load("queries.npy"), np.load("truth.npy").tolist()
    found = []
    for q in queries:
        hits = client.call("POST", f"/{args.index}/_search", query_body(args.engine, args.profile, [float(x) for x in q]))["hits"]["hits"]
        found.append([int(h["_id"]) for h in hits])
    print(json.dumps({**base, "phase": "index", "docs": client.call("GET", f"/{args.index}/_count")["count"], "load_seconds": round(load_seconds, 1), "merge_seconds": round(merge_seconds, 1), "store_bytes": client.store_bytes(args.index), "segments": client.segments(args.index), "recall_at_10": round(recall(found, truth, K), 4), "mapping": mapping}), flush=True)
    for clients in (1, 8):
        for attempt in range(1, args.passes + 1):
            latencies = run(args, clients, args.seconds)
            print(json.dumps({**base, "phase": "search", "clients": clients, "pass": attempt, "requests": len(latencies), "qps": round(len(latencies) / args.seconds, 1), **{f"p{q}_ms": round(percentile(latencies, q), 2) for q in (50, 95, 99)}}), flush=True)


if __name__ == "__main__":
    main()
