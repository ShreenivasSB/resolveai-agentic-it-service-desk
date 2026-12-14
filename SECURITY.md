# ResolveAI demo security

Run ResolveAI on loopback with synthetic data. The packaged bearer tokens allow switching demo personas and are publicly documented. A hosted deployment would require real identity, secret rotation, transport protection, access review and operational monitoring.

The backend scopes incident and account access to the requester or authorized reviewer role. Sensitive remediation binds the reviewer decision to an incident, canonical action parameters, and an expiration. Approval recovery runs at API startup. Keep the app database, LangGraph checkpoint database and companion delivery lock on the same persistent local deployment. The app and graph commit separately. Governance recording and remediation checks cover the tested replay cases, while transaction and process failures outside those cases should be investigated with the audit trace.

Knowledge and user content can influence model responses. Published runs exercise basic prompt-injection detection and action-policy enforcement. Quote validation establishes that text appears in a selected excerpt. It does not prove the claim follows from that excerpt. Use the offline mock for reproducible demonstrations, and keep all model inputs and audit outputs synthetic.
