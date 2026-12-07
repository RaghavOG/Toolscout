"""Measure the real search() call on 500 tools, with and without reranking. Uses your .env key."""

import statistics
import sys
import tempfile
import time
from pathlib import Path

from toolscout import index, registry

sys.path.insert(0, str(Path(__file__).parent))
import dataset
from run import manifest, score


def main() -> None:
    root = Path(tempfile.mkdtemp())
    registry.save(root, manifest(500))
    pairs = dataset.requests()
    for label, config in (("vector", 'embeddings = "openai"\n'),
                          ("vector + rerank", 'embeddings = "openai"\nrerank = "openai"\n')):
        (root / "toolscout.toml").write_text(config)
        index.search(root, "warm up")  # embeds the tools once
        ranked, times = [], []
        for query, _ in pairs:
            start = time.perf_counter()
            ranked.append([m["id"] for m in index.search(root, query)])
            times.append((time.perf_counter() - start) * 1000)
        times.sort()
        for half, part in (("dev", slice(0, None, 2)), ("held out", slice(1, None, 2))):
            s = score(ranked[part], [a for _, a in pairs][part])
            print(f"{label:<17} {half:<9} first {s['top1']:.0%}  top5 {s['top5']:.0%}")
        print(f"{label:<17} time      median {statistics.median(times):.0f} ms, 95th {times[94]:.0f} ms")


if __name__ == "__main__":
    main()
