---
doc_id: KB-015
title: Synthetic Incident Closure & Verification Criteria
category: policy
version: "2.0"
last_updated: "2026-10-08"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT policy created exclusively for the ResolveAI simulated enterprise environment.

# Incident Closure Criteria

## Verification Before Resolution
An incident MUST NOT be marked `Resolved` or `Closed` unless:
1. Diagnostic evidence supports the root cause.
2. Any permitted remediation action has actually executed and updated persistent state.
3. A **post-remediation verification check** confirms the simulated issue is resolved (e.g., VPN healthy, account active, cache clean, permission active).
4. If verification fails after permitted retries, the incident MUST be **Escalated** with clear failure details.
