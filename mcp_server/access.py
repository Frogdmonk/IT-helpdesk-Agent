"""Rules for who may see whose record."""

import re
from dataclasses import dataclass

_EMPLOYEE_ID = re.compile(r"E[0-9]{3}")


@dataclass(frozen=True)
class Actor:
    """The signed-in person making the request."""

    id: str
    role: str


@dataclass(frozen=True)
class EmployeeRef:
    id: str
    manager_id: str | None


def normalize_employee_id(raw: str) -> str:
    candidate = re.sub(r"[\s-]", "", raw).upper()
    if not _EMPLOYEE_ID.fullmatch(candidate):
        raise ValueError("Employee IDs are the letter E followed by three digits, such as E102.")
    return candidate


def can_view(actor: Actor, target: EmployeeRef) -> bool:
    if actor.role == "hr" or actor.id == target.id:
        return True
    return actor.role == "manager" and target.manager_id == actor.id
