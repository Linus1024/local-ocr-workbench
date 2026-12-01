# Security Policy

## Local-only deployment

The WebUI and task center are designed for loopback-only use. They do not
implement authentication, authorization, CSRF protection for a public origin,
or multi-user isolation.

Do not expose ports 7860 or 7871 directly to a LAN or the internet. If remote
access is required, place the services behind an authenticated reverse proxy and
review all file-serving endpoints first.

## Reporting

Do not include user documents, OCR output, database files, logs, API keys, or
absolute local paths in a public issue. Report vulnerabilities privately to the
repository maintainer.
