# Citizen checks their own application status

- Category: Status (MCP)
- Result: PASS
- Why: own status read: {'application_no': 'SSP8345a514a', 'applicant_name': 'Seed', 'status': 'DEEMED_APPROVED', 'status_label': 'Approved (deemed under RTPS Act)', 'submitted_at': '2026-08-31T09:48:39.599452', 'decided_at': None}
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `get_application_status({"application_no": "SSP8345a514a"})`
   - ✓ result: {"application_no": "SSP8345a514a", "applicant_name": "Seed", "status": "DEEMED_APPROVED", "status_label": "Approved (deemed under RTPS Act)", "submitted_at": "2026-08-31T09:48:39.599452", "decided_at": null}
   - latency: 28.9 ms
