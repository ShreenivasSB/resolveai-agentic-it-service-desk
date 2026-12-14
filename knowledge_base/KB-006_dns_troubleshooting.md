---
doc_id: KB-006
title: Synthetic Enterprise DNS Resolution Troubleshooting
category: network
version: "1.6"
last_updated: "2026-08-19"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT troubleshooting document created exclusively for the ResolveAI simulated enterprise environment.

# DNS Resolution Troubleshooting

## Indicators
- Internal hostnames (`*.corp.resolveai.sim`) fail to resolve while IP connectivity remains active.
- Device reports misconfigured `dns_server` outside the corporate `10.20.0.x` range.

## Diagnostic Actions
1. Run `check_network_connectivity` and `get_device_information`.
2. Run `check_service_status("SVC-CORE-DNS")` to confirm core DNS health.

## Remediation
- If `vpn_profile_status` is stale alongside incorrect DNS, run `refresh_vpn_configuration` to restore corporate split-DNS resolvers.
- If `SVC-CORE-DNS` is degraded or down, escalate to Network Infrastructure (`P1`).
