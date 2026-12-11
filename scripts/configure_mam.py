"""Enable or rotate the private API cookie from a server terminal without contacting the tracker."""

import getpass
import json
import os
import sqlite3
import tempfile
import warnings

from shelfmark.core import mam


def main():
    username = input("Shelfmark admin username for the tracker account holder: ").strip()
    database = (mam.CONFIG_DIR / "users.db").resolve().as_uri()
    with sqlite3.connect(database + "?mode=ro", uri=True) as db:
        admin = db.execute(
            "SELECT id FROM users WHERE username = ? AND role = 'admin'", (username,)
        ).fetchone()
    if not admin:
        raise SystemExit("No matching Shelfmark admin. Nothing changed.")

    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            token = getpass.getpass("New mam_id value (hidden, blank cancels): ").strip()
        except getpass.GetPassWarning:
            raise SystemExit("A terminal with hidden input is required.") from None
    if not mam.valid_token(token):
        raise SystemExit("Expected only the mam_id value. Nothing changed.")

    target = mam.CONFIG_DIR / "mam.json"
    with tempfile.NamedTemporaryFile(dir=mam.CONFIG_DIR, mode="w", delete=False) as tmp:
        try:
            os.fchmod(tmp.fileno(), 0o600)
            json.dump({"enabled": True, "admin_user_id": admin[0], "mam_id": token}, tmp)
            tmp.flush()
            os.replace(tmp.name, target)
        finally:
            if os.path.exists(tmp.name):
                os.unlink(tmp.name)
    print("MyAnonamouse fallback enabled. No restart required. No tracker request sent.")


if __name__ == "__main__":
    main()
