"""Reconstruct a pcap from recorded Modbus TCP ADUs.

Only Modbus raw frames are complete wire payloads; S7 and OPC UA traces are
summaries, so they are not exported as captures.
"""

from __future__ import annotations

import struct
from datetime import UTC


def _checksum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for index in range(0, len(data), 2):
        total += (data[index] << 8) | data[index + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def _ip_bytes(address: str) -> bytes:
    parts = [int(part) for part in address.split(".")]
    if len(parts) != 4 or any(part < 0 or part > 255 for part in parts):
        raise ValueError(f"invalid IPv4 address: {address}")
    return bytes(parts)


def _ether(dst: bytes, src: bytes) -> bytes:
    return dst + src + b"\x08\x00"


def _ipv4(src: bytes, dst: bytes, payload_len: int, ident: int) -> bytes:
    total = 20 + payload_len
    header = struct.pack(
        ">BBHHHBBH4s4s",
        0x45,
        0,
        total,
        ident & 0xFFFF,
        0x4000,
        64,
        6,
        0,
        src,
        dst,
    )
    checksum = _checksum(header)
    return header[:10] + struct.pack(">H", checksum) + header[12:]


def _tcp(
    src_port: int,
    dst_port: int,
    seq: int,
    ack: int,
    payload: bytes,
    src_ip: bytes,
    dst_ip: bytes,
) -> bytes:
    offset = 5 << 4
    header = struct.pack(
        ">HHIIBBHHH",
        src_port,
        dst_port,
        seq & 0xFFFFFFFF,
        ack & 0xFFFFFFFF,
        offset,
        0x18,
        65535,
        0,
        0,
    )
    pseudo = src_ip + dst_ip + struct.pack(">BBH", 0, 6, len(header) + len(payload))
    checksum = _checksum(pseudo + header + payload)
    return header[:16] + struct.pack(">H", checksum) + header[18:] + payload


def _modbus_payload(event) -> bytes | None:
    payload = event.payload if isinstance(event.payload, dict) else {}
    if payload.get("protocol") not in {None, "modbus-tcp"}:
        return None
    raw = str(payload.get("hex") or "").replace(" ", "")
    if not raw:
        return None
    try:
        return bytes.fromhex(raw)
    except ValueError:
        return None


def build_pcap(
    events,
    *,
    local_ip: str,
    local_port: int,
    remote_ip: str,
    remote_port: int,
) -> bytes:
    local = _ip_bytes(local_ip)
    remote = _ip_bytes(remote_ip)
    local_mac = b"\x02\x00\x00\x00\x00\x01"
    remote_mac = b"\x02\x00\x00\x00\x00\x02"
    packets: list[bytes] = []
    local_seq = 1
    remote_seq = 1
    ident = 1

    for event in sorted(events, key=lambda item: item.created_at):
        payload = _modbus_payload(event)
        if payload is None:
            continue
        down = event.direction == "down"
        src_ip, dst_ip = (local, remote) if down else (remote, local)
        src_mac, dst_mac = (local_mac, remote_mac) if down else (remote_mac, local_mac)
        src_port, dst_port = (
            (local_port, remote_port) if down else (remote_port, local_port)
        )
        seq, ack = (local_seq, remote_seq) if down else (remote_seq, local_seq)
        tcp = _tcp(src_port, dst_port, seq, ack, payload, src_ip, dst_ip)
        ip = _ipv4(src_ip, dst_ip, len(tcp), ident)
        ident += 1
        frame = _ether(dst_mac, src_mac) + ip + tcp
        created = event.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        timestamp = created.timestamp()
        seconds = int(timestamp)
        micros = int((timestamp - seconds) * 1_000_000)
        packets.append(
            struct.pack("<IIII", seconds, micros, len(frame), len(frame)) + frame
        )
        if down:
            local_seq += len(payload)
        else:
            remote_seq += len(payload)

    header = struct.pack(
        "<IHHIIII",
        0xA1B2C3D4,
        2,
        4,
        0,
        0,
        65535,
        1,
    )
    return header + b"".join(packets)
