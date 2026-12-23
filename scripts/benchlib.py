import base64
import json
import math
import os
import random
import stat
import time

QUERY_TYPES = ["match", "term_status", "range_histogram", "terms_agg", "terms_agg_filtered", "sort_newest", "sort_oldest"]
WORDS = ["images", "french", "english", "space", "nav", "teams", "news", "history", "venues", "competition", "tickets", "player", "home", "splash", "frntpage"]
STATUSES = [200, 206, 302, 304, 400, 404, 500]
REQUIRED = ("URL", "USER", "PASSWORD")
OPTIONAL = ("CA_CERT", "INSECURE_TLS")


def read_target(path):
    if stat.S_IMODE(os.stat(path).st_mode) & 0o077:
        raise SystemExit(f"{path} can be read by other users, run: chmod 600 {path}")
    target = {}
    with open(path) as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            key, separator, value = line.rstrip("\n").partition("=")
            if not separator:
                raise SystemExit(f"{path} line {number} is not KEY=VALUE")
            if key not in REQUIRED + OPTIONAL:
                raise SystemExit(f"{path} line {number} has an unknown key {key}")
            target[key] = value
    missing = [key for key in REQUIRED if not target.get(key)]
    if missing:
        raise SystemExit(f"{path} has no {', '.join(missing)}")
    return target


def tls_options(target):
    if target.get("INSECURE_TLS") == "1":
        return {"cert_reqs": "CERT_NONE"}
    options = {"cert_reqs": "CERT_REQUIRED"}
    if target.get("CA_CERT"):
        options["ca_certs"] = target["CA_CERT"]
    return options


def percentile(values, pct):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def recall(found, truth, k):
    hits = sum(len(set(f[:k]) & set(t[:k])) for f, t in zip(found, truth))
    return hits / (k * len(truth))


def bulk_body(lines):
    return b"".join(b'{"index":{}}\n' + line.rstrip(b"\n") + b"\n" for line in lines)


def rng(seed):
    return random.Random(seed)


def make_query(name, rand, bounds):
    low, high = bounds
    if name == "match":
        return {"size": 10, "query": {"match": {"request": " ".join(rand.sample(WORDS, 2))}}}
    if name == "term_status":
        return {"size": 10, "query": {"bool": {"filter": [{"term": {"status": rand.choice(STATUSES)}}]}}}
    top_requests = {"top_requests": {"terms": {"field": "request.raw", "size": 10}}}
    if name == "terms_agg":
        return {"size": 0, "aggs": top_requests}
    if name in ("range_histogram", "terms_agg_filtered"):
        width = (high - low) // 4
        start = rand.randint(low, high - width)
        per_hour = {"per_hour": {"date_histogram": {"field": "@timestamp", "fixed_interval": "1h"}}}
        return {
            "size": 0,
            "query": {"range": {"@timestamp": {"gte": start, "lt": start + width, "format": "epoch_second"}}},
            "aggs": per_hour if name == "range_histogram" else top_requests,
        }
    if name in ("sort_newest", "sort_oldest"):
        return {"size": 100, "query": {"match_all": {}}, "sort": [{"@timestamp": "desc" if name == "sort_newest" else "asc"}]}
    raise ValueError(name)


class Client:
    def __init__(self, path):
        import urllib3

        target = read_target(path)
        tls = tls_options(target)
        if tls["cert_reqs"] == "CERT_NONE":
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        self.url = target["URL"].rstrip("/")
        token = base64.b64encode(f"{target['USER']}:{target['PASSWORD']}".encode()).decode()
        self.headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}
        self.pool = urllib3.PoolManager(**tls, maxsize=1, retries=False, timeout=600)

    def raw(self, method, path, body=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        response = self.pool.request(method, self.url + path, body=body, headers=self.headers)
        if response.status >= 300:
            raise RuntimeError(f"{method} {path} {response.status} {response.data[:800]!r}")
        return response.data

    def call(self, method, path, body=None):
        return json.loads(self.raw(method, path, body) or b"{}")

    def drop(self, index):
        self.call("DELETE", f"/{index}")

    def clear(self, index):
        try:
            self.call("GET", f"/{index}")
        except RuntimeError as error:
            if " 404 " in str(error):
                return
            raise
        if os.environ.get("BENCH_ALLOW_DESTRUCTIVE") != "1":
            raise SystemExit(f"index {index} already exists, set BENCH_ALLOW_DESTRUCTIVE=1 to delete it")
        self.drop(index)

    def store_bytes(self, index):
        time.sleep(11)
        return self.call("GET", f"/{index}/_stats/store")["_all"]["primaries"]["store"]["size_in_bytes"]

    def segments(self, index):
        return self.call("GET", f"/{index}/_stats/segments")["_all"]["primaries"]["segments"]["count"]

    def visible_segments(self, index):
        self.call("POST", f"/{index}/_refresh")
        return self.segments(index)

    def merges(self, index):
        return self.call("GET", f"/{index}/_stats/merge")["_all"]["primaries"]["merges"]["current"]

    def force_merge(self, index):
        started = time.time()
        self.call("POST", f"/{index}/_forcemerge?max_num_segments=1&wait_for_completion=false")
        time.sleep(2)
        while self.merges(index) > 0 or self.visible_segments(index) > 1:
            if time.time() - started > 1200:
                raise RuntimeError("force merge did not finish in 1200 s")
            time.sleep(1)
        elapsed = time.time() - started
        self.call("POST", f"/{index}/_flush")
        self.call("POST", f"/{index}/_refresh")
        return elapsed

    def node(self):
        stats = next(iter(self.call("GET", "/_nodes/stats/jvm,process,os,breaker")["nodes"].values()))
        return {
            "heap_used": stats["jvm"]["mem"]["heap_used_in_bytes"],
            "heap_max": stats["jvm"]["mem"]["heap_max_in_bytes"],
            "non_heap_used": stats["jvm"]["mem"]["non_heap_used_in_bytes"],
            "gc_ms": sum(c["collection_time_in_millis"] for c in stats["jvm"]["gc"]["collectors"].values()),
            "cpu_ms": stats["process"]["cpu"]["total_in_millis"],
            "breakers_tripped": sum(b["tripped"] for b in stats["breakers"].values()),
        }
