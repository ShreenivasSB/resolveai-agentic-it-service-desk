---
doc_id: KB-017
title: Synthetic Slow System Performance Diagnostic Guide
category: performance
version: "1.4"
last_updated: "2026-09-10"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT guide created exclusively for the ResolveAI simulated enterprise environment.

# Slow System Performance Diagnostic Guide

## Diagnostic Checks
1. Run `get_device_information` to inspect `cpu_load_pct` and `memory_used_pct`.
2. Check if high load correlates with a degraded corporate application (`check_application_access`).

## Action Policy
- If `cpu_load_pct > 90` or `memory_used_pct > 90` persistently, do **not** run destructive OS commands; provide safe manual troubleshooting instructions (close heavy background tabs, reboot endpoint) or escalate to Desktop Support if hardware upgrade is needed.
- If an application cache is corrupted, clear cache via `clear_application_cache`.
