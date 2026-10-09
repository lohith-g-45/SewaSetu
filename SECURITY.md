# Security

How Sewa Setu protects citizen data and scheme integrity, and every security
defect that was fixed (all test-first — see the SHA table in `INVESTIGATION.md`).

## Assets and threat model

- **Citizen PII**: name, mobile, DOB, bank account, IFSC for ~100k people. The
  reported "salesmen calling with our bank details" fraud points at a real leak.
- **Scheme integrity**: who gets approved for a pension, and who can decide that.
- **Adversaries**: an unauthenticated internet user; a logged-in citizen trying
  to reach another citizen's data or admin powers; an attacker probing the login
  and reset flows; anyone who can submit a form or upload a file.

## Fixes

### Authentication & authorization
- **IDOR / PII exposure (top-5 #2).** `/ack/<id>.pdf` and `/application/<id>`
  served anyone's data. Now every access is ownership-checked
  (`can_access_application`): admin, or the logged-in portal mobile, or an
  application owned in the current session. Cross-citizen access is denied, and
  a missing vs not-yours application is indistinguishable (no enumeration).
- **Admin privilege escalation.** Admin decision routes didn't verify an admin
  session. Now `/admin/*` decisions require `session.admin`, record the decider,
  and write an `audit_log` row.
- **Citizen login hardening — without breaking existing logins.** Pre-existing
  citizens still log in with mobile + DOB. The legacy unsalted SHA-256(DOB) hash
  is transparently re-hashed to salted **bcrypt** on the next successful login.
  Added per-account lockout (5 failures → 15 min), and an OTP-verified password
  reset. No existing credential is invalidated.
- **MCP authorization.** The Citizen MCP server exposes only a citizen's own
  applications (signed bearer token carrying the mobile); the Admin MCP server
  requires a shared secret (`ADMIN_MCP_TOKEN`, constant-time compared). A
  citizen token cannot invoke any admin tool. Enforced in `app/mcp_tools.py`,
  tested in `tests/test_mcp_authz.py`.

### Injection & input handling
- **SQL injection in `/status/reset`.** A mobile number was string-formatted
  into SQL. All queries now use parameterized placeholders (`%s`).
- **Upload security.** Uploads are validated by **content** (magic bytes: PDF or
  JPEG), capped at 5 MB, and stored under a generated UUID filename — no
  attacker-controlled path or extension, no content sniffing surprises.
- **Name handling.** Character-based sanitization (Unicode NFC, length in
  characters not bytes) so Indic names are neither truncated mid-codepoint nor
  mangled; acknowledgment PDFs embed Noto fonts and render correctly.

### Abuse resistance
- **Captcha** is now actually verified on submission (it was ignored).
- **OTP abuse.** OTPs are single-use, attempt-limited (5), and rate-limited per
  mobile (5/hour), with IST-correct expiry. A legitimate month-end spike is not
  blocked; brute force is.
- **Rate limiting split (DECISIONS D6).** Per-mobile / per-account limits live in
  the app (identity it owns). Per-IP limiting belongs at the Caddy edge, where
  the real client IP is known (behind the proxy the app only sees the proxy IP).
  Edge limits must stay generous enough for a shared CSC/kiosk at month-end.

### Secrets
- **No secrets in the repo.** `SECRET_KEY`, DB password, admin credentials and
  the admin MCP token come from the environment (`.env`, gitignored). Defaults
  were rotated out of `config/app.ini`; the ini keeps only non-secret values.
  Admin login uses `hmac.compare_digest`. `ADMIN_PASSWORD` unset disables admin
  login rather than falling back to a default.

### Transport & operations
- **HTTPS** is terminated by Caddy with automatic certificates
  (`<ip>.sslip.io`), so citizen traffic (including bank details) is encrypted in
  transit.
- **Audit log.** Every state change (approve, reject, withdraw, correct, deemed
  approval) writes an `audit_log` row with actor, action, reason and timestamp.
- **`/__gateway/`** (the simulated SMS gateway) remains internal-only, reached
  over the Docker network and surfaced through the app, so no extra port is
  exposed.

## Known limitations / out of scope
- Per-IP rate limiting depends on a Caddy build with the ratelimit module; the
  stock image ignores the directive (documented in the Caddyfile).
- The simulated SMS gateway is not a real telecom integration.
- The 86k historical "admin" decisions are reported, not rewritten (DC's call).
