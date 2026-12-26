#!/bin/sh
# Creates the limited login used by the MCP server.
set -eu

psql -v ON_ERROR_STOP=1 -v mcp_password="$MCP_DB_PASSWORD" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE helpdesk_mcp LOGIN PASSWORD :'mcp_password';
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO helpdesk_mcp;

-- Contact, bank and national ID columns are left out on purpose.
GRANT SELECT (id, name, role, title, department, location, manager_id)
    ON employees TO helpdesk_mcp;
GRANT SELECT ON leave_balances, assets TO helpdesk_mcp;

GRANT INSERT (request_id, requester_id, category, summary, priority) ON tickets TO helpdesk_mcp;
-- Needed to return the ticket number, including when a request is repeated.
GRANT SELECT (id, request_id, requester_id) ON tickets TO helpdesk_mcp;
SQL
