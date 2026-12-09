"""Benchmark script: `python benchmarks/benchmark_statistics.py [options]`.

Thin wrapper over `python -m employee_perf.main stats`; results go to
benchmarks/results/.
"""

import sys

from employee_perf.main import main

if __name__ == "__main__":
    sys.exit(main(["stats", *sys.argv[1:]]))
