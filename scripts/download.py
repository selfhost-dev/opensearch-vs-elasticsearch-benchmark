import hashlib
import os
import subprocess


def sha256(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fetch(url, path, digest):
    if os.path.exists(path) and sha256(path) == digest:
        return
    partial = path + ".part"
    subprocess.run(["curl", "--proto", "=https", "--proto-redir", "=https", "-fsSL", "--retry", "3", "-o", partial, url], check=True)
    if sha256(partial) != digest:
        os.remove(partial)
        raise SystemExit(f"checksum of {url} does not match the file used in the benchmark")
    os.replace(partial, path)
