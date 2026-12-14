---
doc_id: KB-014
title: Synthetic Endpoint Device Compliance Policy
category: device
version: "1.7"
last_updated: "2026-09-25"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT policy created exclusively for the ResolveAI simulated enterprise environment.

# Device Compliance Policy

## Compliance Checks
- Managed endpoints must report `compliance_status == "compliant"` and an up-to-date VPN client (`>= 5.0.0`).
- Devices marked `non_compliant` or `quarantined` are automatically blocked from internal applications and VPN gateways until endpoint security remediation completes.
- Verify device state using `get_device_information`. Non-compliant or missing device records must be escalated to Endpoint Security.
