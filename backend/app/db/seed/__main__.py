"""Allow invoking the M2.5 seed CLI via ``python -m app.db.seed``."""

from __future__ import annotations

from app.db.seed.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
