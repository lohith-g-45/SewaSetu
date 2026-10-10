# Connecting an MCP client to Sewa Setu

## Public endpoints (exact URLs)

The canonical URLs carry a trailing slash, but the slash-less form works too
(the server rewrites it in-process, no redirect), so either reaches the server:

| Server | URL | Auth |
|---|---|---|
| Citizen | `https://34.100.253.46.sslip.io/mcp/citizen/` | `Authorization: Bearer <citizen token>` |
| Admin | `https://34.100.253.46.sslip.io/mcp/admin/` | `Authorization: Bearer <ADMIN_MCP_TOKEN>` |

(`/mcp/citizen` and `/mcp/admin` without the slash resolve to the same servers.)

Transport is MCP **streamable HTTP**. DNS-rebinding protection is on; the server
accepts its own host (`SITE_ADDRESS`) and rejects a forged `Host` with 421.

- **Citizen token**: log in to the portal (mobile + DOB/OTP) and open
  `https://34.100.253.46.sslip.io/account/mcp-token`. The token is scoped to
  that citizen's mobile — it can only read that citizen's own applications.
- **Admin token**: the `ADMIN_MCP_TOKEN` value from the server's `.env`.

The citizen server exposes `list_my_applications`, `get_application_status`,
`request_otp`, `submit_application`. The admin server exposes `list_pending`,
`approve_application`, `reject_application`, `run_deemed_approval`.

## MCP Inspector

```
npx @modelcontextprotocol/inspector
```
Then in the UI: Transport = **Streamable HTTP**, URL =
`https://34.100.253.46.sslip.io/mcp/citizen/` (or `/mcp/admin/`), and add a
header `Authorization: Bearer <token>`. Click **Connect**, then **List Tools**.

## Claude Desktop

Claude Desktop speaks stdio, so bridge to the remote streamable-HTTP endpoint
with `mcp-remote`, passing the bearer token as a header. In
`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "sewasetu-citizen": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote",
        "https://34.100.253.46.sslip.io/mcp/citizen/",
        "--header", "Authorization: Bearer ${SEWASETU_CITIZEN_TOKEN}"
      ],
      "env": { "SEWASETU_CITIZEN_TOKEN": "<paste citizen token>" }
    },
    "sewasetu-admin": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote",
        "https://34.100.253.46.sslip.io/mcp/admin/",
        "--header", "Authorization: Bearer ${SEWASETU_ADMIN_TOKEN}"
      ],
      "env": { "SEWASETU_ADMIN_TOKEN": "<paste ADMIN_MCP_TOKEN>" }
    }
  }
}
```

For a client that supports remote streamable-HTTP servers natively (no bridge),
the equivalent is simply:

```json
{
  "mcpServers": {
    "sewasetu-citizen": {
      "type": "streamable-http",
      "url": "https://34.100.253.46.sslip.io/mcp/citizen/",
      "headers": { "Authorization": "Bearer <citizen token>" }
    }
  }
}
```

## Verify from the command line

```bash
python scripts/mcp_smoke.py https://34.100.253.46.sslip.io
```
Both servers must complete an `initialize` (a 421 means `SITE_ADDRESS` isn't in
the allowed hosts), and unauthenticated tool calls must be refused.
