import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
from sces_native_reconcile import MAX_CIPHER, select_readback
from sces_receipts import MAX_JSON


PARENT = "PrivateSyntheticFolder"
NAME = "a" * 64
LENGTH = 2024


def row(ref="SyntheticRemoteID", **updates):
    return {
        "id": ref,
        "title": NAME,
        "size": str(LENGTH),
        "shared": False,
        "parent_ids": [PARENT],
        **updates,
    }


def page(*rows, token=None, following=None):
    return {"page_token": token, "next_page_token": following, "files": list(rows)}


def manifest(*pages):
    return {"schema_version": 1, "folder_id": PARENT, "pages": list(pages)}


def select(value, **kwargs):
    options = {
        "parent_id": PARENT,
        "opaque_name": NAME,
        "ciphertext_bytes": LENGTH,
        "max_pages": 5,
        **kwargs,
    }
    return select_readback(value, **options)


class SCESNativeReconcileTests(unittest.TestCase):
    def test_title_regression_and_empty_intermediate_page(self):
        listing = manifest(
            page(row("OtherID", title="Different title", name=NAME), following="next-A"),
            page(token="next-A", following="next-B"),
            page(row(name="Raw name is not the connector title"), token="next-B"),
        )
        self.assertEqual(select(listing), "SyntheticRemoteID")
        only_raw_name = row(name=NAME)
        del only_raw_name["title"]
        with self.assertRaisesRegex(ValueError, "normalized title"):
            select(manifest(page(only_raw_name)))

    def test_complete_absence_and_no_substitution_for_lost_attempt(self):
        self.assertIsNone(select(manifest(page())))
        for candidate in (manifest(page()), manifest(page(row("NewID")))):
            with self.subTest(candidate=candidate):
                with self.assertRaisesRegex(ValueError, "previous attempt ID not found"):
                    select(candidate, expected_attempt_id="OldID")
        with self.assertRaisesRegex(ValueError, "previous attempt ID not found"):
            select(manifest(page(row("OldID", title="Renamed"), row("NewID"))),
                   expected_attempt_id="OldID")

    def test_homonyms_require_the_exact_previous_attempt(self):
        listing = manifest(page(row("CandidateA"), following="next"),
                           page(row("CandidateB", size=LENGTH), token="next"))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            select(listing)
        self.assertEqual(select(listing, expected_attempt_id="CandidateB"), "CandidateB")
        with self.assertRaisesRegex(ValueError, "previous attempt ID not found"):
            select(listing, expected_attempt_id="MissingID")

    def test_metadata_pin_applies_to_the_selected_previous_attempt(self):
        for updates in (
            {"size": str(LENGTH + 1)}, {"size": 0}, {"size": True}, {"size": None},
            {"shared": True}, {"shared": None}, {"shared": 0},
            {"parent_ids": ["AnotherFolder"]}, {"parent_ids": PARENT},
        ):
            with self.subTest(updates=updates):
                listing = manifest(page(row("GoodID"), row("OldID", **updates)))
                with self.assertRaisesRegex(ValueError, "candidate metadata"):
                    select(listing, expected_attempt_id="OldID")
        wrong_folder = {**manifest(page(row())), "folder_id": "AnotherFolder"}
        with self.assertRaisesRegex(ValueError, "expected folder"):
            select(wrong_folder)

    def test_lookup_recovers_folder_pin_omitted_by_connector_listing(self):
        listing = manifest(
            page(row("OlderID", parent_ids=None), following="next"),
            page(row("SelectedID", parent_ids=None), token="next"),
        )
        options = {"expected_attempt_id": "SelectedID"}
        with self.assertRaisesRegex(ValueError, "must establish the folder pin"):
            select(listing, **options)
        metadata = row("SelectedID", size=LENGTH)
        self.assertEqual(select(listing, candidate_metadata=metadata, **options), "SelectedID")
        self.assertEqual(select(manifest(page(row("SelectedID"))), **options), "SelectedID")
        for update in (
            {"id": "OlderID"}, {"title": "Unexpected"}, {"size": str(LENGTH + 1)},
            {"shared": True}, {"parent_ids": ["AnotherFolder"]}, {"parent_ids": None},
        ):
            with self.subTest(update=update):
                with self.assertRaisesRegex(ValueError, "candidate metadata lookup"):
                    select(listing, candidate_metadata={**metadata, **update}, **options)
        wrong_listing_pin = manifest(page(row("SelectedID", size=LENGTH + 1, parent_ids=None)))
        with self.assertRaisesRegex(ValueError, "candidate metadata does not match"):
            select(wrong_listing_pin, candidate_metadata=metadata, **options)
        with self.assertRaisesRegex(ValueError, "without a matching listing entry"):
            select(manifest(page()), candidate_metadata=metadata)

    def test_incomplete_chain_cannot_select_candidate_or_report_absence(self):
        for page_rows in ((), (row(),)):
            with self.subTest(page_rows=page_rows):
                with self.assertRaisesRegex(ValueError, "unconsumed continuation"):
                    select(manifest(page(*page_rows, following="missing")))
        with self.assertRaisesRegex(ValueError, "token chain"):
            select(manifest(page(following="expected"), page(token="skipped")))
        with self.assertRaisesRegex(ValueError, "token chain"):
            select(manifest(page(token="not-an-initial-token")))
        with self.assertRaisesRegex(ValueError, "duplicate page request token"):
            select(manifest(page(), page()))

    def test_duplicate_ids_and_token_cycles_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "duplicate file ID"):
            select(manifest(page(row(title="Unrelated"), following="next"),
                            page(row(title="Renamed"), token="next")))
        with self.assertRaisesRegex(ValueError, "repeats a visited token"):
            select(manifest(page(following="again"), page(token="again", following="again")))

    def test_shape_and_limits(self):
        with self.assertRaisesRegex(ValueError, "page limit"):
            select(manifest(page(following="next"), page(token="next")), max_pages=1)
        for maximum in (0, -1, True):
            with self.assertRaisesRegex(ValueError, "max-pages"):
                select(manifest(page()), max_pages=maximum)
        for payload in (0, True, MAX_CIPHER + 1):
            with self.assertRaisesRegex(ValueError, "byte count"):
                select(manifest(page()), ciphertext_bytes=payload)
        self.assertEqual(select(manifest(page(row(size=MAX_CIPHER))), ciphertext_bytes=MAX_CIPHER),
                         "SyntheticRemoteID")
        for response in (
            {"page_token": None, "files": []},
            {**page(), "files": None},
            {**page(), "next_page_token": ""},
            {**page(), "next_page_token": 2},
            {**page(), "incomplete_search": True},
            page({"title": NAME}),
        ):
            with self.subTest(response=response):
                with self.assertRaises(ValueError):
                    select(manifest(response))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            select(manifest(page()), opaque_name="bad")
        with self.assertRaisesRegex(ValueError, "at least one page"):
            select(manifest())

    def cli(self, source, *extras):
        return subprocess.run(
            [sys.executable, str(TOOLS / "sces_native_reconcile.py"),
             "--page-manifest", str(source), "--parent-id", PARENT, "--opaque-name", NAME,
             "--ciphertext-bytes", str(LENGTH), "--max-pages", "5", *extras],
            capture_output=True, text=True,
        )

    def test_cli_output_keeps_selection_private_and_absence_observational(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            source, selection = home / "pages.json", home / "decision.json"
            source.write_text(json.dumps(manifest(page(row()))), encoding="utf-8")
            command = ("--private-result", str(selection))
            result = self.cli(source, *command)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"status": "readback_required"})
            self.assertEqual(json.loads(selection.read_text()),
                             {"status": "readback_required", "remote_ref": "SyntheticRemoteID"})
            self.assertEqual(stat.S_IMODE(selection.stat().st_mode), 0o600)
            source.write_text(json.dumps(manifest(page(row("NewID")))), encoding="utf-8")
            result = self.cli(source, *command)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("NewID", result.stderr)
            source.write_text(json.dumps(manifest(page())), encoding="utf-8")
            unused = home / "absent.json"
            result = self.cli(source, "--private-result", str(unused))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"status": "absent"})
            self.assertFalse(unused.exists())

    def test_cli_rejects_duplicate_json_fields_and_oversized_transcript(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "pages.json"
            source.write_text('{"schema_version":1,"schema_version":1}')
            malformed = self.cli(source)
            self.assertNotEqual(malformed.returncode, 0)
            self.assertIn("duplicate JSON field", malformed.stderr)
            self.assertEqual(malformed.stdout, "")
            with source.open("wb") as out:
                out.truncate(MAX_JSON + 1)
            oversized = self.cli(source)
            self.assertNotEqual(oversized.returncode, 0)
            self.assertIn("bounded regular file", oversized.stderr)
            self.assertEqual(oversized.stdout, "")

    def test_cli_reads_candidate_metadata_only_from_private_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            source, metadata, selection = (home / name for name in ("pages.json", "metadata.json", "out.json"))
            source.write_text(json.dumps(manifest(page(row(parent_ids=None)))))
            metadata.write_text("null")
            options = ("--candidate-metadata", str(metadata), "--private-result", str(selection))
            invalid = self.cli(source, *options)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(invalid.stdout, "")
            self.assertFalse(selection.exists())
            metadata.write_text(json.dumps(row()))
            complete = self.cli(source, *options)
            self.assertEqual(complete.returncode, 0, complete.stderr)
            self.assertEqual(json.loads(complete.stdout), {"status": "readback_required"})
            self.assertEqual(json.loads(selection.read_text())["remote_ref"], "SyntheticRemoteID")
            visible = home / "visible"
            visible.mkdir()
            visible.chmod(0o755)
            misplaced = visible / "metadata.json"
            misplaced.write_text(metadata.read_text())
            private_required = self.cli(source, "--candidate-metadata", str(misplaced))
            self.assertNotEqual(private_required.returncode, 0)
            self.assertEqual(private_required.stdout, "")


if __name__ == "__main__":
    unittest.main()
