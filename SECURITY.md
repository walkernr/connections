# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in Connections, please **do not** open a public GitHub issue.

Instead, report it privately via **GitHub Security Advisories** ("Report a vulnerability" under the repository's **Security** tab) with:

- A clear description of the issue and affected files/endpoints.
- Steps to reproduce or a minimal proof of concept.
- Any suggested mitigation if known.

We aim to acknowledge reports within 72 hours and coordinate a fix before public disclosure.

## Security Architecture Highlights

- **Fail-Closed Authentication:** Non-local deployments require server-side verified Google Sign-In ID tokens (`google-auth`) and a Firestore email allowlist.
- **Hardened Cookies & Sessions:** `__Host-` `HttpOnly` `Secure` `SameSite=Lax` HMAC-SHA256 session cookies, `__Host-` double-submit CSRF tokens, and server-side revocation timestamps on logout and allowlist removal.
- **Strict Headers & CSP:** Dynamic SHA-256 script CSP (no `'unsafe-inline'` scripts), `HSTS`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cross-Origin-Opener-Policy: same-origin-allow-popups`, and OpenAPI docs disabled in production.
- **SSRF-Hardened Webhooks:** HTTPS-only, port 443, non-global IP rejection, HTTP redirects disabled, and pinned-IP TLS connections.
- **Secret Management:** Session signing keys and webhook URLs/tokens are stored in GCP Secret Manager by `deploy.sh`, never committed to git or passed as plaintext env vars.
