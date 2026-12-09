"""Benchmark script: `python benchmarks/benchmark_io.py [options]`.

Thin wrapper over `python -m employee_perf.main io`; results go to
benchmarks/results/.
"""

import sys

from employee_perf.main import main

if __name__ == "__main__":
    sys.exit(main(["io", *sys.argv[1:]]))
