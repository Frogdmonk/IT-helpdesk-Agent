"""Database queries. Every value is passed as a parameter, never built into the SQL."""

from typing import Any
from uuid import UUID

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from mcp_server.access import Actor, EmployeeRef


class HelpdeskRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def _fetch(self, query: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        with self._pool.connection() as conn, conn.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(query, params).fetchall()

    def find_actor(self, employee_id: str) -> Actor | None:
        rows = self._fetch("SELECT id, role FROM employees WHERE id = %s", (employee_id,))
        return Actor(**rows[0]) if rows else None

    def find_employee_ref(self, employee_id: str) -> EmployeeRef | None:
        rows = self._fetch("SELECT id, manager_id FROM employees WHERE id = %s", (employee_id,))
        return EmployeeRef(**rows[0]) if rows else None

    def leave_balances(self, employee_id: str) -> list[dict[str, Any]]:
        return self._fetch(
            """SELECT leave_type,
                      entitled_days::float AS entitled_days,
                      used_days::float AS used_days,
                      (entitled_days - used_days)::float AS remaining_days
               FROM leave_balances WHERE employee_id = %s ORDER BY leave_type""",
            (employee_id,),
        )

    def profile(self, employee_id: str) -> dict[str, Any]:
        return self._fetch(
            """SELECT e.id AS employee_id, e.name, e.title, e.department, e.location,
                      m.name AS manager_name
               FROM employees e LEFT JOIN employees m ON m.id = e.manager_id
               WHERE e.id = %s""",
            (employee_id,),
        )[0]

    def assets(self, employee_id: str) -> list[dict[str, Any]]:
        return self._fetch(
            """SELECT tag, asset_type, model, assigned_on::text AS assigned_on
               FROM assets WHERE employee_id = %s ORDER BY tag""",
            (employee_id,),
        )

    def create_ticket(
        self, request_id: UUID, requester_id: str, category: str, summary: str, priority: str
    ) -> int | None:
        """Create the ticket, or return the existing one if this request was already handled."""
        created = self._fetch(
            """INSERT INTO tickets (request_id, requester_id, category, summary, priority)
               VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (request_id) DO NOTHING RETURNING id""",
            (request_id, requester_id, category, summary, priority),
        )
        rows = created or self._fetch(
            "SELECT id FROM tickets WHERE request_id = %s AND requester_id = %s",
            (request_id, requester_id),
        )
        return rows[0]["id"] if rows else None
