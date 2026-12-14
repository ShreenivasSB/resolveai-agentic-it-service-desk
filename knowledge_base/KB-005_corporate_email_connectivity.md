---
doc_id: KB-005
title: Synthetic Corporate Email Connectivity & Outage Runbook
category: email
version: "2.5"
last_updated: "2026-11-10"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT runbook created exclusively for the ResolveAI simulated enterprise environment.

# Corporate Email Connectivity Runbook

## Triage Rules
- If multiple users or an entire department cannot access corporate email, classify impact as `department` or `enterprise` (`P1` or `P2` via priority matrix).
- Always inspect `SVC-EMAIL-EX` using `check_service_status` before attempting local client fixes.

## Diagnostic Flow
1. Run `check_service_status("SVC-EMAIL-EX")` to inspect service availability, `error_rate_pct`, and `affected_department`.
2. Run `check_account_status` and `check_application_access` for `APP-OUTLOOK` if the outage is isolated to one employee.

## Remediation & Escalation
- If `SVC-EMAIL-EX` shows `outage` or `down` affecting a department, **do not** perform unauthorized infrastructure changes; escalate immediately to Messaging & Infrastructure Engineering (`P1`/`P2`).
- If `SVC-EMAIL-EX` is `healthy` and `APP-OUTLOOK` shows `cache_health == "corrupted"` for a single user, execute `clear_application_cache` (Level 2) and verify.
