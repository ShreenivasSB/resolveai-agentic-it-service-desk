---
doc_id: KB-019
title: Synthetic Remote Wi-Fi and Corporate Proxy Troubleshooting
category: network
version: "1.3"
last_updated: "2026-08-30"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT guide created exclusively for the ResolveAI simulated enterprise environment.

# Remote Wi-Fi & Proxy Troubleshooting

## Indicators
- Intermittent packet drops on home Wi-Fi or corporate proxy timeout.
- Device `network_status` shows `limited` or `disconnected`.

## Diagnostic & Guidance
1. Run `check_network_connectivity` and `check_vpn_status`.
2. If `network_status == "disconnected"` locally (home ISP offline), automated remote remediation cannot restore physical Wi-Fi; provide manual troubleshooting instructions and escalate if hardware NIC fault is suspected.
