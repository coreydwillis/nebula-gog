# Security Policy

## Supported Versions

Only the latest release of Nebula receives security updates.

| Version | Supported |
| ------- | --------- |
| Latest release | Yes |
| Older releases | No |

## Reporting a Vulnerability

Please do not open a public GitHub issue for security vulnerabilities.

Instead, report security issues privately using GitHub Security Advisories on this repository:
https://github.com/coreydwillis/nebula-gog/security/advisories/new

Include:
- A clear description of the issue and its potential impact.
- Steps to reproduce or a proof of concept.
- The affected OS (Linux, macOS, or Windows) and Nebula version.

You can expect an acknowledgement within 72 hours.

## Security Design Notes

- GOG OAuth tokens are stored locally with `0600` file permissions and are never included in backups or cross-device sync folders.
- Downloads, self-updates, and Galaxy depot transfers require HTTPS and validate extracted archive and depot paths against path traversal.
