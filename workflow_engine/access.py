"""Keys that let people and workers use the API. A viewer can look, a worker can only do steps, an operator can do everything."""
from __future__ import annotations

import hashlib
import secrets

from .database import Database
from .definition import check_name
from .errors import Conflict, DefinitionError, NotFound

ROLES = ("viewer", "worker", "operator")


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()  # the keys are long and random, so a plain hash is enough


class Access(Database):
    def add_key(self, name: str, role: str) -> str:
        """Make a key. This is the only time it can be seen."""
        check_name(name, "a key")
        if role not in ROLES:
            raise DefinitionError(f"the role must be one of {', '.join(ROLES)}")
        key = f"wfe_{secrets.token_urlsafe(32)}"
        with self._tx() as db:
            if db.execute("SELECT 1 FROM access_keys WHERE name = ?", (name,)).fetchone():
                raise Conflict(f"there is already a key called '{name}'")
            db.execute("INSERT INTO access_keys VALUES (?, ?, ?, ?)", (name, fingerprint(key), role, self.clock()))
        return key

    def keys(self) -> list[dict]:
        with self._tx(write=False) as db:
            return [dict(r) for r in db.execute("SELECT name, role, created_at FROM access_keys ORDER BY name")]

    def remove_key(self, name: str) -> None:
        with self._tx() as db:
            if not db.execute("DELETE FROM access_keys WHERE name = ?", (name,)).rowcount:
                raise NotFound(f"there is no key called '{name}'")

    def role_for(self, key: str | None) -> str | None:
        """The role this key gives, or None. With no keys at all, everyone is an operator (see the serve command)."""
        with self._tx(write=False) as db:
            if not db.execute("SELECT 1 FROM access_keys LIMIT 1").fetchone():
                return "operator"
            row = db.execute("SELECT role FROM access_keys WHERE fingerprint = ?", (fingerprint(key or ""),)).fetchone()
        return row["role"] if row else None
