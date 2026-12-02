#!/usr/bin/env python3
"""Generate the connection matrices for the PCM evaluation (docs/pcm-eval.md).

All scenarios use 128 hosts: the default 3-tier fat tree of htsim_uec at
100 Gbit/s, with 4 hosts per ToR switch. Each scenario has its own fixed random
seed, so this script always writes the same files.

Usage: ./gen_eval_scenarios.py [OUTPUT_DIR]   (default: eval/ next to this script)
"""

import os
import random
import sys

NODES = 128
KB = 1024
MB = 1024 * 1024


def incast(rng, senders, size):
    """`senders` hosts send `size` bytes each to one host, all at time 0."""
    hosts = rng.sample(range(NODES), senders + 1)
    dst = hosts[0]
    return [(src, dst, 0, size, None) for src in hosts[1:]]


def permutation(rng, size):
    """Each host sends `size` bytes to one other host, and receives one flow."""
    dsts = list(range(NODES))
    while True:
        rng.shuffle(dsts)
        if all(src != dst for src, dst in enumerate(dsts)):
            break
    return [(src, dst, 0, size, None) for src, dst in enumerate(dsts)]


class Chain:
    """Hands out trigger ids for flows that start when another one is done."""

    def __init__(self):
        self.count = 0

    def new(self):
        self.count += 1
        return self.count


def flow(src, dst, size, job=None, start=0, trigger=None, send_done=None, recv_done=None):
    """A flow; it starts at `start`, or when trigger `trigger` fires. It fires
    `send_done` when all its data is sent, `recv_done` when all of it arrived."""
    return dict(src=src, dst=dst, size=size, job=job, start=start, trigger=trigger,
                send_done=send_done, recv_done=recv_done)


def alltoall_chained(rng, group_size, size, parallel):
    """Groups of `group_size` hosts, placed at random. In each group, every host
    sends `size` bytes to every other host, `parallel` flows at a time: when
    one is sent, the next starts. Host i takes its peers in the order i+1, i+2,
    ..., as in a pairwise exchange."""
    chain = Chain()
    flows = chained_groups(rng.sample(range(NODES), NODES), group_size, size, parallel, chain)
    return flows, chain.count


def chained_groups(hosts, group_size, size, parallel, chain, job=None):
    """The flows of alltoall_chained for `hosts`, with trigger ids from `chain`."""
    flows = []
    for g in range(0, len(hosts), group_size):
        group = hosts[g:g + group_size]
        for i, src in enumerate(group):
            peers = [group[(i + k) % group_size] for k in range(1, group_size)]
            for c in range(parallel):
                prev = None
                for dst in peers[c::parallel]:
                    if prev is not None:
                        prev["send_done"] = chain.new()
                    f = flow(src, dst, size, job, start=None if prev else 0,
                             trigger=prev["send_done"] if prev else None)
                    flows.append(f)
                    prev = f
    return flows


# The allreduces chain steps on send_done_trigger (all of a flow's data is
# ACKed), not recv_done_trigger: htsim_uec's sink never fires its trigger. The
# next step starts half an RTT after the data arrived.


def allreduce_ring(rng, group_size, buffer, channels=1):
    """Rings of `group_size` hosts, placed at random. Each ring reduces a
    `buffer`-byte buffer: 2 * (n - 1) steps, in each of which every host sends
    buffer / n bytes to the next host, once it has received the previous
    step's chunk from the host before it (see the note above). With
    `channels` > 1, the buffer is split over that many rings with different
    host orders, running at the same time, as collective libraries do."""
    groups = rng.sample(range(NODES), NODES)
    chain = Chain()
    flows = []
    chunk = buffer // group_size // channels
    steps = 2 * (group_size - 1)
    rings = []
    for g in range(0, NODES, group_size):
        members = groups[g:g + group_size]
        for c in range(channels):
            rings.append(members if c == 0 else rng.sample(members, len(members)))
    for ring in rings:
        n = len(ring)
        # done[s][i]: trigger fired when host i's step-s chunk to i + 1 is ACKed.
        done = [[chain.new() for _ in range(n)] for _ in range(steps - 1)]
        for s in range(steps):
            for i in range(n):
                f = flow(ring[i], ring[(i + 1) % n], chunk,
                         start=0 if s == 0 else None,
                         trigger=done[s - 1][(i - 1) % n] if s > 0 else None,
                         send_done=done[s][i] if s < steps - 1 else None)
                flows.append(f)
    return flows, chain.count


def allreduce_butterfly(rng, group_size, buffer):
    """Groups of `group_size` (a power of 2) hosts, placed at random. Recursive
    halving then doubling: at step k host i exchanges with i XOR 2^k, first
    buffer/2, buffer/4, ... (reduce-scatter), then the same sizes in reverse
    (all-gather). A host starts a step once its partner's data for the
    previous step has arrived (see the note above)."""
    hosts = rng.sample(range(NODES), NODES)
    chain = Chain()
    flows = []
    rounds = group_size.bit_length() - 1
    plan = [(k, buffer >> (k + 1)) for k in range(rounds)]
    plan += [(k, buffer >> (k + 1)) for k in reversed(range(rounds))]
    for g in range(0, NODES, group_size):
        group = hosts[g:g + group_size]
        # arrived[s][i]: trigger fired when host i's step-s data to its partner
        # is ACKed; the partner may then start step s + 1.
        arrived = [[chain.new() for _ in group] for _ in range(len(plan) - 1)]
        for s, (k, size) in enumerate(plan):
            for i in range(group_size):
                partner = i ^ (1 << k)
                prev_partner = i ^ (1 << plan[s - 1][0]) if s > 0 else None
                f = flow(group[i], group[partner], size,
                         start=0 if s == 0 else None,
                         trigger=arrived[s - 1][prev_partner] if s > 0 else None,
                         send_done=arrived[s][i] if s < len(plan) - 1 else None)
                flows.append(f)
    return flows, chain.count


def mixed(rng):
    """Three jobs, each its own PCM flow group (`ccc`), on shared links:
    - ai:      64 hosts, all-to-all in 4 groups of 16, 512 KB per pair, 2 flows
               at a time per host (as alltoall_p2);
    - storage: 16 of the other hosts send 1 MB each to one ai host;
    - bg:      each of the last 48 hosts sends one 4 MB flow to a different
               ai host (not the storage receiver).
    """
    hosts = list(range(NODES))
    rng.shuffle(hosts)
    ai, storage, bg = hosts[:64], hosts[64:80], hosts[80:]
    receiver = ai[0]
    chain = Chain()
    flows = chained_groups(ai, 16, 512 * KB, 2, chain, "ai")
    flows += [(src, receiver, 0, 1 * MB, "storage") for src in storage]
    flows += [(src, dst, 0, 4 * MB, "bg")
              for src, dst in zip(bg, rng.sample(ai[1:], len(bg)))]
    return flows, chain.count


# name: (seed, description, flow generator)
SCENARIOS = {
    "incast_8": (1, "8-to-1 incast, 1 MB per sender",
                 lambda rng: incast(rng, 8, 1 * MB)),
    "incast_32": (2, "32-to-1 incast, 1 MB per sender",
                  lambda rng: incast(rng, 32, 1 * MB)),
    "incast_127": (3, "127-to-1 incast, 1 MB per sender",
                   lambda rng: incast(rng, 127, 1 * MB)),
    "permutation": (4, "permutation of all 128 hosts, 2 MB per flow",
                    lambda rng: permutation(rng, 2 * MB)),
    "mixed": (6, "jobs ai (all-to-all, 2 flows at a time), storage (16-to-1 incast) and bg (4 MB flows)",
              mixed),
    "alltoall_p1": (7, "all-to-all in 8 groups of 16 hosts, 512 KB per pair, 1 flow at a time",
                    lambda rng: alltoall_chained(rng, 16, 512 * KB, 1)),
    "alltoall_p2": (8, "all-to-all in 8 groups of 16 hosts, 512 KB per pair, 2 flows at a time",
                    lambda rng: alltoall_chained(rng, 16, 512 * KB, 2)),
    "allreduce_ring": (10, "ring allreduce in 8 rings of 16 hosts, 16 MB buffer (30 steps of 1 MB)",
                       lambda rng: allreduce_ring(rng, 16, 16 * MB)),
    "allreduce_ring_c4": (12, "ring allreduce in 8 groups of 16 hosts, 16 MB buffer over 4 rings at once",
                          lambda rng: allreduce_ring(rng, 16, 16 * MB, 4)),
    "allreduce_butterfly": (11, "halving-doubling allreduce in 8 groups of 16 hosts, 16 MB buffer",
                            lambda rng: allreduce_butterfly(rng, 16, 16 * MB)),
}


def write(path, name, seed, description, generated):
    # A generator returns flows, or (flows, number of triggers) for chained ones.
    flows, triggers = generated if isinstance(generated, tuple) else (generated, 0)
    with open(path, "w") as f:
        f.write(f"# PCM evaluation scenario {name}: {description}.\n")
        f.write(f"# Written by gen_eval_scenarios.py (seed {seed}). Do not edit.\n")
        f.write(f"Nodes {NODES}\n")
        f.write(f"Connections {len(flows)}\n")
        if triggers:
            f.write(f"Triggers {triggers}\n")
        for i, fl in enumerate(flows, 1):
            if isinstance(fl, tuple):
                src, dst, start, size, job = fl
                fl = flow(src, dst, size, job, start)
            assert fl["src"] != fl["dst"]
            line = f"{fl['src']}->{fl['dst']} id {i}"
            line += f" trigger {fl['trigger']}" if fl["trigger"] else f" start {fl['start']}"
            line += f" size {fl['size']}"
            if fl["send_done"]:
                line += f" send_done_trigger {fl['send_done']}"
            if fl["recv_done"]:
                line += f" recv_done_trigger {fl['recv_done']}"
            if fl["job"]:
                line += f" ccc {fl['job']}"
            f.write(line + "\n")
        for t in range(1, triggers + 1):
            f.write(f"trigger id {t} oneshot\n")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "eval")
    os.makedirs(out, exist_ok=True)
    for name, (seed, description, gen) in SCENARIOS.items():
        write(os.path.join(out, name + ".cm"), name, seed, description,
              gen(random.Random(seed)))


if __name__ == "__main__":
    main()
