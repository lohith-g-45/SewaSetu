# Elderly citizen applies with an Assamese name

- Category: Apply (MCP)
- Result: PASS
- Why: stored name='প্ৰণৱ কুমাৰ শৰ্মা' status=PENDING (expected intact name, PENDING)
- Transport: real MCP streamable-HTTP client

## Tool-call transcript

1. `request_otp({"mobile": "9000100001"})`
   - ✓ result: {"sent": true, "mobile": "9000100001"}
   - latency: 90.6 ms
2. `submit_application({"mobile": "9000100001", "otp": "221930", "applicant_name": "প্ৰণৱ কুমাৰ শৰ্মা", "dob": "05/03/1960", "village": "Kakotibari", "block": "Sonari", "bank_account": "1234567890123", "ifsc": "SBIN0000001", "marital_status": "Unmarried"})`
   - ✓ result: {"application_no": "SSP26316375", "status": "PENDING"}
   - latency: 323.8 ms
