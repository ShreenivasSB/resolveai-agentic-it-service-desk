---
doc_id: KB-013
title: Synthetic Major Outage Response Playbook
category: outage
version: "2.4"
last_updated: "2026-11-15"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT playbook created exclusively for the ResolveAI simulated enterprise environment.

# Major Outage Response Playbook

## Detection Criteria
- Multiple employees or an entire department unable to reach a core enterprise service (`SVC-EMAIL-EX`, `SVC-VPN-GW`, `SVC-SSO-AUTH`, `SVC-CORP-NET`).
- `check_service_status` reports `status` as `outage` or `down` with elevated `error_rate_pct`.

## Mandatory Response
1. Assign `impact = "department"` or `"enterprise"` and compute `P1`/`P2` deterministically.
2. Collect service health evidence via `check_service_status` and related historical incidents.
3. **Do not** execute local client fixes or unauthorized infrastructure changes.
4. Escalate immediately to Major Incident Management / Infrastructure Operations with full evidence summary.
