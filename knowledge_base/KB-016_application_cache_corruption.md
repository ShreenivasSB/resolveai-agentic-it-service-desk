---
doc_id: KB-016
title: Synthetic Corporate Application Cache Corruption Runbook
category: application
version: "1.5"
last_updated: "2026-10-20"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT runbook created exclusively for the ResolveAI simulated enterprise environment.

# Application Cache Corruption Runbook

## Symptoms
- Corporate web or desktop application hangs, throws stale session errors, or fails to render data despite `service.status == "healthy"` and valid user permissions.

## Diagnostic Flow
1. Run `check_application_access` to verify entitlement (`status == "active"`) and inspect `cache_health` and `application.status`.
2. Run `check_service_status` on the backing service.

## Remediation
- If `cache_health == "corrupted"` and the backing service is `healthy`, run `clear_application_cache` (Level 2 low-risk action).
- Re-run `check_application_access` to verify `cache_health == "clean"`.
- If `cache_health` remains `corrupted` or application status remains `degraded`/`down` after retry, escalate to Application Engineering.
