#!/usr/bin/env python3
"""Reconcile an SCES object against an offline native Drive page transcript.

The private v1 manifest has folder_id and pages. Each page records page_token
from the request, next_page_token from the response, and normalized files.
Use null for the initial request token and the final response token. Store
only successful, complete connector responses. This command does not invoke
the connector and the transcript does not constitute an atomic listing. Use
a private get_file_metadata response when the listing omits candidate parents.
"""

import argparse
import json
from pathlib import Path
import sys

from sces_receipts import MAX_CIPHER, exclusive_json, fields, read_json, ref, sha, size, state_directory


PAGE_FIELDS = {"page_token", "next_page_token", "files"}


def page_token(value):
    if value is not None and (type(value) is not str or not value):
        raise ValueError("invalid page token")
    return value


def matches_envelope_metadata(row, ciphertext_bytes):
    length = row.get("size")
    correct_length = (
        (type(length) is int and length == ciphertext_bytes)
        or (type(length) is str and length == str(ciphertext_bytes))
    )
    return correct_length and row.get("shared") is False


def contains_parent(parents, parent_id):
    return isinstance(parents, list) and parent_id in parents


def select_readback(manifest, *, parent_id, opaque_name, ciphertext_bytes, max_pages,
                    expected_attempt_id=None, candidate_metadata=None):
    ref(parent_id)
    sha(opaque_name)
    size(ciphertext_bytes, MAX_CIPHER)
    if type(max_pages) is not int or max_pages < 1:
        raise ValueError("max-pages must be positive")
    if expected_attempt_id is not None:
        ref(expected_attempt_id)
    if candidate_metadata is not None and not isinstance(candidate_metadata, dict):
        raise ValueError("candidate metadata must be a normalized object")

    fields(manifest, "schema_version folder_id pages")
    if ref(manifest["folder_id"]) != parent_id:
        raise ValueError("listing does not belong to the expected folder")
    pages = manifest["pages"]
    if not isinstance(pages, list) or not pages:
        raise ValueError("listing requires at least one page")
    if len(pages) > max_pages:
        raise ValueError("listing exceeds the configured page limit")

    next_token = None
    visited_tokens = set()
    visited_ids = set()
    matches = {}
    for page in pages:
        if not isinstance(page, dict) or page.keys() != PAGE_FIELDS:
            raise ValueError("invalid listing page")
        token = page_token(page["page_token"])
        if token in visited_tokens:
            raise ValueError("duplicate page request token")
        if token != next_token:
            raise ValueError("page request breaks the listing token chain")
        visited_tokens.add(token)
        next_token = page_token(page["next_page_token"])
        if next_token is not None and next_token in visited_tokens:
            raise ValueError("listing continuation repeats a visited token")
        rows = page["files"]
        if not isinstance(rows, list):
            raise ValueError("listing files must be an array")
        for row in rows:
            if not isinstance(row, dict) or type(row.get("title")) is not str or not row["title"]:
                raise ValueError("listing entry must have a normalized title")
            remote_id = ref(row.get("id"))
            if remote_id in visited_ids:
                raise ValueError("duplicate file ID in listing")
            visited_ids.add(remote_id)
            if row["title"] == opaque_name:
                matches[remote_id] = row
    if next_token is not None:
        raise ValueError("listing ended with an unconsumed continuation")

    if expected_attempt_id is not None:
        if expected_attempt_id not in matches:
            raise ValueError("previous attempt ID not found under the expected title")
        selected = expected_attempt_id
    else:
        if len(matches) > 1:
            raise ValueError("ambiguous listing: previous attempt ID required")
        if not matches:
            if candidate_metadata is not None:
                raise ValueError("candidate metadata supplied without a matching listing entry")
            return None
        selected = next(iter(matches))

    row = matches[selected]
    parents = row.get("parent_ids")
    if not matches_envelope_metadata(row, ciphertext_bytes) or (
        parents is not None and not contains_parent(parents, parent_id)
    ):
        raise ValueError("candidate metadata does not match the size, privacy or folder pin")
    if candidate_metadata is None:
        if not contains_parent(parents, parent_id):
            raise ValueError("candidate metadata must establish the folder pin")
    elif (
        candidate_metadata.get("id") != selected
        or candidate_metadata.get("title") != opaque_name
        or not matches_envelope_metadata(candidate_metadata, ciphertext_bytes)
        or not contains_parent(candidate_metadata.get("parent_ids"), parent_id)
    ):
        raise ValueError("candidate metadata lookup does not match the ID, title, size, privacy or folder pin")
    return selected


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page-manifest", type=Path, required=True,
                        help="JSON transcript in an existing owner-only directory")
    parser.add_argument("--parent-id", required=True, help="authorized folder ID")
    parser.add_argument("--opaque-name", required=True, help="lowercase SHA-256 HMAC name")
    parser.add_argument("--ciphertext-bytes", type=int, required=True)
    parser.add_argument("--max-pages", type=int, required=True)
    parser.add_argument("--expected-attempt-id", help="ID retained from a previous upload attempt")
    parser.add_argument("--candidate-metadata", type=Path,
                        help="optional normalized get_file_metadata response in a private directory")
    parser.add_argument("--private-result", type=Path,
                        help="optional immutable readback selection in an existing owner-only directory")
    args = parser.parse_args()
    try:
        state_directory(args.page_manifest.absolute().parent)
        metadata = None
        if args.candidate_metadata is not None:
            state_directory(args.candidate_metadata.absolute().parent)
            metadata = read_json(args.candidate_metadata)
            if not isinstance(metadata, dict):
                raise ValueError("candidate metadata must be a normalized object")
        selected = select_readback(
            read_json(args.page_manifest),
            parent_id=args.parent_id, opaque_name=args.opaque_name,
            ciphertext_bytes=args.ciphertext_bytes, max_pages=args.max_pages,
            expected_attempt_id=args.expected_attempt_id, candidate_metadata=metadata,
        )
        if selected is None:
            report = {"status": "absent"}
        else:
            report = {"status": "readback_required"}
            if args.private_result is not None:
                state_directory(args.private_result.absolute().parent)
                exclusive_json(args.private_result, {**report, "remote_ref": selected})
    except (OSError, UnicodeError, RecursionError):
        parser.exit(1, "SCES reconciliation: cannot read or write private JSON\n")
    except ValueError as error:
        parser.exit(1, f"SCES reconciliation: {error}\n")
    print(json.dumps(report, separators=(",", ":")))


if __name__ == "__main__":
    sys.exit(cli())
