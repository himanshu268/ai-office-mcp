# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| `1.0.x` | ✅ Active |
| `< 1.0` | ❌ Pre-release; no security backports |

## Reporting a vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

Email: **security@ai-office-mcp.dev** (or open a private security advisory via the GitHub "Security" tab on the repo).

Please include:

- A description of the issue
- Steps to reproduce (or a proof-of-concept)
- Affected versions
- Your suggested impact / severity

We will acknowledge within **48 hours**, share an initial assessment within **7 days**, and aim to ship a fix within **30 days** for high-severity issues. We will credit you in the release notes unless you prefer to remain anonymous.

## Scope

- Engine (`packages/office-mcp-py`): authentication, input validation, RCE, SQL injection, path traversal
- Gateway (`packages/office-mcp-gateway`): WebSocket auth, message tampering, DoS
- Frontend (`packages/office-mcp-frontend`): XSS, CSRF, supply-chain
- Helm chart / Dockerfiles: privilege escalation, secret leakage, default credentials
- JSON Schema (`packages/office-mcp-shared`): payload-validation bypasses

Out of scope:

- Self-XSS in development mode (`npm run dev`) — production builds escape correctly
- Vulnerabilities in unmodified third-party dependencies (please report upstream)
- Issues requiring already-compromised admin credentials

## Hardening checklist for self-hosters

- Set `DATABASE_URL` and `REDIS_URL` via secret manager — never bake into images
- Disable `CORSMiddleware allow_origins=["*"]` in production (`packages/office-mcp-py/office_mcp/api/app.py`)
- Front the engine with an auth proxy (Cloudflare Access, oauth2-proxy, etc.) — there is no built-in auth on `/api/v1/*`
- Run with the supplied non-root Docker users; do not run engine containers as root
- Enable Postgres SSL in the connection string (`?sslmode=require`)
- Set `REDIS_URL=rediss://…` for TLS in production
