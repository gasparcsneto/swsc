#!/usr/bin/env python3
"""Experimental, reversible baseline-v1 JSONL storage codec using only stdlib."""

import argparse
import re
import sys
from collections import namedtuple


MAGIC = b"SWSCB\x01\n"
MAX_LINE = 16384
MAX_UINT = (1 << 64) - 1
MANUAL_SEQUENCE = 128
LITERAL = 0
END = 255
NUMBER = rb"(0|[1-9][0-9]{0,19})"
TOKEN = rb"([a-z_]+)"
EVENT = re.compile(
    rb'^\{"record":"event","event":\{"cycle":' + NUMBER
    + rb',"phase":"' + TOKEN + rb'","packet":' + NUMBER + rb',"sequence":'
    + NUMBER + rb',"kind":\{"type":"' + TOKEN + rb'"(.*)\}\}\}\n$'
)
TERMINAL = re.compile(
    rb'^\{"record":"terminal","packet":' + NUMBER
    + rb',"state":\{"state":"' + TOKEN + rb'"(.*)\}\}\n$'
)

REASONS = (
    b"no_route", b"injection_full", b"admission_full", b"closed",
    b"stale_session", b"stale_epoch", b"response_queue_full", b"memory_object",
    b"wrong_memory_owner", b"memory_bounds", b"policy_denied", b"replay_unavailable",
    b"replay_duplicate", b"replay_too_old",
)
PORTS = (b"north", b"east", b"south", b"west", b"injection", b"response_injection")
WORDS = {"reason": REASONS, "port": PORTS}
WORD_IDS = {
    field: {word: index for index, word in enumerate(values)}
    for field, values in WORDS.items()
}
CYCLE_FIELDS = {"cycle", "due_cycle", "arrival_cycle", "completion_cycle"}
Layout = namedtuple("Layout", "tag phase kind fields pattern renderer text")


def make_layout(tag, phase, kind, *fields):
    pattern = b""
    renderer = b""
    for field in fields:
        label = b',"' + field.encode("ascii") + b'":'
        is_word = field in WORDS
        pattern += label + (b'"' + TOKEN + b'"' if is_word else NUMBER)
        renderer += label + (b'"%s"' if is_word else b"%d")
    if phase is None:
        text = b'{"record":"terminal","packet":%d,"state":{"state":"' + kind + b'"'
        text += renderer + b"}}\n"
    else:
        text = b'{"record":"event","event":{"cycle":%d,"phase":"' + phase
        text += b'","packet":%d,"sequence":%d,"kind":{"type":"' + kind + b'"'
        text += renderer + b"}}}\n"
    suffix = re.compile(pattern).fullmatch if fields else None
    return Layout(tag, phase, kind, fields, suffix, renderer, text)


# Tags are stable within this experimental revision.
LAYOUTS = [
    make_layout(1, b"ingress", b"offered"),
    make_layout(2, b"ingress", b"admitted", "tile"),
    make_layout(3, b"ingress", b"refused", "reason"),
    make_layout(4, b"ingress", b"pending_admission", "tile"),
    make_layout(5, b"arbitration", b"granted", "from", "to", "arrival_cycle"),
    make_layout(6, b"arrival", b"arrived", "from", "to"),
    make_layout(7, b"destination", b"ejected", "tile"),
    make_layout(8, b"destination", b"service_started", "tile", "completion_cycle"),
    make_layout(9, b"destination", b"delivered", "tile"),
    make_layout(10, b"destination", b"dropped", "tile", "reason"),
    make_layout(11, b"destination", b"offered"),
    make_layout(12, b"destination", b"admitted", "tile"),
    make_layout(13, b"destination", b"refused", "reason"),
    make_layout(20, None, b"delivered", "tile", "cycle"),
    make_layout(21, None, b"refused", "cycle", "reason"),
    make_layout(22, None, b"dropped", "tile", "cycle", "reason"),
    make_layout(23, None, b"pending_admission", "tile", "due_cycle"),
    make_layout(24, None, b"queued", "tile", "port"),
    make_layout(25, None, b"in_transit", "from", "to", "arrival_cycle"),
    make_layout(26, None, b"reception", "tile"),
    make_layout(27, None, b"in_service", "tile", "due_cycle"),
]
PARSE_LAYOUT = {(layout.phase, layout.kind): layout for layout in LAYOUTS}
TAG_LAYOUT = {layout.tag: layout for layout in LAYOUTS}


def parsed_row(line):
    if line.startswith(b'{"record":"event"'):
        match = EVENT.fullmatch(line)
        if match is None:
            return None
        cycle, phase, packet, sequence, kind, suffix = match.groups()
        event_values = int(cycle), int(packet), int(sequence)
    elif line.startswith(b'{"record":"terminal"'):
        match = TERMINAL.fullmatch(line)
        if match is None:
            return None
        packet, kind, suffix = match.groups()
        phase = None
        event_values = (int(packet),)
    else:
        return None
    if any(value > MAX_UINT for value in event_values):
        return None

    layout = PARSE_LAYOUT.get((phase, kind))
    if layout is None:
        return None
    if layout.pattern is None:
        return (layout, event_values, ()) if not suffix else None
    detail = layout.pattern(suffix)
    if detail is None:
        return None

    values = []
    for field, token in zip(layout.fields, detail.groups(), strict=True):
        if field in WORD_IDS:
            value = WORD_IDS[field].get(token)
            if value is None:
                return None
        else:
            value = int(token)
            if value > MAX_UINT:
                return None
        values.append(value)
    return layout, event_values, values


def append_uint(chunk, value):
    while value >= 128:
        chunk.append((value & 127) | 128)
        value >>= 7
    chunk.append(value)


def encode_delta(value):
    return value * 2 if value >= 0 else -value * 2 - 1


def decode_delta(value):
    return value // 2 if value % 2 == 0 else -(value // 2) - 1


def read_uint(read):
    value = 0
    for shift in range(0, 70, 7):
        byte = read(1)
        if not byte:
            raise ValueError("truncated varint")
        current = byte[0]
        value |= (current & 127) << shift
        if current < 128:
            if value >= 1 << 65 or (shift and current == 0):
                raise ValueError("out-of-range or overlong varint")
            return value
    raise ValueError("excessive varint length")


def check_uint(value):
    if not 0 <= value <= MAX_UINT:
        raise ValueError("reconstructed field exceeds u64")
    return value


def encode(source, output):
    chunk = bytearray(MAGIC)
    cycle = previous_packet = expected_sequence = 0
    first_line = True
    while line := source.readline(MAX_LINE + 1):
        if len(line) > MAX_LINE:
            raise ValueError("JSONL record exceeds 16384-byte codec limit")
        if first_line:
            if not line.startswith(b'{"record":"header","schema_version":1,'):
                raise ValueError("expected a canonical baseline-v1 stream header")
            first_line = False
        parsed = parsed_row(line)
        if parsed is None:
            chunk.append(LITERAL)
            append_uint(chunk, len(line))
            chunk.extend(line)
        else:
            layout, fields, details = parsed
            if layout.phase is not None:
                event_cycle, packet, sequence = fields
                manual = sequence != expected_sequence
                chunk.append(layout.tag | (MANUAL_SEQUENCE if manual else 0))
                append_uint(chunk, encode_delta(event_cycle - cycle))
                cycle = event_cycle
                if manual:
                    append_uint(chunk, sequence)
                expected_sequence = sequence + 1
            else:
                (packet,) = fields
                chunk.append(layout.tag)
            append_uint(chunk, encode_delta(packet - previous_packet))
            previous_packet = packet
            for field, value in zip(layout.fields, details, strict=True):
                append_uint(chunk, encode_delta(value - cycle) if field in CYCLE_FIELDS else value)
        if len(chunk) >= 65536:
            output.write(chunk)
            chunk.clear()
    if first_line:
        raise ValueError("expected a baseline-v1 JSONL stream")
    chunk.append(END)
    output.write(chunk)


def decode(source, output):
    read = source.read
    if read(len(MAGIC)) != MAGIC:
        raise ValueError("wrong binary probe magic or revision")
    chunk = bytearray()
    cycle = previous_packet = expected_sequence = 0
    while raw_tag := read(1):
        tag = raw_tag[0]
        if tag == END:
            if read(1):
                raise ValueError("unexpected bytes after end marker")
            output.write(chunk)
            return
        if tag == LITERAL:
            length = read_uint(read)
            if not 0 < length <= MAX_LINE:
                raise ValueError("literal exceeds codec limit")
            raw = read(length)
            if len(raw) != length:
                raise ValueError("truncated literal")
            chunk.extend(raw)
        else:
            manual = bool(tag & MANUAL_SEQUENCE)
            layout = TAG_LAYOUT.get(tag & 127)
            if layout is None or (manual and layout.phase is None):
                raise ValueError("unknown or invalid binary probe tag")
            if layout.phase is not None:
                cycle = check_uint(cycle + decode_delta(read_uint(read)))
                sequence = check_uint(read_uint(read) if manual else expected_sequence)
                expected_sequence = sequence + 1
            packet = check_uint(previous_packet + decode_delta(read_uint(read)))
            previous_packet = packet
            values = [cycle, packet, sequence] if layout.phase is not None else [packet]
            for field in layout.fields:
                value = read_uint(read)
                if field in CYCLE_FIELDS:
                    value = check_uint(cycle + decode_delta(value))
                elif field in WORDS:
                    alphabet = WORDS[field]
                    if value >= len(alphabet):
                        raise ValueError("invalid dictionary code")
                    value = alphabet[value]
                else:
                    value = check_uint(value)
                values.append(value)
            chunk.extend(layout.text % tuple(values))
        if len(chunk) >= 65536:
            output.write(chunk)
            chunk.clear()
    raise ValueError("missing end marker")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direction", choices=("encode", "decode"))
    command = parser.parse_args().direction
    try:
        codec = encode if command == "encode" else decode
        codec(sys.stdin.buffer, sys.stdout.buffer)
        sys.stdout.buffer.flush()
    except (OSError, ValueError) as error:
        parser.exit(1, f"binary probe: {error}\n")


if __name__ == "__main__":
    main()
