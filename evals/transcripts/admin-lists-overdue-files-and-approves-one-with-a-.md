# Admin lists overdue files and approves one with a reason

- Category: Admin (MCP)
- Result: PASS
- Why: approve result={'application_id': 7, 'status': 'APPROVED'}, status=APPROVED
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `list_pending({"limit": 5})`
   - ✓ result: {"application_no": "SSPd4a3236f6", "applicant_name": "Seed", "status": "PENDING", "status_label": "Under process", "submitted_at": "2026-08-31T06:18:30.779355", "decided_at": null}
   - latency: 56.5 ms
2. `approve_application({"application_id": 7, "reason": "documents verified"})`
   - ✓ result: {"application_id": 7, "status": "APPROVED"}
   - latency: 26.8 ms
