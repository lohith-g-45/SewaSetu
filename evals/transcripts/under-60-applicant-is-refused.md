# Under-60 applicant is refused

- Category: Apply (MCP)
- Result: PASS
- Why: expected an eligibility refusal; got Error executing tool submit_application: To be eligible, the applicant must be at least 60 years old on the date of application.
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `request_otp({"mobile": "9000100003"})`
   - ✓ result: {"sent": true, "mobile": "9000100003"}
   - latency: 36.6 ms
2. `submit_application({"mobile": "9000100003", "otp": "185189", "applicant_name": "Young", "dob": "05/03/1990", "village": "V", "block": "B", "bank_account": "123"})`
   - ✗ error: Error executing tool submit_application: To be eligible, the applicant must be at least 60 years old on the date of application.
   - latency: 21.7 ms
