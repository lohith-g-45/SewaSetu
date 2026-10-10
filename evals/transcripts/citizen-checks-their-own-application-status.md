# Citizen checks their own application status

- Category: Status (MCP)
- Result: PASS
- Why: own status read: {'application_no': 'SSPc60a9fafd', 'applicant_name': 'Seed', 'status': 'DEEMED_APPROVED', 'status_label': 'Approved (deemed under RTPS Act)', 'submitted_at': '2026-08-31T10:29:26.224605', 'decided_at': None}
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `get_application_status({"application_no": "SSPc60a9fafd"})`
   - ✓ result: {"application_no": "SSPc60a9fafd", "applicant_name": "Seed", "status": "DEEMED_APPROVED", "status_label": "Approved (deemed under RTPS Act)", "submitted_at": "2026-08-31T10:29:26.224605", "decided_at": null}
   - latency: 26.6 ms
