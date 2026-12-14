---
doc_id: KB-008
title: Synthetic Application Permission & Entitlement Management
category: access
version: "2.4"
last_updated: "2026-11-05"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT policy created exclusively for the ResolveAI simulated enterprise environment.

# Application Permission Management

## Governance Policy
- Granting or upgrading application access (`request_access_permission`) is a **Level 3 Sensitive Action**.
- Explicit human reviewer approval is mandatory before modifying an employee's entitlement record.
- Temporary contractor or admin-level access requests require manager/reviewer justification.

## Diagnostic Flow
1. Run `check_application_access` for the employee and target `app_code`.
2. Inspect current `status` (`active`, `revoked`, `pending`, or `missing`) and `access_level`.
3. Verify `application.status` via `check_service_status` if the user receives HTTP 500 rather than 403 Forbidden.

## Verification
After human approval and execution of `request_access_permission`, re-run `check_application_access` and verify `status == "active"`.
