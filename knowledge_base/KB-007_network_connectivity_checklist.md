---
doc_id: KB-007
title: Synthetic Network Connectivity Diagnostic Checklist
category: network
version: "2.1"
last_updated: "2026-10-28"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT checklist created exclusively for the ResolveAI simulated enterprise environment.

# Network Connectivity Checklist

## Standard Verification Sequence
1. Inspect endpoint device network status via `get_device_information`.
2. Check internal gateway and DNS reachability via `check_network_connectivity`.
3. Check VPN tunnel state via `check_vpn_status` when the user is remote.
4. Check `SVC-CORP-NET` via `check_service_status` if multiple users report packet loss.

## Escalation Criteria
Physical ISP outages, switch port hardware faults, or core router failures require immediate escalation to Network Operations with diagnostic logs attached.
