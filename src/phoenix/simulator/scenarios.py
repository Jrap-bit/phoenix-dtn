"""Reproducible contact experiments, rather than random traffic on three fixed nodes.

These are synthetic contact models, not measurements of physical movement or radio quality.
Contact windows are fixed by the scenario; the seed controls only its message workload.
"""

import math
import random
from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations

from phoenix.simulator.contacts import ContactEvent, ContactEventType
from phoenix.simulator.workload import WorkloadItem


@dataclass(frozen=True)
class ScenarioInfo:
    title: str
    description: str
    default_count: int = 120
    duration: float = 900.0


SCENARIOS = {
    "community_ferry": ScenarioInfo(
        "Communities and message ferries",
        "12 nodes: two groups of five and two travelling relays. Frequent local meetings, "
        "repeated bridge contacts, and traffic between communities test multi-hop carrying.",
    ),
    "hub_bottleneck": ScenarioInfo(
        "A busy hub with short contacts",
        "16 nodes: fifteen leaves repeatedly visit one hub. Short 1.5 s, 8 kbit/s contacts "
        "(1,500 bytes each) make messages compete for contact time; add --buffer-bytes to "
        "also test buffer pressure. Payloads are at most 1,024 bytes so every size can fit "
        "one contact.",
        default_count=180,
    ),
    "relay_corridor": ScenarioInfo(
        "Four communities along a relay corridor",
        "20 nodes: four groups of five with recurring, staggered gateway links. "
        "Cross-community traffic needs several contacts in the correct time order.",
        default_count=160,
    ),
    "changing_contacts": ScenarioInfo(
        "A relay whose contact pattern changes",
        "12 nodes: a hub, ten leaves and a replacement relay. After 450 s, five leaves "
        "move their meetings to the new relay. Tests adaptation to old encounter estimates.",
    ),
    "random_communities": ScenarioInfo(
        "Random meetings in four communities",
        "20 nodes in four communities of five. Every pair meets at random (exponential gaps, "
        "mean 120 s inside a community and 900 s across; exponential contacts, mean 8 s). "
        "Unlike the other scenarios, contacts change with the seed (own random stream).",
        default_count=140,
    ),
    "partitioned": ScenarioInfo(
        "Two permanently separated communities",
        "10 nodes: two groups of five with no bridge. Half the messages stay within a "
        "community and half cross the partition. A deliberate negative control.",
        default_count=80,
    ),
}


@dataclass(frozen=True)
class PreparedScenario:
    name: str
    title: str
    description: str
    contacts: tuple[ContactEvent, ...]
    workload: tuple[WorkloadItem, ...]
    end_time: float
    seed: int | None
    # Time at which the contact pattern deliberately changes (changing_contacts), else None.
    phase_change_time: float | None = None


# Default low:normal:urgent class mix of generated traffic.
DEFAULT_CLASS_WEIGHTS = (2.0, 5.0, 3.0)
DEFAULT_TTLS = {0: 600.0, 1: 360.0, 2: 180.0}
DEFAULT_CHANGE_TIME = 450.0


@dataclass(frozen=True)
class WorkloadOptions:
    """Experiment knobs for generated traffic. Defaults reproduce the original workloads exactly.

    ``urgent_share`` replaces the default 2:5:3 mix with the given urgent fraction; the remainder
    keeps the 2:5 low:normal ratio. A burst adds ``burst_count`` extra urgent messages created
    uniformly within ``[burst_start, burst_start + burst_duration]``, drawn from an independent
    random stream so the steady background traffic is identical with and without the burst.
    """

    urgent_share: float | None = None
    burst_count: int = 0
    burst_start: float = 300.0
    burst_duration: float = 30.0

    def __post_init__(self) -> None:
        if self.urgent_share is not None and not 0.0 <= self.urgent_share <= 1.0:
            raise ValueError("Urgent share must be within [0, 1].")
        if self.burst_count < 0:
            raise ValueError("Burst count must not be negative.")
        if not math.isfinite(self.burst_start) or self.burst_start < 0:
            raise ValueError("Burst start must be a non-negative finite time.")
        if not math.isfinite(self.burst_duration) or self.burst_duration <= 0:
            raise ValueError("Burst duration must be positive.")

    def class_weights(self) -> tuple[float, float, float]:
        if self.urgent_share is None:
            return DEFAULT_CLASS_WEIGHTS
        rest = 1.0 - self.urgent_share
        low, normal, _ = DEFAULT_CLASS_WEIGHTS
        return (rest * low / (low + normal), rest * normal / (low + normal), self.urgent_share)


def _generate_messages(
    rng: random.Random,
    count: int,
    pick_endpoints: Callable[[random.Random, int], tuple[str, str]],
    sizes: tuple[int, ...],
    seed: int,
    *,
    window: tuple[float, float],
    weights: tuple[float, float, float],
    ttls: dict[int, float],
    id_prefix: str = "msg",
    fixed_priority: int | None = None,
) -> list[WorkloadItem]:
    """Draw messages in a fixed order of random calls, so defaults stay reproducible."""
    items = []
    for i in range(count):
        src, dst = pick_endpoints(rng, i)
        priority = (
            rng.choices((0, 1, 2), weights=weights)[0] if fixed_priority is None else fixed_priority
        )
        creation = round(rng.uniform(*window), 2)
        size = rng.choice(sizes)
        items.append(
            WorkloadItem(
                workload_id=f"{id_prefix}-{i + 1:05d}",
                source_id=src,
                destination_id=dst,
                creation_time=creation,
                ttl_seconds=ttls[priority],
                payload_size=size,
                priority=priority,
                seed=seed,
            )
        )
    return items


def _with_burst(
    items: list[WorkloadItem],
    options: WorkloadOptions,
    pick_endpoints: Callable[[random.Random, int], tuple[str, str]],
    sizes: tuple[int, ...],
    seed: int,
    ttls: dict[int, float],
) -> list[WorkloadItem]:
    if options.burst_count:
        burst_rng = random.Random(f"phoenix-urgent-burst:{seed}")
        items = items + _generate_messages(
            burst_rng,
            options.burst_count,
            pick_endpoints,
            sizes,
            seed,
            window=(options.burst_start, options.burst_start + options.burst_duration),
            weights=DEFAULT_CLASS_WEIGHTS,
            ttls=ttls,
            id_prefix="burst",
            fixed_priority=2,
        )
    return sorted(items, key=lambda item: (item.creation_time, item.workload_id))


def build_scenario(
    name: str,
    *,
    seed: int = 42,
    count: int | None = None,
    options: WorkloadOptions | None = None,
    change_time: float | None = None,
) -> PreparedScenario:
    """Generate fixed contact windows and a seeded, mixed-class workload."""
    if name not in SCENARIOS:
        raise ValueError(f"Unknown scenario {name!r}. Choose from: {', '.join(SCENARIOS)}")
    info = SCENARIOS[name]
    options = options or WorkloadOptions()
    message_count = info.default_count if count is None else count
    if message_count <= 0:
        raise ValueError("Message count must be positive.")
    if change_time is not None and name != "changing_contacts":
        raise ValueError("A contact change time applies only to changing_contacts.")
    switch_at = DEFAULT_CHANGE_TIME if change_time is None else change_time
    if name == "changing_contacts" and not 0 < switch_at < info.duration:
        raise ValueError(f"Contact change time must be within (0, {info.duration}).")
    if options.burst_count and options.burst_start + options.burst_duration > info.duration:
        raise ValueError("The urgent burst must end before the scenario horizon.")
    windows: list[tuple[float, float, str, str, int]] = []

    def contact(start: float, length: float, a: str, b: str, bps: int = 128_000) -> None:
        windows.append((start, start + length, a, b, bps))

    if name in {"community_ferry", "partitioned", "relay_corridor"}:
        group_count = 4 if name == "relay_corridor" else 2
        groups = [[f"g{g + 1}-n{i + 1}" for i in range(5)] for g in range(group_count)]
        for cycle in range(14):
            base = cycle * 60.0
            for group in groups:
                for index, (a, b) in enumerate(combinations(group, 2)):
                    contact(base + index * 2, 6, a, b)
            if name == "community_ferry":
                for i in range(5):
                    contact(base + 22 + i * 2, 6, groups[0][i], "ferry-1")
                    contact(base + 22 + i * 2, 6, groups[1][i], "ferry-2")
                    contact(base + 44 + i * 2, 6, groups[1][i], "ferry-1")
                    contact(base + 44 + i * 2, 6, groups[0][i], "ferry-2")
            elif name == "relay_corridor":
                for i in range(3):
                    contact(base + 24 + i * 10, 8, groups[i][0], groups[i + 1][0], 32_000)
    elif name == "random_communities":
        groups = [[f"c{g + 1}-n{i + 1}" for i in range(5)] for g in range(4)]
        _random_community_contacts(groups, seed, info.duration, contact)
    else:
        leaf_count = 15 if name == "hub_bottleneck" else 10
        leaves = [f"leaf-{i + 1:02d}" for i in range(leaf_count)]
        groups = [leaves]
        for cycle in range(20):
            base = cycle * 45.0
            changed = name == "changing_contacts" and base >= switch_at
            for i, leaf in enumerate(leaves):
                hub = "new-relay" if changed and i >= 5 else "hub"
                contact(
                    base + i * 2,
                    1.5 if name == "hub_bottleneck" else 5,
                    leaf,
                    hub,
                    8_000 if name == "hub_bottleneck" else 64_000,
                )
            if changed:
                contact(base + 30, 5, "hub", "new-relay", 32_000)

    events = _contact_events(windows)

    def pick_endpoints(rng: random.Random, i: int) -> tuple[str, str]:
        if name == "partitioned":
            group = i % 2
            src = rng.choice(groups[group])
            dst = rng.choice(
                groups[1 - group] if i % 4 < 2 else [n for n in groups[group] if n != src]
            )
            return src, dst
        # Endpoints are application nodes; ferries/gateways may carry other nodes' traffic.
        endpoints = [node for group in groups for node in group]
        src, dst = rng.sample(endpoints, 2)
        return src, dst

    # A hub contact carries 1,500 bytes, so 4,096-byte payloads could never cross it.
    sizes = (256, 512, 1024) if name == "hub_bottleneck" else (256, 512, 1024, 4096)
    # A warm-up precedes offered traffic; a drain period follows the generation window.
    workload = _generate_messages(
        random.Random(seed),
        message_count,
        pick_endpoints,
        sizes,
        seed,
        window=(120, 650),
        weights=options.class_weights(),
        ttls=DEFAULT_TTLS,
    )
    workload = _with_burst(workload, options, pick_endpoints, sizes, seed, DEFAULT_TTLS)
    return PreparedScenario(
        name,
        info.title,
        info.description,
        tuple(events),
        tuple(workload),
        info.duration,
        seed,
        switch_at if name == "changing_contacts" else None,
    )


# random_communities: mean gap between meetings of one pair (s), mean contact length (s), rate.
RANDOM_INTRA_GAP = 120.0
RANDOM_INTER_GAP = 900.0
RANDOM_MEAN_DURATION = 8.0
RANDOM_MIN_DURATION = 1.0
RANDOM_BPS = 64_000


def _random_community_contacts(
    groups: list[list[str]],
    seed: int,
    horizon: float,
    contact: Callable[..., None],
) -> None:
    """Seeded stochastic contacts: every node pair meets as an independent renewal process.

    Gaps are exponential (mean 120 s inside a community, 900 s across), contact lengths are
    exponential with mean 8 s and a 1 s floor, and a pair's next meeting starts only after its
    previous one ends, so a pair never has overlapping contacts. Contacts use their own random
    stream, independent of the workload stream, and change with the seed.
    """
    rng = random.Random(f"phoenix-contacts:random_communities:{seed}")
    community = {node: index for index, group in enumerate(groups) for node in group}
    nodes = [node for group in groups for node in group]
    for a, b in combinations(nodes, 2):
        gap = RANDOM_INTRA_GAP if community[a] == community[b] else RANDOM_INTER_GAP
        time = rng.expovariate(1.0 / gap)
        while time < horizon:
            length = max(RANDOM_MIN_DURATION, rng.expovariate(1.0 / RANDOM_MEAN_DURATION))
            length = min(length, horizon - time)
            if length > 0:
                contact(round(time, 3), round(length, 3), a, b, RANDOM_BPS)
            # A small floor keeps millisecond rounding from making a pair's contacts touch.
            time += length + max(0.01, rng.expovariate(1.0 / gap))


def _contact_events(windows: list[tuple[float, float, str, str, int]]) -> list[ContactEvent]:
    events = []
    for i, (start, end, a, b, bps) in enumerate(sorted(windows), start=1):
        events += [
            ContactEvent(f"contact-{i:05d}-up", ContactEventType.CONTACT_UP, start, a, b, bps),
            ContactEvent(f"contact-{i:05d}-down", ContactEventType.CONTACT_DOWN, end, a, b, bps),
        ]
    events.sort(key=lambda event: (event.time, event.event_id))
    return events


def build_trace_scenario(
    name: str,
    contacts: list[ContactEvent] | tuple[ContactEvent, ...],
    *,
    seed: int = 42,
    count: int = 120,
    options: WorkloadOptions | None = None,
    ttls: dict[int, float] | None = None,
    sizes: tuple[int, ...] = (256, 512, 1024, 4096),
) -> PreparedScenario:
    """Mixed-class seeded workload over an imported (e.g. measured) contact trace.

    Messages are created during 20%–70% of the trace span: a warm-up lets encounter history form
    and a drain period follows. TTLs default to the built-in scenario TTLs; long measured traces
    usually need longer TTLs, which must then be stated with the results.
    """
    options = options or WorkloadOptions()
    if count <= 0:
        raise ValueError("Message count must be positive.")
    if not contacts:
        raise ValueError("A trace scenario needs at least one contact.")
    nodes = sorted({node for event in contacts for node in (event.node_a, event.node_b)})
    if len(nodes) < 2:
        raise ValueError("A trace scenario needs at least two nodes.")
    first = min(event.time for event in contacts)
    last = max(event.time for event in contacts)
    if last <= first:
        raise ValueError("The trace must span a positive duration.")
    span = last - first
    window = (first + 0.2 * span, first + 0.7 * span)
    ttl_map = ttls or DEFAULT_TTLS

    def pick_endpoints(rng: random.Random, _i: int) -> tuple[str, str]:
        src, dst = rng.sample(nodes, 2)
        return src, dst

    workload = _generate_messages(
        random.Random(seed),
        count,
        pick_endpoints,
        sizes,
        seed,
        window=window,
        weights=options.class_weights(),
        ttls=ttl_map,
    )
    if options.burst_count and options.burst_start + options.burst_duration > last:
        raise ValueError("The urgent burst must end before the trace ends.")
    workload = _with_burst(workload, options, pick_endpoints, sizes, seed, ttl_map)
    return PreparedScenario(
        name,
        f"Imported contact trace: {name}",
        f"{len(nodes)} nodes and {len(contacts) // 2} contacts from an imported trace, with a "
        "seeded synthetic mixed-class workload. Assigned link rates are assumptions.",
        tuple(sorted(contacts, key=lambda event: (event.time, event.event_id))),
        tuple(workload),
        last,
        seed,
    )
