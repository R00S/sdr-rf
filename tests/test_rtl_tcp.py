"""Checks for the rtl_tcp client.

Run with::

    python tests/test_rtl_tcp.py

A fake server speaks just enough rtl_tcp (12-byte header, 5-byte commands,
raw IQ afterwards) to prove the client sets up the dongle correctly, keeps the
stream byte-aligned and rejects something that is not rtl_tcp at all.
"""
from __future__ import annotations

import asyncio
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "sdr_rf"))

from sources import (  # noqa: E402
    CMD_SET_FREQUENCY,
    CMD_SET_GAIN,
    CMD_SET_GAIN_MODE,
    CMD_SET_SAMPLE_RATE,
    SdrRfError,
    async_rtl_tcp_blocks,
)

FAILED: list[str] = []
FREQUENCY = 433_920_000
SAMPLE_RATE = 1_024_000


def check(name: str, condition: bool, detail: str = "") -> None:
    """Record one assertion."""
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILED.append(name)


def decode_commands(raw: bytes) -> list[tuple[int, int]]:
    """Split a command stream into (command, value) pairs."""
    return [
        (raw[index], struct.unpack(">i", raw[index + 1 : index + 5])[0])
        for index in range(0, len(raw) - 4, 5)
    ]


async def _fake_server(
    header: bytes,
    expect_bytes: int,
    payloads: list[bytes],
    seen: dict[str, bytes],
) -> None:
    """Serve one connection the way rtl_tcp does."""
    server = await asyncio.start_server(
        lambda reader, writer: _serve(reader, writer, header, expect_bytes, payloads, seen),
        "127.0.0.1",
        0,
    )
    seen["port"] = str(server.sockets[0].getsockname()[1]).encode()
    async with server:
        await server.serve_forever()


async def _serve(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    header: bytes,
    expect_bytes: int,
    payloads: list[bytes],
    seen: dict[str, bytes],
) -> None:
    """One fake rtl_tcp session."""
    seen["connection"] = b"1"
    writer.write(header)
    await writer.drain()
    received = b""
    while len(received) < expect_bytes:
        chunk = await reader.read(expect_bytes - len(received))
        if not chunk:
            break
        received += chunk
    seen["commands"] = received
    for payload in payloads:
        writer.write(payload)
        await writer.drain()
        await asyncio.sleep(0.01)
    writer.close()


async def collect(port: int, gain: float) -> list[bytes]:
    """Read two blocks from the client, tolerating the fake server closing."""
    blocks: list[bytes] = []
    stream = async_rtl_tcp_blocks("127.0.0.1", port, FREQUENCY, SAMPLE_RATE, gain)
    try:
        async for block in stream:
            blocks.append(block)
            if len(blocks) >= 2:
                break
    except SdrRfError:
        pass
    finally:
        await stream.aclose()
    return blocks


async def test_commands_and_stream() -> None:
    """Setup commands carry the settings and odd bytes never reach the slicer."""
    print("commands")
    header = b"RTL0" + struct.pack(">II", 5, 29)
    seen: dict[str, bytes] = {}
    server = asyncio.create_task(
        _fake_server(header, 20, [b"\x01\x02\x03", b"\x04\x05", b"\x06\x07\x08"], seen)
    )
    while "port" not in seen:
        await asyncio.sleep(0.01)
    port = int(seen["port"].decode())
    blocks = await collect(port, gain=20.0)
    server.cancel()

    commands = decode_commands(seen.get("commands", b""))
    check(
        "frequency command",
        (CMD_SET_FREQUENCY, FREQUENCY) in commands,
        str(commands),
    )
    check(
        "sample rate command",
        (CMD_SET_SAMPLE_RATE, SAMPLE_RATE) in commands,
        str(commands),
    )
    check(
        "manual gain mode",
        (CMD_SET_GAIN_MODE, 1) in commands,
        str(commands),
    )
    check("gain in tenths of a dB", (CMD_SET_GAIN, 200) in commands, str(commands))
    check("two blocks received", len(blocks) == 2, f"got {len(blocks)}")
    check("blocks stay byte aligned", all(len(b) % 2 == 0 for b in blocks), str([len(b) for b in blocks]))


async def test_auto_gain_sends_no_gain() -> None:
    """Gain 0 means automatic, so no manual gain commands are sent."""
    print("auto gain")
    header = b"RTL0" + struct.pack(">II", 5, 29)
    seen: dict[str, bytes] = {}
    server = asyncio.create_task(
        _fake_server(header, 10, [b"\x00" * 16], seen)
    )
    while "port" not in seen:
        await asyncio.sleep(0.01)
    port = int(seen["port"].decode())
    await collect(port, gain=0.0)
    server.cancel()
    commands = decode_commands(seen.get("commands", b""))
    check("no gain commands", all(cmd not in (CMD_SET_GAIN, CMD_SET_GAIN_MODE) for cmd, _ in commands), str(commands))


async def test_rejects_foreign_server() -> None:
    """A port that is not rtl_tcp fails instead of feeding noise."""
    print("foreign server")
    seen: dict[str, bytes] = {}
    server = asyncio.create_task(_fake_server(b"HTTP/1.1 200", 0, [], seen))
    while "port" not in seen:
        await asyncio.sleep(0.01)
    port = int(seen["port"].decode())
    error = ""
    try:
        async for _ in async_rtl_tcp_blocks("127.0.0.1", port, FREQUENCY, SAMPLE_RATE, 0.0):
            break
    except SdrRfError as err:
        error = str(err)
    server.cancel()
    check("rejected", "not an rtl_tcp server" in error, error)


async def test_connection_refused() -> None:
    """Nothing listening is an SdrRfError with the address in it."""
    error = ""
    try:
        async for _ in async_rtl_tcp_blocks("127.0.0.1", 1, FREQUENCY, SAMPLE_RATE, 0.0):
            break
    except SdrRfError as err:
        error = str(err)
    check("refused reported", "cannot reach rtl_tcp" in error, error)


async def main() -> int:
    """Run every case."""
    await test_commands_and_stream()
    await test_auto_gain_sends_no_gain()
    await test_rejects_foreign_server()
    await test_connection_refused()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED: {', '.join(FAILED)}")
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
