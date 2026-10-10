# Applicant uses a wrong DOB format

- Category: Apply (MCP)
- Result: PASS
- Why: expected a day-first format error; got Error executing tool submit_application: Please enter your date of birth as DD/MM/YYYY (day first), for example 05/03/1960 for 5 March 1960.
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `request_otp({"mobile": "9000100002"})`
   - ✓ result: {"sent": true, "mobile": "9000100002"}
   - latency: 38.0 ms
2. `submit_application({"mobile": "9000100002", "otp": "569677", "applicant_name": "Jon", "dob": "March 5 1960", "village": "V", "block": "B", "bank_account": "123"})`
   - ✗ error: Error executing tool submit_application: Please enter your date of birth as DD/MM/YYYY (day first), for example 05/03/1960 for 5 March 1960.
   - latency: 27.3 ms
