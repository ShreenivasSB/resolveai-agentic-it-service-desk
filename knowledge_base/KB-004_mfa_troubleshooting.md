---
doc_id: KB-004
title: Synthetic Multi-Factor Authentication (MFA) Troubleshooting Guide
category: account
version: "1.8"
last_updated: "2026-10-02"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT guide created exclusively for the ResolveAI simulated enterprise environment.

# MFA Troubleshooting Guide

## Common Symptoms
- Push notifications not arriving on corporate mobile device.
- TOTP codes rejected due to device clock drift.
- Employee replaced phone and needs MFA re-enrollment (`mfa_status == "reset_required"`).

## Diagnostic Steps
1. Execute `check_account_status` to inspect `mfa_status`.
2. Execute `check_service_status` on `SVC-SSO-AUTH` to rule out identity provider latency.

## Escalation Rule
Re-binding MFA hardware tokens or clearing MFA enrollment cannot be auto-remediated without identity verification; escalate to IAM Support if `mfa_status != "enrolled"`.
