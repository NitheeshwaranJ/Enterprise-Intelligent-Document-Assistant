# EIDA Security Review

## Review status

**Source-level review completed; remediation remains open.**

The review examined authentication, authorization, tenant isolation, document versioning, upload validation, storage, logging, audit records and API protections.

The application is suitable for continued local development and controlled testing. It is not ready for production multi-user deployment.

## Existing protections

### Tenant and document isolation

The inspected retrieval base query applies:

- Document owner filtering.
- Ready document status filtering.
- Ready document-version filtering.
- Current-version matching.

Dense, full-text and hybrid retrieval use the shared base query.

Document ownership is checked when retrieving an existing document for update. The inspected chat endpoint checks conversation ownership. Retrieval evaluation validates that supplied relevance IDs belong to the caller's current ready documents.

The existing retrieval isolation test covers a user's current version while excluding a superseded version and another user's document.

These controls rely on the application receiving a trustworthy owner identity. They do not replace production authentication or database-level defence in depth.

### Upload and storage protections

The inspected implementation includes:

- A 20 MiB application-level file-size limit.
- PDF, DOCX and TXT format restrictions.
- Empty-file rejection.
- Basic PDF signature validation.
- DOCX ZIP structure checks.
- UTF-8 validation for TXT.
- Generated storage names rather than trusting uploaded filenames.
- SHA-256 duplicate detection scoped to the owner.
- Transactional document-version promotion.
- Cleanup of newly stored files after failed ingestion.

These are useful baseline protections, not a complete production upload-security system.

### Logging and audit records

Request logging uses a generated request ID and records request method, route template, status and duration.

Operation logging records operation name, outcome and duration without intentionally logging arguments, prompts or document content.

Upload and version-update audit events are persisted in the same database transaction as the corresponding document operation.

Logging and audit coverage are not comprehensive. Production logging configuration, retention and third-party library logging still require review.

## Findings and remediation priorities

### P0 — Required before production multi-user access

1. **Safe environment configuration**

   The inspected configuration defaults `APP_ENV` to `development`. If a deployment omits the variable, development identity behavior may be activated unintentionally.

   Remediation:
   - Require an explicit environment setting.
   - Reject missing or invalid values during startup.
   - Permit development identity only when development is explicitly selected.
   - Add tests for missing, invalid and production environment settings.

2. **Production authentication**

   The current identity dependency is development-only. It resolves a configured development user and does not validate JWTs, sessions, passwords or an external identity provider.

   Remediation:
   - Implement a production authentication mechanism such as JWT/OIDC.
   - Validate token issuer, audience, expiry and signature.
   - Derive the user identity only from validated credentials.
   - Add authentication and cross-user authorization tests.

### P1 — High-priority API and upload protections

1. Add rate limiting for expensive API operations.
2. Enforce request-body limits at the ASGI server or reverse-proxy layer, not only after multipart parsing.
3. Add DOCX expanded-size, compression-ratio, member-count and XML complexity protections.
4. Add tests for cross-tenant document update attempts.
5. Add tests for cross-tenant conversation access.
6. Review upload error handling to ensure internal paths, SQL details and secrets cannot leak through API responses.

### P2 — Defence in depth and audit coverage

1. Evaluate PostgreSQL row-level security as additional tenant isolation.
2. Define audit coverage for sensitive document access, retrieval, chat and administrative actions.
3. Configure explicit CORS origins if the frontend is served from a separate origin.
4. Define audit and application-log retention policies.

### P3 — Deployment hardening

1. Enforce HTTPS at the deployment edge.
2. Configure trusted-host validation.
3. Add appropriate security response headers.
4. Review production logging levels and third-party library logs.
5. Define storage permissions, encryption-at-rest, backups, retention and cleanup.
6. Evaluate malware scanning and upload quarantine.

## API protection observations

- The inspected `/health` endpoint returns a basic static health response.
- No rate-limiting implementation was identified in the reviewed source.
- No CORS middleware was identified in the inspected application setup.
- No deployment-level TLS, reverse-proxy or trusted-host configuration was verified.
- Chat and retrieval request models have input-size constraints, but these do not replace request-body limits.

## Test coverage gaps

The reviewed tests provide useful retrieval isolation and API validation coverage.

Additional tests should cover:

- Production authentication and inactive users.
- Missing or invalid environment configuration.
- Cross-tenant document updates.
- Cross-tenant conversation access.
- Full-text and hybrid tenant isolation.
- Request-body size enforcement.
- Malformed and oversized DOCX archives.
- Rate-limiting behavior.

## Final assessment

| Area | Review assessment |
|---|---|
| Application-level tenant filters | Implemented; existing tests cover retrieval isolation |
| Current-version retrieval isolation | Implemented |
| Conversation ownership | Present in inspected chat endpoint |
| Document update ownership | Present in inspected flow |
| Development authentication | Implemented, development-only |
| Production authentication | Not implemented |
| Full RBAC | Not implemented |
| Sensitive logging baseline | Implemented |
| Audit logging | Partial |
| Basic upload validation | Implemented |
| Production upload hardening | Incomplete |
| Rate limiting | Not implemented in reviewed source |
| PostgreSQL RLS | Not implemented or verified |
| Production deployment hardening | Not verified |

**Conclusion:** Continue local development and testing. Do not deploy as a production multi-tenant service until P0 authentication and environment-configuration issues are remediated and the high-priority upload/API protections are addressed.
