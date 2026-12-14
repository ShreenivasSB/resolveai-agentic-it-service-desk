---
doc_id: KB-011
title: Synthetic Incident Priority Matrix & SLA Policy
category: policy
version: "3.0"
last_updated: "2026-11-12"
synthetic: true
---

> **SYNTHETIC POLICY NOTICE**: This document is a synthetic IT policy created exclusively for the ResolveAI simulated enterprise environment.

# Incident Priority Matrix

Priority is calculated deterministically from **Impact** and **Urgency**:

| Impact \ Urgency | Critical | High | Medium | Low |
|---|---|---|---|---|
| **Enterprise** | P1 | P1 | P2 | P3 |
| **Department** | P1 | P2 | P2 | P3 |
| **Individual** | P2 | P3 | P3 | P4 |
| **Low** | P3 | P4 | P4 | P4 |

## Priority Definitions
- **P1**: Critical business-wide or department-wide disruption (15-min response SLA).
- **P2**: High-impact incident affecting important operations or VIP workflows (1-hour response SLA).
- **P3**: Individual or limited user disruption with workaround possible (4-hour response SLA).
- **P4**: Low-priority request or minor issue (24-hour response SLA).
