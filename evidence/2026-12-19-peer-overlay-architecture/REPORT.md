# Postfiatd peer overlay architecture evidence pack

Date: 2026-12-19
Pinned public source: postfiatorg/postfiatd commit
`0085a1ff885d6a446369cf73a4430f75af22be55`
("Merge pull request #50 from postfiatorg/hotfix/upstream-hardening-1.0.9",
2026-10-10). All source paths and symbols below were read from that pinned
tree. Nothing here was measured against a live network.

Labels used in the architecture map:

- **verified** — exercised by execution in this pack (the local harness model
  or the manifest/CI checks), or read directly from the pinned source text
  where the claim is about what the source says.
- **documented-only** — stated in pinned source comments/docs, not exercised.
- **unproven** — not established by this pack; no claim is made.

## Architecture map

| Boundary | Pinned source paths and symbols | Data flow | Failure behavior | Label |
|---|---|---|---|---|
| overlay transport boundary | `src/xrpld/overlay/Overlay.h` (`class Overlay`, `Overlay::Setup`, `socket_type`/`stream_type` = Beast TCP + SSL stream), `src/xrpld/overlay/detail/OverlayImpl.h` (`class OverlayImpl`), `src/xrpld/overlay/Peer.h` (`class Peer`), `src/xrpld/overlay/detail/Handshake.h`, `src/xrpld/overlay/README.md` (Handshake / HTTP upgrade sections) | TCP connection upgraded over HTTP, TLS stream established, session signature exchanged, then protocol messages flow through `Peer` objects owned by the overlay. | Handshake failure or no free slot returns an HTTP failure response (README example: "no slots available"); the connection is not promoted to a peer. | documented-only (transport not exercised; no live peers) |
| peer discovery / peer-store boundary | `src/xrpld/peerfinder/PeerfinderManager.h` (`PeerFinder::Manager`, `Config`, `Endpoint`), `src/xrpld/peerfinder/detail/Bootcache.h` (`class Bootcache`), `src/xrpld/peerfinder/detail/Livecache.h` (`class Livecache`), `src/xrpld/peerfinder/detail/Store.h`, `src/xrpld/peerfinder/README.md` | Bootcache persists bootstrap endpoints ranked by local utility; Livecache holds recently gossiped endpoints (`mtENDPOINTS`, `Tuning::maxHops = 6`, `liveCacheSecondsToLive = 30s`); Manager hands endpoints to the overlay via its callback interface. | Stale livecache entries expire after the TTL; bootcache trims above `bootcacheSize = 1000` entries pruning 10%; redirects capped at `maxRedirects = 30` per connection. | documented-only |
| peer table / capacity boundary | `src/xrpld/peerfinder/PeerfinderManager.h` (`Config::maxPeers`: "largest number of public peer slots … includes both inbound and outbound, but does not include fixed peers"), `src/xrpld/peerfinder/detail/Tuning.h` (`defaultMaxPeers = 21`), `src/xrpld/peerfinder/detail/Counts.h` (`class Counts`), `src/xrpld/overlay/Slot.h` (`class Slot`, `class Slots`) | Each connection consumes a slot counted by `Counts`; public slots are capped at `maxPeers`, fixed/reserved counted separately. | At capacity, new public connections are refused/redirected with alternate endpoints (`redirectEndpointCount = 10`); the local model returns `slot-full`/`table-full` and evicts oldest-public-first deterministically. | verified (local model cases `peer_table_capacity_cap`, `deterministic_eviction_ordering`; source text read at pin) |
| inbound vs outbound slot boundary | `src/xrpld/peerfinder/PeerfinderManager.h` (`Config::outPeers`, `Config::inPeers`, `wantIncoming`, `autoConnect`, `calcOutPeers()`), `src/xrpld/peerfinder/detail/Tuning.h` (`outPercent = 15`, `minOutCount = 10`) | Outbound target is the larger of `minOutCount` and `outPercent * maxPeers`; inbound fills the remainder of the public cap when `wantIncoming` is set. | A full outbound side does not consume inbound slots and vice versa in the model; source enforces the split through `Counts`. | verified (local model cases `inbound_outbound_slot_separation`, `default_outbound_target`) |
| duplicate connection boundary | `src/xrpld/peerfinder/detail/Logic.h` (duplicate incoming/connect checks returning `Result::duplicatePeer`), `src/xrpld/peerfinder/PeerfinderManager.h` (`Result::duplicatePeer`), `src/xrpld/overlay/detail/ConnectAttempt.cpp` (`fail("Duplicate connection")`), `src/xrpld/peerfinder/README.md` ("Prevent duplicate connections and connections to self") | A second connection for an already-connected peer key is detected in PeerFinder logic before activation, in either direction. | The duplicate attempt is rejected; the existing connection is kept. Model returns `duplicate-rejected` for both directions. | verified (local model case `duplicate_connection_rejection`; source checks read at pin) |
| reserved / preferred peer boundary | `src/xrpld/overlay/PeerReservationTable.h` (`struct PeerReservation`, `class PeerReservationTable`), `src/xrpld/peerfinder/Slot.h` (`Slot::reserved()`), `src/xrpld/peerfinder/detail/Logic.h` (`activate(..., bool reserved)`), `src/xrpld/peerfinder/detail/Fixed.h` (`class Fixed`), `src/xrpld/peerfinder/detail/Counts.h` (fixed/reserved counted outside public cap) | Reserved/fixed peers are activated with the reserved flag and do not consume public `maxPeers` slots; fixed peers are reconnected persistently. | A reserved peer connects even when public slots are full (model: `connected-reserved`); failure of a fixed peer schedules retry via the backoff table instead of dropping it. | verified (local model case `reserved_peer_slot`; source text read at pin) |
| banned peer / reconnect boundary | No explicit ban-list symbol was found in `src/xrpld/overlay/` or `src/xrpld/peerfinder/` at the pin; the only "banned" mention is prose in `src/xrpld/overlay/README.md` (resource/load context: warned, disconnected, or banned). Nearest mechanisms: `src/xrpld/peerfinder/detail/Tuning.h` (`recentAttemptDuration = 60s`), `src/xrpld/peerfinder/detail/Logic.h` (squelch expiry), `Config::ipLimit` per-IP inbound limit. | Reconnect suppression in source is time-based squelching of recent attempts plus per-IP limits, not a named ban list in these modules. | The local model exercises a generic ban/unban policy (`banned-rejected`, expiry, manual unban) as a policy model only; this does not establish that postfiatd implements that exact ban policy in the overlay/peerfinder modules. | documented-only for squelch/ipLimit; unproven for a ban list in these modules |
| backoff / retry boundary | `src/xrpld/peerfinder/detail/Tuning.h` (`connectionBackoff` minutes table {1,1,2,3,5,8,13,21,34,55}, `secondsPerConnect = 10`), `src/xrpld/peerfinder/detail/Fixed.h` (`Fixed::failure()` caps index at `size-1`, `Fixed::success()` resets) | Each failed fixed-peer connection advances the failure count; next attempt is scheduled `connectionBackoff[min(failures, 9)]` minutes later; success resets to zero. | Delay grows along the table and saturates at 55 minutes; it never exceeds the cap. Model reproduces the exact sequence including saturation. | verified (local model case `backoff_growth_with_cap`) |
| bounded reconnect queue boundary | `src/xrpld/peerfinder/detail/Tuning.h` (`maxConnectAttempts = 20`, `secondsPerConnect = 10`), `src/xrpld/peerfinder/detail/Counts.h` (attempts remaining = `maxConnectAttempts - m_attempts`, zero when at bound) | Connection attempts are batched every `secondsPerConnect` seconds with at most `maxConnectAttempts` simultaneous attempts. | At the bound, no further attempts are issued until slots free up; the model queue returns `queue-full-abort` on overflow and the harness exits non-zero on any case failure. | verified (local model case `bounded_reconnect_queue_full_abort`) |
| clean-clone reproducibility boundary | This pack: `harness/model.py`, `MANIFEST.sha256`, `clean-clone-transcript.txt`, `.github/workflows/ci.yml` (clean-clone job clones the public repo and checks out the exact submitted commit, then re-runs harness + manifest verification) | A fresh clone at the submitted commit re-runs the deterministic harness and verifies every manifest hash. | Any missing/changed file fails manifest verification and the CI job. | verified (CI clean-clone job + local transcript) |
| tamper detection boundary | This pack: `MANIFEST.sha256`, CI tamper step (copy evidence to a temp dir, flip one byte, manifest verification must fail/abort) | Manifest hashes bind report, index, harness, logs and transcript contents. | One-byte change makes `sha256sum -c` fail; CI asserts that failure (job fails if verification unexpectedly passes). | verified (CI tamper step) |

## Harness

`harness/model.py` is standard-library-only Python, no network, no live
peers, no secrets. It emits a JSON summary naming every case with expected
outcome, actual outcome and pass/fail, plus `overall_pass`, and exits
non-zero on any failure. Cases: `peer_table_capacity_cap`,
`deterministic_eviction_ordering`, `inbound_outbound_slot_separation`,
`duplicate_connection_rejection`, `reserved_peer_slot`,
`banned_peer_reconnect_block`, `ban_expiry_reconnect`,
`manual_unban_reconnect`, `backoff_growth_with_cap`,
`bounded_reconnect_queue_full_abort`, `default_outbound_target`,
`recent_attempt_window_seconds`. Captured output: `logs/harness.json` and
`logs/harness.log`.

## What this does not prove

- It does not prove live overlay behavior: no postfiatd binary was run and
  no live peers were contacted.
- It does not prove NAT traversal, DoS resistance, eclipse resistance, or
  validator safety; none of those were tested.
- The harness is a local policy model mirroring constants and semantics read
  from the pinned source; passing model cases do not prove the C++
  implementation behaves identically under concurrency, partial failure, or
  adversarial input.
- The banned-peer cases model a generic policy; at the pinned commit no
  explicit ban-list symbol was found in the overlay/peerfinder modules, so
  no ban-list claim is made for postfiatd itself.
- Source reading was limited to the overlay and peerfinder modules (plus
  their READMEs) at the pinned commit; other modules (resource manager,
  server handoff, validator list) may add behavior not mapped here.

## Negative / transition cases

Added 2026-12-19. Each case is exercised by the local harness model with
expected-vs-actual JSON output in `logs/harness.json`; the postfiatd
citation is the pinned-commit source the model mirrors. Label for all four:
**verified** as local-model behavior against the cited source semantics;
live-network behavior remains **unproven** (see "What this does not prove").

| Case | Harness JSON case name | Expected vs actual | Pinned postfiatd citation |
|---|---|---|---|
| handshake timeout | `handshake_timeout` | pending at 14s, `timeout-fail` at 15s, `connected` if completed before expiry | `src/xrpld/overlay/detail/ConnectAttempt.cpp:124` (`timer_.expires_from_now(std::chrono::seconds(15))`), `:155` (`fail("Timeout")` in `onTimer`) |
| oversized messages | `oversized_message_rejection` | admitted at 64MiB-1, `dropped-oversized` at 64MiB and above | `src/xrpld/overlay/Message.h:34` (`maximiumMessageSize = megabytes(64)`), `src/xrpld/overlay/detail/Message.cpp:45` (`if (messageBytes >= maximiumMessageSize)` drops the message, leaving an empty unsendable buffer) |
| unknown message types | `unknown_message_type_ignored` | known type `handled`, unknown type `ignored-unknown`, connection kept | `src/xrpld/overlay/detail/ProtocolMessage.h:492` (dispatch to `handler.onMessageUnknown(header->message_type)`), `src/xrpld/overlay/detail/PeerImp.cpp:1070` (`PeerImp::onMessageUnknown` is a no-op TODO) |
| connection-state transitions | `connection_state_transitions` | connect→connected→active→closing `ok`; closing→active and accept→active `illegal-transition` | `src/xrpld/peerfinder/Slot.h:37` (`enum State { accept, connect, connected, active, closing }`) |
