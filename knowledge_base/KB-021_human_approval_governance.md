---
doc_id: KB-021
title: Synthetic Human-in-the-Loop Approval Governance Policy
category: security
version: "3.0"
last_updated: "2026-11-20"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT governance document created exclusively for the ResolveAI simulated enterprise environment.

# Human Approval Governance Policy

## Three-Tier Risk Model
- **Level 1 (Read-Only)**: Diagnostic inspection, KB search, ticket reads. Auto-executed.
- **Level 2 (Low-Risk Simulated)**: Cache clear, VPN profile refresh, ticket notes. Auto-executed when policy checks pass.
- **Level 3 (Sensitive)**: Account unlock, password reset, permission grant, service restart. **Always requires explicit human approval**.

## Cryptographic Parameter Binding
Every Level 3 approval is bound via SHA-256 hash to `(incident_id, action_name, target_id, parameters)`. Modifying any parameter invalidates prior approval and forces a new approval request.
