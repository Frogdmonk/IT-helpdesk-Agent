"""Loads the employee tools from the MCP server for the signed-in person."""

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient


class EmployeeTools:
    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token

    async def load(self, actor_id: str) -> list[BaseTool]:
        # The identity travels in a header the model never sees.
        client = MultiServerMCPClient(
            {
                "helpdesk": {
                    "transport": "streamable_http",
                    "url": self._url,
                    "headers": {
                        "Authorization": f"Bearer {self._token}",
                        "X-Actor-Id": actor_id,
                    },
                }
            }
        )
        return await client.get_tools()
