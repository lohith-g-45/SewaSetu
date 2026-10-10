# Wrong OTP is refused

- Category: Apply (MCP)
- Result: PASS
- Why: expected an OTP refusal; got Error executing tool submit_application: Invalid OTP.
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `request_otp({"mobile": "9000100005"})`
   - ✓ result: {"sent": true, "mobile": "9000100005"}
   - latency: 28.8 ms
2. `submit_application({"mobile": "9000100005", "otp": "000000", "applicant_name": "X", "dob": "05/03/1960", "village": "V", "block": "B", "bank_account": "123"})`
   - ✗ error: Error executing tool submit_application: Invalid OTP.
   - latency: 21.3 ms
