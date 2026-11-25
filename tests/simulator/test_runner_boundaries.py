"""Boundary and event-ordering tests for the simulator."""

from pathlib import Path

from phoenix.simulator.contacts import ContactEventType, load_contact_trace
from phoenix.simulator.runner import (
    SimulationEvent,
    SimulationRunner,
)


def test_disconnect_before_reconnect_at_same_time(tmp_path: Path) -> None:
    trace = tmp_path / "contacts.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "04,CONTACT_DOWN,10,node-A,node-B,800\n"
        "01,CONTACT_UP,5,node-A,node-B,1600\n"
        "03,CONTACT_DOWN,5,node-A,node-B,800\n"
        "02,CONTACT_UP,0,node-A,node-B,800\n",
        encoding="utf-8",
    )

    runner = SimulationRunner()
    observed: list[tuple[float, ContactEventType, int | None]] = []

    def observe(event: SimulationEvent) -> None:
        active = runner.active_contacts.get(("node-A", "node-B"))
        observed.append(
            (
                runner.current_time,
                event.data.event_type,
                active.bandwidth_bps if active is not None else None,
            )
        )

    runner.register_event_handler("CONTACT_EVENT", observe)
    runner.schedule_contacts(load_contact_trace(trace))
    runner.run()

    assert observed == [
        (0.0, ContactEventType.CONTACT_UP, 800),
        (5.0, ContactEventType.CONTACT_DOWN, None),
        (5.0, ContactEventType.CONTACT_UP, 1600),
        (10.0, ContactEventType.CONTACT_DOWN, None),
    ]
    assert runner.active_contacts == {}
