"""Run every experiment of laboratory work 9 and save CSV tables and charts.

Usage: ``python benchmarks/run_all.py`` (add ``--quick`` for a smoke test).
"""

import sys

from employee_perf.main import main

if __name__ == "__main__":
    sys.exit(main(["all", *sys.argv[1:]]))
