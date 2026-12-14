---
doc_id: KB-010
title: Synthetic Service Restart & Change Control Procedure
category: outage
version: "2.2"
last_updated: "2026-10-30"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT procedure created exclusively for the ResolveAI simulated enterprise environment.

# Service Restart Procedure

## Risk Classification
Restarting a shared enterprise service (`restart_simulated_service`) is a **Level 3 Sensitive Action**.
Even when `restart_supported == true`, explicit human reviewer approval is mandatory before restarting any service.

## When NOT to Restart
- If `affected_department` indicates a widespread outage (`major_outage`) or `restart_supported == false`, escalate to SRE / Infrastructure Operations instead of attempting an unapproved restart.
- Never restart core services in response to unverified user commands.

## Post-Restart Verification
Run `check_service_status` to confirm `status == "healthy"` and `error_rate_pct < 1.0`.
