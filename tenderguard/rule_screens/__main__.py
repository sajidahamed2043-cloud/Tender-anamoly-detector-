"""Allow running `python -m tenderguard.rule_screens`."""

from tenderguard.rule_screens.report import main

if __name__ == "__main__":
    raise SystemExit(main())
