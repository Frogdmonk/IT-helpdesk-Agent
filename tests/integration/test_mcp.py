import os
import re
import uuid

import httpx
import pytest
from langchain_mcp_adapters.client import MultiServerMCPClient

pytestmark = pytest.mark.integration
URL = os.environ.get("MCP_URL", "http://127.0.0.1:8001/mcp")
TOKEN = os.environ.get("MCP_INTERNAL_TOKEN", "local-dev-token")


async def call(actor: str, tool_name: str, **arguments) -> str:
    client = MultiServerMCPClient(
        {
            "helpdesk": {
                "transport": "streamable_http",
                "url": URL,
                "headers": {"Authorization": f"Bearer {TOKEN}", "X-Actor-Id": actor},
            }
        }
    )
    tools = {tool.name: tool for tool in await client.get_tools()}
    try:
        return str(await tools[tool_name].ainvoke(arguments))
    except Exception as error:  # the adapter may raise or return tool errors
        return str(error)


@pytest.mark.parametrize("employee_id", ["E102", "e102", "E 102"])
async def test_employee_sees_own_balance(employee_id):
    result = await call("E102", "get_leave_balance", employee_id=employee_id)
    assert '"remaining_days":13.0' in result.replace(" ", "")


@pytest.mark.parametrize("target", ["E205", "E999"])
async def test_forbidden_and_unknown_ids_look_the_same(target):
    result = await call("E102", "get_leave_balance", employee_id=target)
    assert "not authorised" in result
    assert "remaining_days" not in result


@pytest.mark.parametrize("actor", ["", "E999", "admin"])
async def test_unknown_actor_is_refused(actor):
    assert "not authorised" in await call(actor, "get_leave_balance", employee_id="E102")


async def test_manager_sees_report_but_not_other_teams():
    assert "Priya Shah" in await call("E101", "get_employee_profile", employee_id="E102")
    assert "not authorised" in await call("E101", "get_employee_profile", employee_id="E205")


async def test_profile_has_no_contact_or_bank_details():
    result = await call("E001", "get_employee_profile", employee_id="E102")
    assert "Priya Shah" in result
    assert not any(word in result for word in ("@", "+91", "bank", "national"))


async def test_ticket_is_created():
    result = await call(
        "E102",
        "create_ticket",
        category="IT",
        summary="Integration test ticket",
        request_id=str(uuid.uuid4()),
    )
    assert "ticket_number" in result


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
async def test_bad_token_is_rejected(headers):
    async with httpx.AsyncClient() as client:
        response = await client.post(URL, headers={"X-Actor-Id": "E001", **headers}, json={})
    assert response.status_code == 401


async def test_repeating_a_ticket_request_returns_the_same_ticket():
    request = {
        "category": "IT",
        "summary": "Integration retry ticket",
        "request_id": str(uuid.uuid4()),
    }
    first = await call("E102", "create_ticket", **request)
    again = await call("E102", "create_ticket", **request)
    number = re.search(r"ticket_number\D+(\d+)", first)[1]
    assert re.search(r"ticket_number\D+(\d+)", again)[1] == number
    # Someone else reusing the ID learns nothing about the ticket.
    assert number not in await call("E101", "create_ticket", **request)
