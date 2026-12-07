"""`python -m jobportal` (also what pythonw.exe runs: with no console, start-up errors would vanish, so an
import failure is written to data/logs/startup_error.log)."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _record_failure() -> None:
    text = traceback.format_exc()
    try:
        from os import environ
        root = Path(environ["JOBPORTAL_HOME"]) if environ.get("JOBPORTAL_HOME") else Path(__file__).resolve().parents[2]
        logs = root / "data" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "startup_error.log").open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except Exception:  # noqa: BLE001
        pass
    if sys.stderr is not None:
        sys.stderr.write(text)


if __name__ == "__main__":
    try:
        from jobportal.main import main
    except Exception:  # noqa: BLE001
        _record_failure()
        raise SystemExit(3)
    raise SystemExit(main())
