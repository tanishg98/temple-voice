"""Decode BLE notification payloads that carry raw accelerometer samples.

Nobody outside Temple has published its Bluetooth protocol, so the layout is a
config, not a constant. `temple-voice sniff` + `temple-voice guess` find it on
your own device; the result goes into config.toml as a [temple.decoder] block.

A layout is:
    header      bytes to skip at the start of every packet (sequence number, flags...)
    footer      bytes to skip at the end (checksum...)
    dtype       i16 / i24 / i32 / f32, little- or big-endian
    channels    values per frame (Temple has 2 sensors x 3 axes = 6)
    scale       multiply raw values by this (only matters for logging; DSP auto-gains)
    seq         optional (offset, size) of a rolling sequence counter, to count drops
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

DTYPES = {"i16": 2, "i24": 3, "i32": 4, "f32": 4, "u16": 2}


@dataclass
class Layout:
    header: int = 0
    footer: int = 0
    dtype: str = "i16"
    endian: str = "little"
    channels: int = 6
    scale: float = 1.0
    seq_offset: Optional[int] = None
    seq_size: int = 1

    @classmethod
    def from_dict(cls, d: dict) -> "Layout":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def describe(self) -> str:
        return f"header={self.header} footer={self.footer} {self.dtype}-{self.endian[0]}e x{self.channels}"


def decode_values(payload: bytes, layout: Layout) -> np.ndarray:
    body = payload[layout.header: len(payload) - layout.footer if layout.footer else None]
    w = DTYPES[layout.dtype]
    n = len(body) // w
    body = body[: n * w]
    e = "<" if layout.endian == "little" else ">"
    if layout.dtype == "i24":
        b = np.frombuffer(body, np.uint8).reshape(-1, 3).astype(np.int32)
        v = (b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)) if e == "<" else (b[:, 2] | (b[:, 1] << 8) | (b[:, 0] << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        return v.astype(np.float64) * layout.scale
    np_t = {"i16": "i2", "i32": "i4", "f32": "f4", "u16": "u2"}[layout.dtype]
    with np.errstate(invalid="ignore", over="ignore"):
        v = np.frombuffer(body, e + np_t).astype(np.float64)
    if layout.dtype == "f32":
        v = np.nan_to_num(v, nan=0.0, posinf=0.0, neginf=0.0)
    return v * layout.scale


@dataclass
class PacketDecoder:
    """Stateful: keeps leftover values that do not fill a whole frame, counts drops."""
    layout: Layout
    leftover: np.ndarray = field(default_factory=lambda: np.zeros(0))
    last_seq: Optional[int] = None
    dropped: int = 0
    packets: int = 0
    conceal: bool = True                  # fill lost packets so timing stays right
    last_frame: Optional[np.ndarray] = None
    frames_per_packet: int = 0

    def __call__(self, payload: bytes) -> np.ndarray:
        L = self.layout
        self.packets += 1
        gap = 0
        if L.seq_offset is not None and len(payload) >= L.seq_offset + L.seq_size:
            s = int.from_bytes(payload[L.seq_offset:L.seq_offset + L.seq_size], L.endian)
            if self.last_seq is not None:
                gap = (s - self.last_seq - 1) % (1 << (8 * L.seq_size))
                if not (0 < gap < 64):   # 0 = in order; huge = a reset or reordering, not a loss
                    gap = 0
                self.dropped += gap
            self.last_seq = s
        v = np.concatenate([self.leftover, decode_values(payload, L)])
        n = len(v) // L.channels
        self.leftover = v[n * L.channels:]
        out = v[: n * L.channels].reshape(n, L.channels)
        if n:
            self.frames_per_packet = n
        if gap and self.conceal and self.last_frame is not None and self.frames_per_packet:
            # hold the last good frame across the hole: keeps the stream's clock (so speech is not
            # sped up) and, unlike zeros, does not hit the band-pass with a 1 g step
            fill = np.repeat(self.last_frame[None, :], gap * self.frames_per_packet, axis=0)
            out = np.concatenate([fill, out])
        if len(out):
            self.last_frame = out[-1].copy()
        return out


def encode_frames(frames: np.ndarray, layout: Layout, seq: int = 0) -> bytes:
    """Inverse of decode (used by the simulator and tests)."""
    e = "<" if layout.endian == "little" else ">"
    hdr = b""
    if layout.header:
        hdr = bytearray(layout.header)
        if layout.seq_offset is not None:
            hdr[layout.seq_offset:layout.seq_offset + layout.seq_size] = (seq % (1 << (8 * layout.seq_size))).to_bytes(layout.seq_size, layout.endian)
        hdr = bytes(hdr)
    v = (np.asarray(frames, np.float64).reshape(-1) / layout.scale)
    if layout.dtype == "i24":
        iv = np.clip(np.round(v), -(1 << 23), (1 << 23) - 1).astype(np.int32) & 0xFFFFFF
        b = np.stack([(iv >> 0) & 255, (iv >> 8) & 255, (iv >> 16) & 255], 1).astype(np.uint8)
        body = (b if e == "<" else b[:, ::-1]).tobytes()
    elif layout.dtype == "f32":
        body = v.astype(e + "f4").tobytes()
    else:
        lim = {"i16": 32767, "i32": 2**31 - 1, "u16": 65535}[layout.dtype]
        np_t = {"i16": "i2", "i32": "i4", "u16": "u2"}[layout.dtype]
        body = np.clip(np.round(v), -lim - 1 if layout.dtype != "u16" else 0, lim).astype(e + np_t).tobytes()
    return hdr + body + bytes(layout.footer)
