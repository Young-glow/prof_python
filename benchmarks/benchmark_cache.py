"""Benchmark script: `python benchmarks/benchmark_cache.py [options]`.

Thin wrapper over `python -m employee_perf.main cache`; results go to
benchmarks/results/.
"""

import sys

from employee_perf.main import main

if __name__ == "__main__":
    sys.exit(main(["cache", *sys.argv[1:]]))
