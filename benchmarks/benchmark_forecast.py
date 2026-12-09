"""Benchmark script: `python benchmarks/benchmark_forecast.py [options]`.

Thin wrapper over `python -m employee_perf.main forecast`; results go to
benchmarks/results/.
"""

import sys

from employee_perf.main import main

if __name__ == "__main__":
    sys.exit(main(["forecast", *sys.argv[1:]]))
