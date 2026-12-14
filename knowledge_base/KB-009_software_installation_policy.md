---
doc_id: KB-009
title: Synthetic Software Installation & Licensing Policy
category: software
version: "1.9"
last_updated: "2026-09-14"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT policy created exclusively for the ResolveAI simulated enterprise environment.

# Software Installation Policy

## Policy Rules
- Employees may only install enterprise-approved software listed in the Approved Software Catalog.
- Unlicensed commercial software, unapproved developer tools, or admin-level OS package installs require **Software Asset Management (SAM)** approval and cannot be executed by automated Level 1/2 tools.
- Do not fabricate software deployment scripts or claim installation succeeded.

## Recommended Handling
1. Check `get_device_information` for OS compatibility and `compliance_status`.
2. Verify whether the requested software corresponds to a managed application via `check_application_access`.
3. Escalate paid license or unapproved binary requests to Desktop Engineering / SAM.
