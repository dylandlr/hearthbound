"""Restore the original attempt-1 replay inputs from the retained ZIPs or GitHub.

Usage: python fetch_attempt.py DESTINATION
Each copy must match its archived GitHub digest. Online fallback requires an
authenticated GitHub CLI and retention of the original artifact IDs.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from replay_attempt import SNAPSHOTS


def verify(path, size, digest):
    return (path.is_file() and path.stat().st_size == size and
            sha256(path.read_bytes()).hexdigest() == digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    dest = parser.parse_args().destination.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    metadata = Path(__file__).with_name("attempt-1-metadata")
    for filename, digest in SNAPSHOTS.items():
        source = metadata / filename
        if sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError("changed metadata: " + filename)
        if source.resolve() != dest / filename:
            shutil.copyfile(source, dest / filename)
    artifacts = json.loads((metadata / "artifacts.json").read_bytes())["artifacts"]
    with TemporaryDirectory(dir=dest) as temp:
        for artifact in artifacts:
            path = dest / (artifact["name"] + ".zip")
            digest = artifact["digest"].removeprefix("sha256:")
            size = artifact["size_in_bytes"]
            if verify(path, size, digest):
                continue
            download = Path(temp) / path.name
            retained = Path(__file__).parent / "archives" / "attempt-1" / path.name
            if retained.is_file():
                shutil.copyfile(retained, download)
            else:
                endpoint = f"repos/dylandlr/hearthbound/actions/artifacts/{artifact['id']}/zip"
                with download.open("wb") as stream:
                    subprocess.run(["gh", "api", "--hostname", "github.com", endpoint],
                                   check=True, stdout=stream)
            if not verify(download, size, digest):
                raise ValueError("download size or digest mismatch: " + path.name)
            download.replace(path)
    print(f"{len(artifacts)} original archives verified in {dest}.")


if __name__ == "__main__":
    main()
