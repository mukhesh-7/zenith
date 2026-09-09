# Security policy

## Reporting a vulnerability

**Please do not open a public issue for a security problem.**

Report it privately through
[GitHub's private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
on this repository, or email the maintainer at `<SET-A-CONTACT-ADDRESS>`.

Please include what you did, what happened, and what you expected. A proof of concept
helps but is not required.

## Scope

Zenith reads untrusted pages from the open internet and stores what it finds, so the
interesting attack surface is the ingestion path:

| Area | What matters |
| --- | --- |
| Egress | A connector may only reach the domain it declares. Bypassing the allowlist is a vulnerability. |
| Raw capture | Stored responses are untrusted bytes. Anything that turns a capture into code execution is a vulnerability. |
| Prompt injection | The analysis LLM gets no tools, no database and no network — only a frozen evidence set. An escape from that is a vulnerability. |
| Secrets | Credentials must never appear in code, configuration, the database, logs, or error responses. |
| API | Everything under `/api` is currently unauthenticated and unversioned by design (Phase 12 owns auth). Do not deploy it on a public interface. |

## Known limitations, deliberately accepted

These are documented rather than hidden, and are not vulnerabilities today:

- **No API authentication.** Phase 12. Run behind a trusted network or a proxy that
  authenticates for you.
- **`POST /api/discover` and `/api/notifications/test`** cause outbound traffic and are
  gated on `ZENITH_DEBUG` for exactly that reason. Do not enable debug in a deployed
  environment; the configuration model refuses to start if you try.
- **The rate limiter is per-process, not distributed.** Two replicas will together
  exceed a source's declared rate. Phase 4.

## Handling of credentials

- Configuration is read from the environment and validated at boot; nothing else reads
  `os.environ`.
- Log output passes through a redactor that blanks credential-shaped keys.
- URLs in error messages and logs are reduced to scheme and host, because a credential
  can live in a path segment or a query string and there is no reliable way to tell
  which part is secret.
- A `.env` file is never committed. If you believe a credential of yours has been
  exposed, rotate it first and report second.
