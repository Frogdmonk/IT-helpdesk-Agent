"""MCP server: the only route from the agent to employee data."""

import hmac
import os
from typing import Annotated, Any, Literal
from uuid import UUID

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from psycopg.conninfo import make_conninfo
from psycopg_pool import ConnectionPool
from pydantic import Field
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_server.access import Actor, can_view, normalize_employee_id
from mcp_server.repository import HelpdeskRepository

ACTOR_HEADER = "x-actor-id"
# Unknown and forbidden IDs get the same answer, so nobody can probe which IDs exist.
NOT_AUTHORISED = "You are not authorised to view this employee's record."

EmployeeId = Annotated[str, Field(description="Employee ID, such as E102", max_length=20)]


class InternalTokenMiddleware:
    """Rejects any request that does not come from the helpdesk app."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
            supplied = dict(scope["headers"]).get(b"authorization", b"")
            if not hmac.compare_digest(supplied, self._expected):
                await JSONResponse({"error": "unauthorised"}, 401)(scope, receive, send)
                return
        await self._app(scope, receive, send)


def create_server(repository: HelpdeskRepository) -> FastMCP:
    mcp = FastMCP("helpdesk", mask_error_details=True)

    def current_actor() -> Actor:
        # Set by the app from the signed-in session. The model cannot see or change it.
        try:
            actor_id = normalize_employee_id(get_http_headers().get(ACTOR_HEADER, ""))
        except ValueError:
            raise ToolError(NOT_AUTHORISED) from None
        actor = repository.find_actor(actor_id)
        if actor is None:
            raise ToolError(NOT_AUTHORISED)
        return actor

    def authorised_id(raw: str) -> str:
        actor = current_actor()
        try:
            employee_id = normalize_employee_id(raw)
        except ValueError as error:
            raise ToolError(str(error)) from None
        target = repository.find_employee_ref(employee_id)
        if target is None or not can_view(actor, target):
            raise ToolError(NOT_AUTHORISED)
        return target.id

    @mcp.tool
    def get_leave_balance(employee_id: EmployeeId) -> dict[str, Any]:
        """Get entitled, used and remaining leave days for an employee, by leave type."""
        target = authorised_id(employee_id)
        return {"employee_id": target, "balances": repository.leave_balances(target)}

    @mcp.tool
    def get_employee_profile(employee_id: EmployeeId) -> dict[str, Any]:
        """Get an employee's name, job title, department, location and manager."""
        return repository.profile(authorised_id(employee_id))

    @mcp.tool
    def get_assigned_assets(employee_id: EmployeeId) -> dict[str, Any]:
        """List the laptop and other devices assigned to an employee."""
        target = authorised_id(employee_id)
        return {"employee_id": target, "assets": repository.assets(target)}

    @mcp.tool
    def create_ticket(
        category: Literal["HR", "IT"],
        summary: Annotated[str, Field(min_length=5, max_length=500)],
        request_id: UUID,
        priority: Literal["low", "medium", "high"] = "medium",
    ) -> dict[str, Any]:
        """Create a helpdesk ticket for the signed-in employee. Safe to repeat with the same ID."""
        actor = current_actor()
        number = repository.create_ticket(request_id, actor.id, category, summary, priority)
        if number is None:
            raise ToolError("This ticket request ID cannot be used.")
        return {"ticket_number": number, "status": "open"}

    @mcp.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    return mcp


def create_app() -> ASGIApp:
    token = os.environ["MCP_INTERNAL_TOKEN"]
    if not token:
        raise RuntimeError("MCP_INTERNAL_TOKEN must not be empty")
    pool = ConnectionPool(
        make_conninfo(
            host=os.environ["DB_HOST"],
            port=os.environ.get("DB_PORT", "5432"),
            dbname=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
        ),
        min_size=1,
        max_size=5,
        open=True,
    )
    return create_server(HelpdeskRepository(pool)).http_app(
        path="/mcp",
        stateless_http=True,
        middleware=[Middleware(InternalTokenMiddleware, token=token)],
    )
