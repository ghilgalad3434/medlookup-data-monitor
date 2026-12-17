"""MedLookup data monitor: the biweekly check of LatAmMeds' drug data.

Task Scheduler runs it through the suite's job runner, every other week:

    pythonw.exe -m core.run --name medlookup-monitor <full path>\\monitor.py --profile own

By hand (from this folder):  python monitor.py --dry-run    builds the report without sending it
See README.md for every option.
"""

from __future__ import annotations

import logging
import sys


def main(argv: list[str] | None = None) -> int:
    import suite_bridge  # finds the suite; fails clearly when it's missing
    from medlookup_monitor.runner import run

    suite_bridge.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(suite_bridge.LOGS_DIR / "medlookup-monitor.log", encoding="utf-8"),
                  logging.StreamHandler()])
    return run(suite_bridge, argv)


if __name__ == "__main__":
    sys.exit(main())
