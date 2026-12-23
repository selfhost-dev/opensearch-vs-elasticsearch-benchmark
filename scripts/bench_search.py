import argparse
import json
import multiprocessing as mp
import threading
import time

from benchlib import QUERY_TYPES, Client, make_query, percentile, rng


def worker(args, name, bounds, seed, seconds, results):
    client = Client(args.target)
    rand = rng(seed)
    client.call("GET", "/")
    path = f"/{args.index}/_search?request_cache=false"
    latencies, errors = [], []
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        body = json.dumps(make_query(name, rand, bounds)).encode()
        started = time.perf_counter()
        try:
            client.raw("POST", path, body)
        except RuntimeError as error:
            errors.append(str(error))
            time.sleep(0.1)
            continue
        latencies.append((time.perf_counter() - started) * 1000)
    results.put((latencies, errors))


def run(args, name, bounds, clients, seconds, seed):
    results = mp.Queue()
    procs = [mp.Process(target=worker, args=(args, name, bounds, seed * 100 + i, seconds, results)) for i in range(clients)]
    started = time.perf_counter()
    for proc in procs:
        proc.start()
    outcomes = [results.get() for _ in procs]
    for proc in procs:
        proc.join()
    elapsed = time.perf_counter() - started
    return sum((o[0] for o in outcomes), []), sum((o[1] for o in outcomes), []), elapsed


def sample_hits(client, args, name, bounds):
    rand = rng(7)
    totals = [client.call("POST", f"/{args.index}/_search?request_cache=false", make_query(name, rand, bounds))["hits"]["total"]["value"] for _ in range(5)]
    if min(totals) == 0:
        raise SystemExit(f"{name} matched no documents")
    return min(totals)


def main():
    p = argparse.ArgumentParser()
    for name in ("target", "label", "profile", "index"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--seconds", type=float, default=6)
    p.add_argument("--passes", type=int, default=3)
    p.add_argument("--queries", default=",".join(QUERY_TYPES))
    args = p.parse_args()
    queries = args.queries.split(",")
    client = Client(args.target)
    edges = client.call("POST", f"/{args.index}/_search", {"size": 0, "aggs": {"lo": {"min": {"field": "@timestamp"}}, "hi": {"max": {"field": "@timestamp"}}}})
    bounds = tuple(int(edges["aggregations"][k]["value"] / 1000) for k in ("lo", "hi"))
    rest = client.node()
    print(json.dumps({"test": "memory", "label": args.label, "profile": args.profile, "phase": "rest", **rest}), flush=True)
    hits = {name: sample_hits(client, args, name, bounds) for name in queries}
    for name in queries:
        run(args, name, bounds, 2, 2, 999)
    samples, stop = [], threading.Event()

    def sample():
        watcher = Client(args.target)
        while not stop.wait(2):
            samples.append(watcher.node())

    for clients in (1, 8):
        thread = None
        if clients == 8:
            thread = threading.Thread(target=sample)
            thread.start()
        for attempt in range(1, args.passes + 1):
            for name in queries:
                latencies, errors, elapsed = run(args, name, bounds, clients, args.seconds, attempt)
                row = {"test": "search", "label": args.label, "profile": args.profile, "query": name, "clients": clients, "pass": attempt, "sample_hits": hits[name], "requests": len(latencies), "errors": len(errors), "first_error": errors[:1]}
                if latencies:
                    row.update({f"p{q}_ms": round(percentile(latencies, q), 2) for q in (50, 95, 99)}, qps=round(len(latencies) / args.seconds, 1))
                print(json.dumps(row), flush=True)
        if thread:
            stop.set()
            thread.join()
    heaps = [s["heap_used"] for s in samples]
    print(json.dumps({"test": "memory", "label": args.label, "profile": args.profile, "phase": "load8", "heap_used": sum(heaps) // len(heaps), "heap_peak": max(heaps), "heap_max": samples[-1]["heap_max"], "gc_ms": samples[-1]["gc_ms"] - samples[0]["gc_ms"], "breakers_tripped": samples[-1]["breakers_tripped"] - rest["breakers_tripped"]}), flush=True)


if __name__ == "__main__":
    main()
