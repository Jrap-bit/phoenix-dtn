"""Replay the three-node contact trace using TCP and explicit forwarding.

Contact times are offsets in seconds from the start of the demo.
Message and receipt timestamps retain the core's UTC Unix time.
This demo does not enforce bandwidth or choose routes automatically.
"""

import asyncio
import math
from collections.abc import Callable
from contextlib import AsyncExitStack
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

from phoenix.core.node import Node
from phoenix.core.storage import MessageStore
from phoenix.core.transport import TCPTransport
from phoenix.simulator.contacts import ContactEventType, load_contact_trace


async def wait_until(
    condition: Callable[[], bool],
    timeout: float,
) -> None:
    """Wait for receiver processing without exceeding the contact window."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


async def run_demo(
    trace_path: str | Path = "scenarios/three_node_chain.csv",
) -> None:
    events = load_contact_trace(trace_path)

    # This demo deliberately supports only the scripted A-B, then B-C chain.
    expected = [
        (ContactEventType.CONTACT_UP, {"node-A", "node-B"}),
        (ContactEventType.CONTACT_DOWN, {"node-A", "node-B"}),
        (ContactEventType.CONTACT_UP, {"node-B", "node-C"}),
        (ContactEventType.CONTACT_DOWN, {"node-B", "node-C"}),
    ]

    if len(events) != len(expected):
        raise ValueError("The demo requires exactly four chain contact events.")

    for event, (event_type, pair) in zip(events, expected, strict=True):
        if event.event_type != event_type or {event.node_a, event.node_b} != pair:
            raise ValueError("Expected A-B up/down, followed by B-C up/down.")
        if not math.isfinite(event.time) or event.time < 0:
            raise ValueError("Contact offsets must be finite and non-negative.")

    if any(left.time >= right.time for left, right in pairwise(events)):
        raise ValueError("Demo event times must be strictly increasing.")

    # All SQLite databases are temporary and removed after the demo.
    with TemporaryDirectory(prefix="phoenix-demo-") as directory:
        async with AsyncExitStack() as stack:
            nodes: dict[str, Node] = {}
            transports: dict[str, TCPTransport] = {}

            for node_id in ("node-A", "node-B", "node-C"):
                transport = TCPTransport(node_id)
                node = Node(
                    node_id,
                    store=MessageStore(Path(directory) / f"{node_id}.db"),
                    transport=transport,
                )
                stack.push_async_callback(node.stop)
                await node.start()
                nodes[node_id] = node
                transports[node_id] = transport

            message = nodes["node-A"].create_message(
                destination_id="node-C",
                payload="Hello C: carried through B.",
                ttl_seconds=events[-1].time + 60,
            )
            print(f"Created message {message.message_id}: node-A -> node-C")

            loop = asyncio.get_running_loop()
            started_at = loop.time()

            for index, event in enumerate(events):
                target = started_at + event.time
                await asyncio.sleep(max(0.0, target - loop.time()))

                print(
                    f"[{event.time:.1f}s] {event.event_type.value}: "
                    f"{event.node_a} <-> {event.node_b}"
                )

                if event.event_type == ContactEventType.CONTACT_DOWN:
                    await transports[event.node_a].close_peer(event.node_b)
                    await transports[event.node_b].close_peer(event.node_a)
                    continue

                # Forwarding choices are explicitly scripted, not a policy.
                source, destination = ("node-A", "node-B") if index == 0 else ("node-B", "node-C")
                contact_end = started_at + events[index + 1].time
                remaining = contact_end - loop.time()

                if remaining <= 0:
                    raise TimeoutError("The contact window has already ended.")

                # Connecting, sending, and acknowledging must finish in time.
                async with asyncio.timeout(remaining):
                    await transports[source].connect(
                        destination,
                        "127.0.0.1",
                        transports[destination].port,
                    )
                    await nodes[source].send_stored_message(
                        destination,
                        message.message_id,
                    )

                    if destination == "node-B":
                        await wait_until(
                            lambda: nodes["node-B"].store.contains(message.message_id),
                            timeout=5.0,
                        )
                        stored = nodes["node-B"].store.get_message(message.message_id)
                        if stored is None or stored.payload != message.payload:
                            raise RuntimeError("B did not preserve the message payload.")
                        print("  B stored the message for later forwarding.")
                    else:
                        await wait_until(
                            lambda: (
                                nodes["node-C"].store.has_receipt(message.message_id)
                                and nodes["node-B"].store.has_receipt(message.message_id)
                            ),
                            timeout=5.0,
                        )
                        print("  C recorded delivery; B received C's receipt.")

            print("PASS: A -> B -> C delivery completed without an A-C connection.")


if __name__ == "__main__":
    asyncio.run(run_demo())
