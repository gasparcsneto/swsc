"""Wire tests for the experimental baseline-v1 binary storage probe."""

import io
import unittest

import binary_probe as codec


HEADER = b'{"record":"header","schema_version":1,"commit":"fixture"}\n'


def packed(data):
    output = io.BytesIO()
    codec.encode(io.BytesIO(data), output)
    return output.getvalue()


def unpacked(data):
    output = io.BytesIO()
    codec.decode(io.BytesIO(data), output)
    return output.getvalue()


class BinaryProbeTest(unittest.TestCase):
    def test_preserves_nonstandard_rows_and_manual_sequence_gaps(self):
        source = (
            HEADER
            + b'{"record":"event","event":{"cycle":5,"phase":"ingress","packet":18446744073709551615,'
            + b'"sequence":0,"kind":{"type":"refused","reason":"admission_full"}}}\n'
            + b'{"record":"terminal","packet":18446744073709551615,'
            + b'"state":{"state":"refused","cycle":5,"reason":"admission_full"}}\n'
            + b' {"record":"unknown","value":"layout not understood"}\n'
            + b'{"record":"event","event":{"cycle":0,"phase":"ingress","packet":0,"sequence":100,'
            + b'"kind":{"type":"offered"}}}\n'
            + b'{"record":"event","event":{"cycle":0,"phase":"ingress","packet":0,"sequence":101,'
            + b'"kind":{"type":"unknown"}}}\n'
            + b'{"record":"terminal","packet":0,"state":{"state":"queued","tile":1,"port":"east"}}\n'
            + b'{"record":"event","event":{"cycle":0,"phase":"ingress","packet":0,"sequence":102,'
            + b'"kind":{"type":"admitted","tile":0}}}\n'
            + b'{"record":"footer","fidelity":"no final LF"}'
        )
        payload = packed(source)
        self.assertIn(b"layout not understood", payload)
        self.assertNotIn(b"admission_full", payload)
        self.assertNotIn(b'"type":"admitted"', payload)
        self.assertEqual(unpacked(payload), source)

    def test_rejects_truncation_bad_version_and_trailing_bytes(self):
        payload = packed(HEADER)
        for corrupted in (payload[:-1], payload[:-4], b"x" + payload[1:], payload + b"x"):
            with self.subTest(corrupted=corrupted):
                with self.assertRaises(ValueError):
                    unpacked(corrupted)

    def test_bounds_literal_resources_and_rejects_other_input_versions(self):
        for invalid in (HEADER.replace(b"1", b"2"), HEADER + b"x" * (codec.MAX_LINE + 1)):
            with self.assertRaises(ValueError):
                packed(invalid)


if __name__ == "__main__":
    unittest.main()
