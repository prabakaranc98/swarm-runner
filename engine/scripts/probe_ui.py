"""Time read-only local dashboard requests against real persisted runs. No model calls."""
import argparse
import concurrent.futures
import json
import re
import statistics
import time
from urllib.request import urlopen


def probe(path):
    start = time.perf_counter()
    with urlopen("http://127.0.0.1:8765/" + path, timeout=25) as response:
        body = response.read()
        elapsed = (time.perf_counter() - start) * 1000
        assert response.status == 200 and json.loads(body) is not None
    return elapsed, len(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--repeats", type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{32}", args.run):
        parser.error("Use a local run ID")
    for path in ("health", "activity", f"runs/{args.run}/participation",
                 f"runs/{args.run}/replay?view=dashboard"):
        for width in (1, 4):
            with concurrent.futures.ThreadPoolExecutor(max_workers=width) as pool:
                rows = list(pool.map(probe, [path] * args.repeats * width))
            times, sizes = zip(*rows)
            print(json.dumps(dict(path=path, concurrent=width, samples=len(times),
                                  median_ms=round(statistics.median(times), 1),
                                  max_ms=round(max(times), 1), bytes=max(sizes))), flush=True)


if __name__ == "__main__":
    main()
