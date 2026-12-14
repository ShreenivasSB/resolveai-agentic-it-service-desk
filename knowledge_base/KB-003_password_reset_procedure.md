---
doc_id: KB-003
title: Synthetic Password Reset Standard Operating Procedure
category: password
version: "2.0"
last_updated: "2026-09-20"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT procedure created exclusively for the ResolveAI simulated enterprise environment.

# Password Reset Procedure

## Trigger Conditions
- Employee reports expired corporate password (`password_expired == true`) or forgotten credentials.
- Employee cannot authenticate to SSO or corporate workstation.

## Mandatory Checks
1. Run `check_account_status` to confirm whether the account is `active`, `locked`, or `disabled`.
2. If the account is `disabled` due to offboarding or security hold, do **not** reset password; escalate to IAM Security.
3. Password reset (`request_password_reset`) is a **Level 3 Sensitive Action** requiring human reviewer approval.

## Verification
After approval and execution of `request_password_reset`, re-run `check_account_status` to verify `password_reset_pending == true` or `password_expired == false`.
