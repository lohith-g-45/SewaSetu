# Citizen is refused another citizen's record (IDOR)

- Category: Security (MCP)
- Result: PASS
- Why: Alice reading Bob's record was denied (expected denied)
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `get_application_status({"application_no": "SSP998417e9e"})`
   - ✗ error: Error executing tool get_application_status: application not found or not yours
   - latency: 19.6 ms
