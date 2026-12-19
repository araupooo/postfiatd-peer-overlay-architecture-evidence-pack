# Index — 2026-12-19 peer overlay architecture

- [REPORT.md](REPORT.md) — architecture map for every named boundary,
  harness description, and "What this does not prove".
- [harness/model.py](harness/model.py) — deterministic, standard-library-only
  Python model: peer-table capacity, eviction ordering, inbound/outbound
  slots, duplicate rejection, reserved slot, ban/unban policy model, backoff
  growth with cap, bounded reconnect queue.
- [logs/harness.json](logs/harness.json) — machine-readable harness summary
  (every case, expected vs actual, pass/fail, overall pass).
- [logs/harness.log](logs/harness.log) — unedited harness run output.
- [MANIFEST.sha256](MANIFEST.sha256) — SHA-256 manifest over the artifacts in
  this directory.
- [clean-clone-transcript.txt](clean-clone-transcript.txt) — clean-clone
  re-run transcript (harness + manifest verification).
- Repository CI: `.github/workflows/ci.yml` at the repo root runs the harness,
  verifies the manifest, proves one-byte tamper detection, and performs a
  public clean-clone check at the exact submitted commit.

Run locally:

```sh
python3 harness/model.py
sha256sum -c MANIFEST.sha256
```
