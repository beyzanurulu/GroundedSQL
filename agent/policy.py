"""policies/roles.yml: rol -> göremeyeceği kolonlar."""
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ROLES_PATH = ROOT / "policies" / "roles.yml"
DEFAULT_ROLE = "analyst"


class UnknownRole(ValueError):
    pass


@lru_cache(maxsize=1)
def load_roles() -> dict:
    return yaml.safe_load(ROLES_PATH.read_text(encoding="utf-8"))["roles"]


def deny_columns(role: str | None) -> set[str]:
    roles = load_roles()
    role = role or DEFAULT_ROLE
    if role not in roles:
        raise UnknownRole(f"Tanımsız rol: {role}. Roller: {', '.join(roles)}")
    return {c.lower() for c in roles[role].get("deny_columns") or []}
