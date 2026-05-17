# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in tacit-kb, please report it responsibly:

- **Email**: (configure your security contact email here)
- **Do NOT** open a public GitHub issue for security vulnerabilities
- We will acknowledge receipt within 48 hours and aim to release a fix within 7 days

## Security Practices

| Asset | Storage | Policy |
|-------|---------|--------|
| API keys (ZAI_API_KEY, etc.) | Environment variables only | Never in source |
| KB vault contents | Local disk only | Never committed |
| Personal data | Excluded by .gitignore | Sanitized before publish |

## Supported Versions

| Version | Supported |
|---------|-----------|
| 0.1.x   | Yes       |

## Scope

This project handles personal knowledge management. Vulnerabilities that could expose:
- API keys stored in env variables
- Local file system paths
- KB content that users intend to keep private

...are considered in scope for responsible disclosure.
