"""Allow running `python -m tenderguard.anomaly_detection`."""

from tenderguard.anomaly_detection.report import main

if __name__ == "__main__":
    raise SystemExit(main())
