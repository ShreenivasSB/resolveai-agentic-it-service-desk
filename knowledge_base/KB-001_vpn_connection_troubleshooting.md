---
doc_id: KB-001
title: Synthetic Enterprise VPN Connection Troubleshooting SOP
category: vpn
version: "2.3"
last_updated: "2026-10-15"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT troubleshooting procedure created exclusively for the ResolveAI simulated enterprise environment.

# VPN Connection Troubleshooting SOP

## Scope
Applies to corporate remote-access VPN failures, split-tunnel routing drops, and expired client VPN profiles on managed laptops.

## Diagnostic Steps
1. Run `check_vpn_status` for the employee's device to inspect `vpn_profile_status` and gateway reachability.
2. Run `check_network_connectivity` to verify corporate DNS (`10.20.0.10`) and base internet connectivity.
3. Run `check_service_status` for `SVC-VPN-GW` to confirm the regional VPN gateway is not experiencing a wider outage.

## Remediation Rules
- If `SVC-VPN-GW` is `down` or `outage`, do **not** attempt client-side fixes; escalate to Network Operations (`P1`/`P2`).
- If `vpn_profile_status` is `stale`, `corrupted`, or `expired` while `SVC-VPN-GW` is `healthy`, execute `refresh_vpn_configuration` (Level 2 low-risk action).
- If the employee's account is `locked`, follow **KB-002** (`unlock_simulated_account` requires Level 3 human approval).

## Verification Criteria
Re-run `check_vpn_status` and `check_network_connectivity` after remediation. Confirm `vpn_profile_status == "healthy"` and `network_status == "connected"`.
