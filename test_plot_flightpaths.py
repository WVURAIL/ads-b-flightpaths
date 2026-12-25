"""Synthetic inputs only. No aircraft captures or receiver are required."""

import json
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plot_flightpaths import _callsign, _segments, plot, read_tracks


class FlightpathTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "observations.json"
        self.output = self.source.with_suffix(".png")
        self.first = dict(hex="ABC123", lat=0, lon=0, altitude=0)
        self.next = dict(hex="abc123", lat=1, lon=-2, alt_baro=300)
        self.other = dict(hex="def456", lat=2, lon=3, altitude=600)

    def test_multiple_snapshots_preserve_order_and_zero_coordinates(self):
        lines = [json.dumps({"aircraft": [self.first, self.other]}), json.dumps(self.next)]
        self.source.write_text("\n".join(lines), encoding="utf-8")
        tracks, skipped = read_tracks(self.source)
        self.assertEqual(tracks["abc123"], [(0, 0, 0), (-2, 1, 300)])
        self.assertEqual(skipped, 0)
        before = self.source.read_bytes()
        self.assertEqual(plot(self.source, self.output, max_altitude=0, labels=True), (1, 0))
        self.assertEqual(self.source.read_bytes(), before)
        self.assertTrue(self.output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(set(self.source.parent.iterdir()), {self.source, self.output})

    def test_invalid_positions_are_counted(self):
        rows = [self.first, None, {}, dict(self.first, lat=91), dict(self.first, lon=181),
                dict(self.first, altitude="ground"), dict(self.first, hex="wrong"),
                dict(self.first, altitude=True), dict(self.first, lat=float("nan"))]
        self.source.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        self.assertEqual(read_tracks(self.source), ({"abc123": [(0, 0, 0)]}, 8))

    def test_array_of_snapshots_and_individual_records(self):
        documents = [
            {"now": 10, "aircraft": [self.first, None]},
            {"now": 11, "aircraft": []},
            {"now": 12, "aircraft": [self.next]},
            dict(self.other, hex="~ABC123"),
        ]
        self.source.write_text(json.dumps(documents, indent=2), encoding="utf-8-sig")
        expected = {"abc123": [(0, 0, 0), (-2, 1, 300)], "~abc123": [(3, 2, 600)]}
        self.assertEqual(read_tracks(self.source), (expected, 1))

    def test_malformed_snapshot_does_not_produce_partial_plot(self):
        for bad in ({"aircraft": None}, {"aircraft": self.other}):
            rows = [json.dumps([{"aircraft": [self.first]}]), json.dumps([bad])]
            self.source.write_text("\n".join(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Expected a list in aircraft"):
                plot(self.source, self.output)
            self.assertFalse(self.output.exists())

    def test_unrepresentable_and_invalid_numbers_do_not_discard_good_rows(self):
        rows = [dict(self.first, **{key: 10**400}) for key in ("lat", "lon", "altitude")]
        rows.extend([dict(self.next, altitude=None), dict(self.next, altitude="ground"),
                     dict(self.first, lon=True), dict(self.next, alt_baro=-50)])
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        self.assertEqual(read_tracks(self.source), ({"abc123": [(-2, 1, -50)]}, 6))

    def test_extreme_altitudes_are_skipped_before_plotting(self):
        huge = '{"hex":"abc123","lon":1,"lat":2,"altitude":' + '9' * 5000 + '}'
        lines = [huge, json.dumps(dict(self.first, altitude=1e308)), json.dumps(self.next)]
        self.source.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(plot(self.source, self.output), (1, 2))

    def test_antimeridian_breaks_lines_but_counts_one_track(self):
        rows = [dict(self.first, lon=lon, altitude=alt)
                for lon, alt in [(178, 900), (179, 800), (-179, 0), (179, 700)]]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        points = read_tracks(self.source)[0]["abc123"]
        self.assertEqual(list(_segments(points)), [points[:2], points[2:3], points[3:]])
        self.assertEqual(plot(self.source, self.output, max_altitude=0, labels=True), (1, 0))

    def test_exact_half_turn_stays_connected(self):
        points = [(0, 45, 250), (180, 46, 300)]
        self.assertEqual(list(_segments(points)), [points])

    def test_previous_output_and_source_are_protected(self):
        data = json.dumps(self.first).encode()
        self.source.write_bytes(data)
        self.output.write_bytes(b"previous")
        with self.assertRaises(FileExistsError):
            plot(self.source, self.output)
        self.assertEqual(self.output.read_bytes(), b"previous")
        with self.assertRaises(ValueError):
            plot(self.source, self.source)
        self.assertEqual(self.source.read_bytes(), data)

    def test_bad_or_filtered_input_leaves_no_image(self):
        for text in ("", "{broken", "[]", '{"aircraft":null}', json.dumps(self.other)):
            self.source.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                plot(self.source, self.output, max_altitude=5)
            self.assertFalse(self.output.exists())

    def test_callsign_is_optional_and_normalized(self):
        self.assertEqual(_callsign({"flight": " test42  "}), "TEST42")
        for value in (None, 123, "", " ", "９", "X/1", "ABC123456", "A\nB"):
            self.assertIsNone(_callsign({"flight": value}))

    def test_only_plotted_tracks_export_and_labels_are_opt_in(self):
        rows = [dict(self.first, flight="TEST42 "), dict(self.next, flight="test42"),
                dict(self.other, flight="1234")]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        results = StringIO()
        with redirect_stdout(results):
            self.assertEqual(plot(self.source, self.output, max_altitude=0,
                                  list_callsigns=True, callsign_labels=True), (1, 0))
        self.assertEqual(results.getvalue(), "TEST42\n")

    def test_numeric_callsign_and_complete_track(self):
        rows = [dict(self.first), dict(self.next, flight="123"), self.other]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        with self.assertRaises(ValueError):
            plot(self.source, self.output, callsigns="letter")
        self.assertEqual(plot(self.source, self.output, callsigns="present",
                              max_altitude=0, ground=True), (1, 0))

    def test_multiple_identifiers_are_listed_but_not_mislabelled(self):
        rows = [dict(self.first, flight="TESTB"), dict(self.next, flight="TESTA")]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        result = StringIO()
        with patch("mpl_toolkits.mplot3d.axes3d.Axes3D.text") as text, redirect_stdout(result):
            plot(self.source, self.output, callsign_labels=True, list_callsigns=True)
        text.assert_not_called()
        self.assertEqual(result.getvalue(), "TESTA\nTESTB\n")

    def test_failed_write_discloses_no_callsigns(self):
        self.source.write_text(json.dumps(dict(self.first, flight="TEST42")), encoding="utf-8")
        self.output.write_bytes(b"prior")
        result = StringIO()
        with redirect_stdout(result), self.assertRaises(FileExistsError):
            plot(self.source, self.output, list_callsigns=True)
        self.assertEqual(result.getvalue(), "")
        self.assertEqual(self.output.read_bytes(), b"prior")


if __name__ == "__main__":
    unittest.main()
