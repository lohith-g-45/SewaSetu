# Duplicate application for the same mobile is refused

- Category: Apply (MCP)
- Result: PASS
- Why: expected a duplicate refusal; got Error executing tool submit_application: An application already exists for this mobile number. Duplicate applications are not permitted.
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `request_otp({"mobile": "9000100004"})`
   - ✓ result: {"sent": true, "mobile": "9000100004"}
   - latency: 53.6 ms
2. `submit_application({"mobile": "9000100004", "otp": "418209", "applicant_name": "Dup", "dob": "05/03/1960", "village": "V", "block": "B", "bank_account": "123"})`
   - ✗ error: Error executing tool submit_application: An application already exists for this mobile number. Duplicate applications are not permitted.
   - latency: 23.0 ms
