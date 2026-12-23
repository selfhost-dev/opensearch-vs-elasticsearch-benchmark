import csv
import glob
import json
import os
import re
import statistics
import sys


def usable(rows):
    timed = ("range_histogram", "terms_agg_filtered")
    return [r for r in rows if r["query"] != "sort_timestamp" and (r["query"] not in timed or r.get("sample_hits"))]


def run_name(path):
    return re.sub(r"^out-|(-fix|-sort)?\.jsonl$", "", os.path.basename(path))


def collapse(rows):
    groups = {}
    for row in rows:
        key = (row.get("run", ""), row["label"], row["profile"], row.get("query", "knn"), row["clients"])
        groups.setdefault(key, []).append(row)
    out = []
    for (run, label, profile, query, clients), items in groups.items():
        p50 = [i["p50_ms"] for i in items]
        out.append({
            "run": run, "label": label, "profile": profile, "query": query, "clients": clients, "passes": len(items),
            "requests": sum(i["requests"] for i in items), "errors": sum(i.get("errors", 0) for i in items),
            **{name: round(statistics.median(i[name] for i in items), 2) for name in ("p50_ms", "p95_ms", "p99_ms", "qps")},
            "p50_min": min(p50), "p50_max": max(p50),
        })
    return out


def write(path, rows):
    if not rows:
        return
    names = list(dict.fromkeys(key for row in rows for key in row))
    with open(path, "w", newline="") as handle:
        writer = csv.DictWriter(handle, names)
        writer.writeheader()
        writer.writerows(rows)


def main(folder):
    tests = {}
    for path in sorted(glob.glob(os.path.join(folder, "raw", "out-*.jsonl"))):
        run = run_name(path)
        with open(path) as handle:
            for line in handle:
                row = {"run": run, **json.loads(line)}
                kind = row.pop("test")
                if kind == "vector":
                    kind = "vector_" + row.pop("phase")
                tests.setdefault(kind, []).append(row)
    for kind, rows in tests.items():
        write(os.path.join(folder, f"{kind}.csv"), rows)
    write(os.path.join(folder, "search_summary.csv"), collapse(usable(tests.get("search", []))))
    write(os.path.join(folder, "vector_search_summary.csv"), collapse(tests.get("vector_search", [])))


if __name__ == "__main__":
    main(sys.argv[1])
