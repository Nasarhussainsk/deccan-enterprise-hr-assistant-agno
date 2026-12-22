# Known gaps

The owner confirms that the HR database is fabricated project data and approved for public publication, and that the project-authored handbook is cleared for public publication. These approvals address the data and handbook only; they do not establish a license for the application source or resolve third-party dependency terms.

- **Licensing follow-up:** Original project-authored code now has an MIT `LICENSE`, and `THIRD_PARTY_NOTICES.md` records the locked package licenses and bundled notices. The Hatchling build closure is not pinned by `uv.lock` and needs refreshing when the build backend changes. The final Docker image has not yet been inspected to confirm notice retention. See [licensing.md](licensing.md).
- Demo authentication accepts a known username without a password. OIDC/JWKS tests use locally generated keys; no real identity provider, deployment TLS, or provider outage behavior has been verified.
- Handbook prompt-injection detection uses known phrase patterns and cannot identify every adversarial or obfuscated instruction.
- Citation validation proves a citation matches a chunk retrieved for the current request; it does not prove the generated prose faithfully interprets that policy.
- Ingestion deletes and recreates `deccan_handbook_v1` in place. There is no staging/rollback promotion, so an interrupted ingestion can leave the collection unavailable or incomplete.
- Cross-role live citation testing recorded one verified HR Admin citation, three safe fallbacks (Employee, Manager, Payroll Admin), and no API errors. A separate focused Employee citation and one live Docker Employee citation passed. This does not prove reliable citations for every question or role.
- The frontend currently displays the answer, not the structured `sources` citation list.
- Local tracing is opt-in and stores scrubbed spans in SQLite. A live Docker chat trace was persisted. Hosted tracing is not configured; storage-side scrubbing does not replace filesystem access controls, encryption, retention, or a full privacy review.
- No HR write or approval workflows are implemented.
- The latest completed automated suite is **73 passed, 0 failed**. Docker build/runtime checks and the focused live Employee chat passed locally; see [testing.md](testing.md). These checks do not establish production readiness.

For tested scenarios and remaining security coverage, see [testing.md](testing.md) and [security.md](security.md).
