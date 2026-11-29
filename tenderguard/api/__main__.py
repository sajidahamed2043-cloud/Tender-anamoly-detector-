"""Run the TenderGuard FastAPI server via `python -m tenderguard.api`."""

from __future__ import annotations

import uvicorn


def main() -> None:
    uvicorn.run("tenderguard.api.app:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
