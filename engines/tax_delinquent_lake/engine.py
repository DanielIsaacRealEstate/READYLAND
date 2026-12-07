"""Lake County tax-delinquent real estate (county-taxes.net / Grant Street GovHub)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(HERE))          # engines\ (for _taxlib)

from core.job import Job                     # noqa: E402
from _taxlib import runbase                  # noqa: E402


def main(job):
    return runbase.main(job, "lake")


if __name__ == "__main__":
    sys.exit(Job.from_argv().run(main))
