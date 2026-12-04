"""Offline SWSC Trust Witness messages and single-use recovery challenges."""

from __future__ import annotations

import os
from pathlib import Path
import secrets
from threading import Lock
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from distributed_journal import verify_authority_anchor
from distributed_protocol import require
import evidence_index as index
from sces_receipts import exclusive_json

SCOPE = "swsc-trust-witness"
VERSION = 1
SIGNATURE_DOMAIN = b"SWSC Trust Witness v1 Ed25519\0"
MAX_MESSAGE = 32 << 10
CHALLENGE_LIFETIME = 300


def key_digest(key):
    require(isinstance(key, Ed25519PublicKey), "expected a pinned Ed25519 public key")
    return index.sha256(key.public_bytes_raw())


def message(kind, **fields):
    return {"schema_version": VERSION, "scope": SCOPE, "kind": kind, **fields}


def read_message(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_MESSAGE, "invalid witness message size")
    try:
        value = index.json_obj(raw)
        require(index.canonical(value) == raw, "noncanonical witness message")
    except RecursionError as error:
        raise ValueError("witness message nesting exceeds decoder limits") from error
    return value


def validate(value, kind, fields):
    index.keys(value, ("schema_version", "scope", "kind", *fields), kind)
    require(type(value["schema_version"]) is int and value["schema_version"] == VERSION
            and value["scope"] == SCOPE and value["kind"] == kind, "unknown witness protocol or message")


def payload(value):
    try:
        data = index.canonical(value)
    except (TypeError, ValueError, OverflowError, RecursionError) as error:
        raise ValueError("invalid witness payload") from error
    require(len(data) <= MAX_MESSAGE, "witness payload exceeds its byte limit")
    return data


def sign(private_key, value):
    require(isinstance(private_key, Ed25519PrivateKey) and "signature" not in value,
            "expected an unsigned witness message and its signing key")
    data = payload(value)
    return {**index.json_obj(data), "signature": private_key.sign(SIGNATURE_DOMAIN + data).hex()}


def verify(public_key, signed):
    require(isinstance(public_key, Ed25519PublicKey) and isinstance(signed, dict)
            and index.is_hex(signed.get("signature"), 128), "invalid witness signature field or key")
    data = payload({key: value for key, value in signed.items() if key != "signature"})
    try:
        public_key.verify(bytes.fromhex(signed["signature"]), SIGNATURE_DOMAIN + data)
    except InvalidSignature as error:
        raise ValueError("invalid Trust Witness signature") from error
    return index.json_obj(data)


def state(private_key, witness_id, producer_key, anchor, previous):
    require(isinstance(private_key, Ed25519PrivateKey), "expected a witness signing key")
    verified_anchor = verify_authority_anchor(producer_key, payload(anchor))
    signed = sign(private_key, message("state", witness_id=witness_id, anchor=verified_anchor, previous=previous,
                                       producer_key_sha256=key_digest(producer_key)))
    verify_state(private_key.public_key(), witness_id, producer_key, signed)
    return signed


def verify_state(public_key, witness_id, producer_key, signed):
    require(key_digest(public_key) != key_digest(producer_key),
            "Trust Witness and producer must have distinct signing keys")
    value = verify(public_key, signed)
    validate(value, "state", ("witness_id", "producer_key_sha256", "anchor", "previous"))
    require(index.is_hex(witness_id, 32) and value["witness_id"] == witness_id,
            "witness identity differs from the pin")
    require(value["producer_key_sha256"] == key_digest(producer_key),
            "witnessed producer key differs from the pin")
    require(value["previous"] is None or index.is_hex(value["previous"]),
            "invalid previous witness state digest")
    verify_authority_anchor(producer_key, payload(value["anchor"]))
    return value


def validate_challenge(challenge):
    validate(challenge, "challenge", ("witness_id", "witness_key_sha256", "state_sha256", "nonce", "issued_at"))
    require(index.is_hex(challenge["witness_id"], 32)
            and all(index.is_hex(challenge[key]) for key in ("witness_key_sha256", "state_sha256", "nonce"))
            and index.is_uint(challenge["issued_at"], 1 << 63), "invalid witness challenge")


def require_current_challenge(challenge):
    now = int(time.time())
    require(challenge["issued_at"] <= now < challenge["issued_at"] + CHALLENGE_LIFETIME,
            "witness challenge expired or clocks disagree")


def confirmation(private_key, challenge, signed_state):
    validate_challenge(challenge)
    require_current_challenge(challenge)
    require(isinstance(private_key, Ed25519PrivateKey)
            and challenge["witness_key_sha256"] == key_digest(private_key.public_key()),
            "challenge witness key differs from the pin")
    require(challenge["witness_id"] == signed_state["witness_id"]
            and challenge["state_sha256"] == index.sha256(payload(signed_state)),
            "challenge does not name the persisted witness state")
    return sign(private_key, message("confirmation", nonce=challenge["nonce"],
                                     challenge_sha256=index.sha256(payload(challenge)), state=signed_state))


def private_challenge_path(path):
    path = Path(path)
    directory = index.ordinary_directory(path.parent.resolve(strict=True))
    info = directory.lstat()
    require(info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "keep the pending challenge in an owner-only directory")
    return directory / path.name


class RecoverySession:
    """Pin an independent witness tip and consume one fresh, authenticated answer."""

    def __init__(self, witness_id, public_key, public_key_sha256, state_sha256, challenge, pending=None):
        validate_challenge(challenge)
        require(key_digest(public_key) == public_key_sha256 == challenge["witness_key_sha256"],
                "witness public key differs from the independent pin")
        require(witness_id == challenge["witness_id"] and state_sha256 == challenge["state_sha256"],
                "challenge differs from the independent witness identity or state pin")
        self._challenge = payload(challenge)
        self._public_key = public_key
        self._pending = pending
        self._spent = False
        self._lock = Lock()

    @property
    def challenge(self):
        return read_message(self._challenge)

    @classmethod
    def create(cls, witness_id, public_key, *, public_key_sha256, state_sha256, pending=None):
        challenge = message("challenge", witness_id=witness_id, witness_key_sha256=public_key_sha256,
                            state_sha256=state_sha256, nonce=secrets.token_hex(32), issued_at=int(time.time()))
        if pending is not None:
            pending = private_challenge_path(pending)
        session = cls(witness_id, public_key, public_key_sha256, state_sha256, challenge, pending)
        if pending is not None:
            exclusive_json(pending, challenge)
        return session

    @classmethod
    def load(cls, pending, witness_id, public_key, *, public_key_sha256, state_sha256):
        pending = private_challenge_path(pending)
        with index.opened_file(pending.parent, pending.name) as stream:
            info = os.fstat(stream.fileno())
            require(info.st_uid == os.geteuid() and not info.st_mode & 0o077
                    and 0 < info.st_size <= MAX_MESSAGE, "expected a private local pending challenge")
            challenge = read_message(stream.read(MAX_MESSAGE + 1))
        return cls(witness_id, public_key, public_key_sha256, state_sha256, challenge, pending)

    def authenticate(self, response, producer_key):
        challenge = self.challenge
        require_current_challenge(challenge)
        require(key_digest(self._public_key) != key_digest(producer_key),
                "Trust Witness and producer must have distinct signing keys")
        confirmed = verify(self._public_key, response)
        validate(confirmed, "confirmation", ("nonce", "challenge_sha256", "state"))
        require(confirmed["nonce"] == challenge["nonce"]
                and confirmed["challenge_sha256"] == index.sha256(self._challenge),
                "confirmation does not match this recovery challenge")
        value = verify_state(self._public_key, challenge["witness_id"], producer_key, confirmed["state"])
        require(index.sha256(payload(confirmed["state"])) == challenge["state_sha256"],
                "confirmation differs from the independently retained latest witness state")
        self._consume()
        return value["anchor"]

    def _consume(self):
        with self._lock:
            require(not self._spent, "recovery challenge already consumed")
            if self._pending is not None:
                spent = self._pending.with_name(".swsc-challenge-used-" + self.challenge["nonce"])
                try:
                    fd = os.open(spent, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600)
                except FileExistsError as error:
                    raise ValueError("recovery challenge already consumed") from error
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                index.sync_parent(spent)
            self._spent = True
