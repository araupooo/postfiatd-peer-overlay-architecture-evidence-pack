# Postfiatd peer overlay architecture evidence pack

Architecture map of postfiatd peer overlay / peer management at a pinned
public commit, with a deterministic local model of peer-table capacity,
eviction ordering, inbound/outbound slot separation, duplicate-connection
rejection, reserved peers, ban/unban policy, connection backoff, and the
bounded reconnect queue.

Latest evidence: `evidence/2026-12-19-peer-overlay-architecture/`
(report, index, harness, logs, SHA-256 manifest, clean-clone transcript).

CI runs the harness, verifies the manifest, proves one-byte tamper
detection, and re-runs everything from a public clean clone at the exact
commit.
