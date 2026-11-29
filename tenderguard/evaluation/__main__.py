"""Allow running `python -m tenderguard.evaluation`."""

from tenderguard.evaluation.report import main

if __name__ == "__main__":
    raise SystemExit(main())
