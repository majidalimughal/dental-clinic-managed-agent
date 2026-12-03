#!/usr/bin/env python3
"""Create (or reset the password of) the DentalReach admin user.

    python scripts/create_admin.py --email you@example.com

The password is read interactively (never passed on the command line, so it
doesn't end up in shell history) and stored as a bcrypt hash.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from email_validator import EmailNotValidError, validate_email  # noqa: E402

from app.core.security import MIN_PASSWORD_LENGTH, hash_password  # noqa: E402
from app.db.session import dispose_engine, session_scope  # noqa: E402
from app.repositories.users import upsert_user  # noqa: E402


async def _run(email: str, password: str) -> None:
    try:
        async with session_scope() as db:
            await upsert_user(db, email, hash_password(password))
    finally:
        await dispose_engine()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        email = validate_email(args.email, check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        print(f"Invalid email: {exc}", file=sys.stderr)
        return 1

    password = getpass.getpass(f"Password (min {MIN_PASSWORD_LENGTH} characters): ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1
    if len(password.encode()) > 72:
        print("Password must be at most 72 bytes.", file=sys.stderr)
        return 1
    if getpass.getpass("Repeat password: ") != password:
        print("Passwords do not match.", file=sys.stderr)
        return 1

    try:
        asyncio.run(_run(email, password))
    except OSError:
        print("Could not connect to PostgreSQL. Check DATABASE_URL and that the server is running.", file=sys.stderr)
        return 1
    print(f"Admin user '{email}' is ready. Log in at the dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
