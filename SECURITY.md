# Security Policy

## Supported scope

The current local application and this repository are supported. API keys and
provider credentials must remain outside source control.

## Reporting a vulnerability

Please report security concerns privately to the repository maintainer rather
than opening a public exploit issue. Include a clear reproduction, affected
endpoint or file, impact, and suggested mitigation if known.

## Security boundaries

- The default web bind is loopback-only.
- Provider keys are encrypted at rest and omitted from public responses.
- Provider URLs are validated; private/loopback targets require an explicit
  `AI_AGENT_ALLOW_PRIVATE_PROVIDERS=true` setting.
- Static responses include CSP, frame denial, MIME sniffing protection, and
  referrer controls.
- API requests have same-origin and rate-limit checks.
- Uploaded knowledge is limited to UTF-8 text formats and a 20 MB request cap.
