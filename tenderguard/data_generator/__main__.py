"""Allow running `python -m tenderguard.data_generator`."""

from tenderguard.data_generator.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
