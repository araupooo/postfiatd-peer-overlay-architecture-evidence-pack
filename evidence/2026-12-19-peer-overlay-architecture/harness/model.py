#!/usr/bin/env python3
"""Deterministic local model of postfiatd peer-overlay management policies.

Standard library only. No network access, no live peers, no secrets.
This exercises a local model of the policies named in the report; it does
not execute postfiatd and does not prove live overlay behavior.

Constants mirrored from public source at the pinned commit:
- PeerFinder Tuning::defaultMaxPeers = 21, outPercent = 15,
  minOutCount = 10, maxConnectAttempts = 20, secondsPerConnect = 10
  (src/xrpld/peerfinder/detail/Tuning.h)
- PeerFinder Tuning::connectionBackoff minutes table
  {1, 1, 2, 3, 5, 8, 13, 21, 34, 55} (same file), indexed by
  Fixed::failure() with the index capped at size-1
  (src/xrpld/peerfinder/detail/Fixed.h)
- PeerFinder Tuning::recentAttemptDuration = 60 seconds (same Tuning.h)
"""
import json
import sys

BACKOFF_MINUTES = [1, 1, 2, 3, 5, 8, 13, 21, 34, 55]
DEFAULT_MAX_PEERS = 21
OUT_PERCENT = 15
MIN_OUT_COUNT = 10
MAX_CONNECT_ATTEMPTS = 20
RECENT_ATTEMPT_SECONDS = 60


class PeerTable:
    """Local model: public slots capped, fixed/reserved outside the cap.

    Mirrors PeerFinder::Config::maxPeers semantics ("largest number of
    public peer slots ... includes both inbound and outbound, but does
    not include fixed peers", PeerfinderManager.h) and Counts tracking
    of fixed/reserved separately (detail/Counts.h).
    """

    def __init__(self, max_peers, out_slots, reserved_keys=()):
        self.max_peers = max_peers
        self.out_slots = out_slots
        self.in_slots = max_peers - out_slots
        self.peers = {}  # key -> {"direction": str, "seq": int, "fixed": bool}
        self.reserved_keys = set(reserved_keys)
        self.banned_until = {}  # key -> expiry time (model policy)
        self.seq = 0

    def _public_count(self, direction=None):
        return sum(
            1
            for p in self.peers.values()
            if not p["fixed"] and (direction is None or p["direction"] == direction)
        )

    def connect(self, key, direction, now=0, fixed=False):
        if key in self.peers:
            return "duplicate-rejected"
        if self.banned_until.get(key, -1) > now:
            return "banned-rejected"
        if fixed or key in self.reserved_keys:
            self.seq += 1
            self.peers[key] = {"direction": direction, "seq": self.seq, "fixed": True}
            return "connected-reserved"
        cap = self.out_slots if direction == "out" else self.in_slots
        if self._public_count(direction) >= cap:
            return "slot-full"
        if self._public_count() >= self.max_peers:
            return "table-full"
        self.seq += 1
        self.peers[key] = {"direction": direction, "seq": self.seq, "fixed": False}
        return "connected"

    def evict_to_capacity(self):
        """Deterministic eviction: oldest public peer first, fixed exempt."""
        evicted = []
        while self._public_count() > self.max_peers:
            candidates = [
                (p["seq"], k) for k, p in self.peers.items() if not p["fixed"]
            ]
            if not candidates:
                break
            _, victim = min(candidates)
            del self.peers[victim]
            evicted.append(victim)
        return evicted

    def ban(self, key, until):
        self.banned_until[key] = until
        self.peers.pop(key, None)

    def unban(self, key):
        self.banned_until.pop(key, None)


def backoff_minutes(failures):
    """Fixed::failure(): index = min(failures, len(table)-1)."""
    return BACKOFF_MINUTES[min(failures, len(BACKOFF_MINUTES) - 1)]


class ReconnectQueue:
    """Bounded queue mirroring Tuning::maxConnectAttempts as the bound."""

    def __init__(self, bound=MAX_CONNECT_ATTEMPTS):
        self.bound = bound
        self.items = []

    def enqueue(self, key):
        if len(self.items) >= self.bound:
            return "queue-full-abort"
        self.items.append(key)
        return "queued"


def run_cases():
    cases = []

    def record(name, expected, actual):
        cases.append(
            {
                "case": name,
                "expected": expected,
                "actual": actual,
                "pass": expected == actual,
            }
        )

    # 1. Peer-table capacity cap (public slots).
    t = PeerTable(max_peers=3, out_slots=3)
    results = [t.connect(f"p{i}", "out") for i in range(5)]
    record(
        "peer_table_capacity_cap",
        ["connected"] * 3 + ["slot-full"] * 2,
        results,
    )

    # 2. Deterministic eviction ordering (oldest public first).
    t = PeerTable(max_peers=2, out_slots=2)
    for k in ["a", "b"]:
        t.connect(k, "out")
    t.max_peers = 2
    t.peers["c"] = {"direction": "out", "seq": 3, "fixed": False}
    t.peers["d"] = {"direction": "out", "seq": 4, "fixed": False}
    record("deterministic_eviction_ordering", ["a", "b"], t.evict_to_capacity())

    # 3. Inbound/outbound slot separation.
    t = PeerTable(max_peers=4, out_slots=1)
    record(
        "inbound_outbound_slot_separation",
        ["connected", "slot-full", "connected", "connected", "connected", "slot-full"],
        [
            t.connect("o1", "out"),
            t.connect("o2", "out"),
            t.connect("i1", "in"),
            t.connect("i2", "in"),
            t.connect("i3", "in"),
            t.connect("i4", "in"),
        ],
    )

    # 4. Duplicate-connection rejection (either direction).
    t = PeerTable(max_peers=4, out_slots=2)
    t.connect("dup", "out")
    record(
        "duplicate_connection_rejection",
        ["duplicate-rejected", "duplicate-rejected"],
        [t.connect("dup", "out"), t.connect("dup", "in")],
    )

    # 5. Reserved/preferred peer slot outside the public cap.
    t = PeerTable(max_peers=1, out_slots=1, reserved_keys={"vip"})
    record(
        "reserved_peer_slot",
        ["connected", "slot-full", "connected-reserved"],
        [t.connect("pub", "out"), t.connect("pub2", "out"), t.connect("vip", "out")],
    )

    # 6. Banned-peer reconnect block (model policy; see report label).
    t = PeerTable(max_peers=4, out_slots=2)
    t.connect("bad", "out")
    t.ban("bad", until=100)
    record(
        "banned_peer_reconnect_block",
        "banned-rejected",
        t.connect("bad", "out", now=50),
    )

    # 7. Ban expiry and manual unban.
    record(
        "ban_expiry_reconnect",
        "connected",
        t.connect("bad", "out", now=100),
    )
    t.ban("bad2", until=1000)
    t.unban("bad2")
    record(
        "manual_unban_reconnect",
        "connected",
        t.connect("bad2", "out", now=50),
    )

    # 8. Backoff delay growth with cap (source table, minutes).
    record(
        "backoff_growth_with_cap",
        [1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 55, 55],
        [backoff_minutes(n) for n in range(12)],
    )

    # 9. Bounded reconnect queue with full-queue abort.
    q = ReconnectQueue(bound=3)
    record(
        "bounded_reconnect_queue_full_abort",
        ["queued", "queued", "queued", "queue-full-abort"],
        [q.enqueue(f"r{i}") for i in range(4)],
    )

    # 10. Default tuning arithmetic: outbound target for defaultMaxPeers.
    # Tuning.h: larger of minOutCount and outPercent * maxPeers.
    record(
        "default_outbound_target",
        MIN_OUT_COUNT,
        max(MIN_OUT_COUNT, round(OUT_PERCENT * DEFAULT_MAX_PEERS / 100)),
    )

    # 11. Recent-attempt squelch window constant.
    record("recent_attempt_window_seconds", 60, RECENT_ATTEMPT_SECONDS)

    # 12. Handshake/connect timeout: ConnectAttempt::setTimer arms 15s;
    # onTimer fails with "Timeout" if the socket is still open and the
    # timer was not aborted (detail/ConnectAttempt.cpp:124,155).
    def connect_attempt(elapsed_s, completed):
        if completed:
            return "connected"
        return "timeout-fail" if elapsed_s >= 15 else "pending"

    record(
        "handshake_timeout",
        ["pending", "timeout-fail", "connected"],
        [connect_attempt(14, False), connect_attempt(15, False),
         connect_attempt(20, True)],
    )

    # 13. Oversized message admission: maximiumMessageSize = 64 MiB
    # (overlay/Message.h:34); Message constructor drops >= limit, leaving
    # an empty unsendable buffer (detail/Message.cpp:45).
    max_msg = 64 * 1024 * 1024

    def admit(size):
        return "dropped-oversized" if size >= max_msg else "admitted"

    record(
        "oversized_message_rejection",
        ["admitted", "dropped-oversized", "dropped-oversized"],
        [admit(max_msg - 1), admit(max_msg), admit(max_msg + 1)],
    )

    # 14. Unknown message type: dispatch falls to onMessageUnknown
    # (detail/ProtocolMessage.h:492), whose handler is a no-op TODO
    # (detail/PeerImp.cpp:1070) — message ignored, connection kept.
    known_types = {"mtPING", "mtTRANSACTION", "mtVALIDATION", "mtPROPOSAL"}

    def dispatch(msg_type):
        return "handled" if msg_type in known_types else "ignored-unknown"

    record(
        "unknown_message_type_ignored",
        ["handled", "ignored-unknown"],
        [dispatch("mtPING"), dispatch("mtUNKNOWN_9999")],
    )

    # 15. Connection-state transitions: Slot::State
    # {accept, connect, connected, active, closing}
    # (peerfinder/Slot.h:37). Legal forward path only; closing is terminal.
    legal = {
        "accept": {"connected", "closing"},
        "connect": {"connected", "closing"},
        "connected": {"active", "closing"},
        "active": {"closing"},
        "closing": set(),
    }

    def transition(src, dst):
        return "ok" if dst in legal[src] else "illegal-transition"

    record(
        "connection_state_transitions",
        ["ok", "ok", "ok", "illegal-transition", "illegal-transition"],
        [
            transition("connect", "connected"),
            transition("connected", "active"),
            transition("active", "closing"),
            transition("closing", "active"),
            transition("accept", "active"),
        ],
    )

    overall = all(c["pass"] for c in cases)
    return {"cases": cases, "overall_pass": overall}


def main():
    summary = run_cases()
    print(json.dumps(summary, indent=2, sort_keys=True))
    if not summary["overall_pass"]:
        print("HARNESS ABORT: one or more cases failed", file=sys.stderr)
        return 1
    print("HARNESS PASS: all cases passed", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
