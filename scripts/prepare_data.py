import bz2
import sys

import numpy as np
import pyarrow.parquet as pq

from benchlib import bulk_body
from download import fetch

DOCS = int(sys.argv[1])
BULK = 1000
LOGS = "https://rally-tracks.elastic.co/http_logs/documents-{}.json.bz2"
VECTORS = "https://assets.zilliz.com/benchmark/cohere_small_100k/{}.parquet"
DIGESTS = {
    "181998": "c791a8b86b4017fc3ca59ca0f4a858459e955795eb3973cb93725601a903535d",
    "191998": "e2d8fc363a507b3d4bf727e162508c27fb2357f450b0f2f1e6778bded84f5b6b",
    "train": "a8719014d8e86bbfb64f53a21287aecf10d048d7de28c7bebb1d0559b9181b42",
    "test": "252a25003060713a268cd2bf5c5f8fab6159f13772924859487907bef64f1391",
}


def log_lines():
    for day in ("181998", "191998"):
        path = f"logs-{day}.json.bz2"
        fetch(LOGS.format(day), path, DIGESTS[day])
        with bz2.open(path, "rb") as handle:
            yield from handle


def write_logs():
    count, batch, offsets = 0, [], [0]
    with open("bulk.bin", "wb") as out:
        for line in log_lines():
            batch.append(line)
            count += 1
            if len(batch) == BULK:
                offsets.append(offsets[-1] + out.write(bulk_body(batch)))
                batch = []
            if count == DOCS:
                break
        if batch:
            offsets.append(offsets[-1] + out.write(bulk_body(batch)))
    np.save("bulk_offsets.npy", np.array(offsets, dtype=np.int64))
    print("log documents", count, "bytes", offsets[-1])


def write_vectors():
    for name in ("train", "test"):
        fetch(VECTORS.format(name), f"{name}.parquet", DIGESTS[name])
    base = pq.read_table("train.parquet").sort_by("id")
    queries = pq.read_table("test.parquet").sort_by("id")
    x = np.array(base["emb"].to_pylist(), dtype=np.float32)
    q = np.array(queries["emb"].to_pylist(), dtype=np.float32)
    xn = x / np.linalg.norm(x, axis=1, keepdims=True)
    qn = q / np.linalg.norm(q, axis=1, keepdims=True)
    truth = np.argsort(-(qn @ xn.T), axis=1)[:, :10]
    np.save("vectors.npy", x)
    np.save("queries.npy", q)
    np.save("truth.npy", truth)
    print("vectors", x.shape, "queries", q.shape)


if __name__ == "__main__":
    write_vectors()
    write_logs()
