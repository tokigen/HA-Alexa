# Security policy

## Reporting

Please report vulnerabilities privately via GitHub's **Security →
Report a vulnerability** (private vulnerability reporting) on this
repository. Do not open a public issue for security problems, and never
include secrets, tokens, webhook IDs, or parts of a real deployment
config in a report.

## Deployment expectations

This project intentionally exposes a small, authenticated endpoint to
the internet so AWS Lambda can reach your Home Assistant. The design
assumes:

- HTTPS with a valid certificate in front of the proxy (never plain HTTP)
- A long random HMAC secret shared only between the Lambda and proxy
- Unguessable HA webhook IDs treated as secrets (they are capability URLs)
- A dedicated, least-privilege HA user for the proxy's token
- No sensitive actions (locks, gates, alarm disarm) as single-step
  voice webhooks without confirmation checks in the automation

If you deploy differently, you are outside the tested security model.
