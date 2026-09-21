"""Automated checks for the scripted TCP demo."""

from pathlib import Path

import pytest

from phoenix.simulator.tcp_demo import run_demo


@pytest.mark.asyncio
async def test_tcp_demo_delivers_through_relay(tmp_path: Path, capsys) -> None:
    trace = tmp_path / "chain.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "evt-001,CONTACT_UP,0,node-A,node-B,1000000\n"
        "evt-002,CONTACT_DOWN,1,node-A,node-B,1000000\n"
        "evt-003,CONTACT_UP,2,node-B,node-C,1000000\n"
        "evt-004,CONTACT_DOWN,3,node-B,node-C,1000000\n",
        encoding="utf-8",
    )

    await run_demo(trace)

    output = capsys.readouterr().out
    assert "B stored the message for later forwarding." in output
    assert "C recorded delivery; B received C's receipt." in output
    assert "PASS: A -> B -> C delivery completed" in output


@pytest.mark.asyncio
async def test_tcp_demo_rejects_incomplete_trace(tmp_path: Path) -> None:
    trace = tmp_path / "incomplete.csv"
    trace.write_text(
        "event_id,event_type,time,node_a,node_b,bandwidth_bps\n"
        "evt-001,CONTACT_UP,0,node-A,node-B,1000000\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="exactly four"):
        await run_demo(trace)
