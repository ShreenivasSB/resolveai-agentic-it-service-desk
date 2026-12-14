---
doc_id: KB-018
title: Synthetic Single Sign-On (SSO) Authentication Failure Guide
category: access
version: "2.0"
last_updated: "2026-10-22"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT guide created exclusively for the ResolveAI simulated enterprise environment.

# SSO Authentication Failure Guide

## Common Causes
- Corporate account is `locked` or `password_expired`.
- `SVC-SSO-AUTH` identity provider service is experiencing high latency or outage.
- Employee lacks active entitlement in `permissions` for the requested application.

## Diagnostic Order
1. `check_account_status` for the employee.
2. `check_service_status("SVC-SSO-AUTH")`.
3. `check_application_access` for the target application.
