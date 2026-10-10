# Citizen token cannot call admin tools

- Category: Security (MCP)
- Result: PASS
- Why: citizen calling admin list_pending was denied (expected denied)
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `list_pending({"limit": 3})`
   - ✗ error: Error executing tool list_pending: admin privileges required
   - latency: 7.1 ms
