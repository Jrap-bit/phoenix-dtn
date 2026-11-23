"""Reproducible contact experiments, rather than random traffic on three fixed nodes.

These are synthetic contact models, not measurements of physical movement or radio quality.
Contact windows are fixed by the scenario; the seed controls only its message workload.
"""

import random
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


def build_scenario(name: str, *, seed: int = 42, count: int | None = None) -> PreparedScenario:
    """Generate fixed contact windows and a seeded, mixed-class workload."""
    if name not in SCENARIOS:
        raise ValueError(f"Unknown scenario {name!r}. Choose from: {', '.join(SCENARIOS)}")
    info = SCENARIOS[name]
    message_count = info.default_count if count is None else count
    if message_count <= 0:
        raise ValueError("Message count must be positive.")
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
    else:
        leaf_count = 15 if name == "hub_bottleneck" else 10
        leaves = [f"leaf-{i + 1:02d}" for i in range(leaf_count)]
        groups = [leaves]
        for cycle in range(20):
            base = cycle * 45.0
            for i, leaf in enumerate(leaves):
                hub = (
                    "new-relay" if name == "changing_contacts" and cycle >= 10 and i >= 5 else "hub"
                )
                contact(
                    base + i * 2,
                    1.5 if name == "hub_bottleneck" else 5,
                    leaf,
                    hub,
                    8_000 if name == "hub_bottleneck" else 64_000,
                )
            if name == "changing_contacts" and cycle >= 10:
                contact(base + 30, 5, "hub", "new-relay", 32_000)

    events = []
    for i, (start, end, a, b, bps) in enumerate(sorted(windows), start=1):
        events += [
            ContactEvent(f"contact-{i:05d}-up", ContactEventType.CONTACT_UP, start, a, b, bps),
            ContactEvent(f"contact-{i:05d}-down", ContactEventType.CONTACT_DOWN, end, a, b, bps),
        ]
    events.sort(key=lambda event: (event.time, event.event_id))
    rng = random.Random(seed)
    workload = []
    for i in range(message_count):
        if name == "partitioned":
            group = i % 2
            src = rng.choice(groups[group])
            dst = rng.choice(
                groups[1 - group] if i % 4 < 2 else [n for n in groups[group] if n != src]
            )
        else:
            # Endpoints are application nodes; ferries/gateways may carry other nodes' traffic.
            endpoints = [node for group in groups for node in group]
            src, dst = rng.sample(endpoints, 2)
        priority = rng.choices((0, 1, 2), weights=(2, 5, 3))[0]
        # A warm-up precedes offered traffic; a drain period follows the generation window.
        creation = round(rng.uniform(120, 650), 2)
        # A hub contact carries 1,500 bytes, so 4,096-byte payloads could never cross it.
        sizes = (256, 512, 1024) if name == "hub_bottleneck" else (256, 512, 1024, 4096)
        size = rng.choice(sizes)
        workload.append(
            WorkloadItem(
                workload_id=f"msg-{i + 1:05d}",
                source_id=src,
                destination_id=dst,
                creation_time=creation,
                ttl_seconds={0: 600.0, 1: 360.0, 2: 180.0}[priority],
                payload_size=size,
                priority=priority,
                seed=seed,
            )
        )
    workload.sort(key=lambda item: (item.creation_time, item.workload_id))
    return PreparedScenario(
        name, info.title, info.description, tuple(events), tuple(workload), info.duration, seed
    )
