"""Synthetic inputs only. No aircraft captures or receiver are required."""

import json
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from plot_flightpaths import _callsign, _segments, main, plot, read_tracks

# One data.json snapshot as older dump1090 versions write it. The second
# aircraft has not been located.
DATA_JSON = """[
{"hex":"abc123", "squawk":"1200", "flight":"TEST42  ", "lat":%f, "lon":%f, "validposition":1, "altitude":%d,  "vert_rate":0,"track":90, "validtrack":1,"speed":250, "messages":10, "seen":0},
{"hex":"def456", "squawk":"0000", "flight":"", "lat":0.000000, "lon":0.000000, "validposition":0, "altitude":5000,  "vert_rate":0,"track":0, "validtrack":0,"speed":0, "messages":3, "seen":1}
]
"""


class FlightpathTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "observations.json"
        self.output = self.source.with_suffix(".png")
        self.first = dict(hex="ABC123", lat=10, lon=20, altitude=0)
        self.next = dict(hex="abc123", lat=1, lon=-2, alt_baro=300)
        self.other = dict(hex="def456", lat=2, lon=3, altitude=600)
        self.none = dict(no_position=0, no_altitude=0, invalid=0)

    def test_multiple_snapshots_preserve_order_and_zero_altitude(self):
        lines = [json.dumps({"aircraft": [self.first, self.other]}), json.dumps(self.next)]
        self.source.write_text("\n".join(lines), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks["abc123"], [(20, 10, 0), (-2, 1, 300)])
        self.assertEqual(counts, self.none)
        before = self.source.read_bytes()
        self.assertEqual(plot(self.source, self.output, max_altitude=0, labels=True), (1, self.none))
        self.assertEqual(self.source.read_bytes(), before)
        self.assertTrue(self.output.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(set(self.source.parent.iterdir()), {self.source, self.output})

    def test_invalid_records_are_counted(self):
        rows = [self.first, None, {}, dict(self.first, lat=91), dict(self.first, lon=181),
                dict(self.first, hex="wrong"), dict(self.first, lat=float("nan")),
                dict(self.first, lat=None), dict(self.first, lon="20")]
        self.source.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        self.assertEqual(read_tracks(self.source),
                         ({"abc123": [(20, 10, 0)]}, dict(self.none, invalid=8)))

    def test_zero_latitude_and_longitude_is_not_a_position(self):
        rows = [dict(self.first, lat=0, lon=0), dict(self.first, lat=0.0, lon=0.0, altitude=5000),
                dict(self.first, lat=0), dict(self.first, lon=0)]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 0, 0), (0, 10, 0)]})
        self.assertEqual(counts, dict(self.none, no_position=2))

    def test_validposition_decides_when_present(self):
        self.source.write_text(DATA_JSON % (10, 20, 30000), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, 30000)]})
        self.assertEqual(counts, dict(self.none, no_position=1))
        self.assertEqual(plot(self.source, self.output), (1, counts))
        rows = [dict(self.first, validposition=0), dict(self.first, validposition=False),
                dict(self.other, lat=0, lon=0, validposition=1)]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"def456": [(0, 0, 600)]})
        self.assertEqual(counts, dict(self.none, no_position=2))

    def test_appended_snapshots_are_read_in_order(self):
        appended = "".join(DATA_JSON % (10 + step, 20, 30000) for step in range(3))
        self.source.write_text(appended, encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, 30000), (20, 11, 30000), (20, 12, 30000)]})
        self.assertEqual(counts, dict(self.none, no_position=3))
        snapshots = [{"now": 10, "aircraft": [self.first]}, {"now": 11, "aircraft": [self.next]}]
        self.source.write_text("".join(json.dumps(s, indent=2) for s in snapshots), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, 0), (-2, 1, 300)]})
        self.assertEqual(counts, self.none)

    def test_text_that_is_not_json_names_the_file_and_the_place(self):
        cases = [("not json", "line 5, column 1"), ('{"hex": "abc123", "lat": 10,\n', "line 6, column 1")]
        for tail, place in cases:
            self.source.write_text(DATA_JSON % (10, 20, 30000) + tail, encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                plot(self.source, self.output)
            self.assertIn(str(self.source), str(caught.exception))
            self.assertIn(place, str(caught.exception))
            self.assertFalse(self.output.exists())

    def test_file_that_cannot_be_plotted_is_named(self):
        cases = [(b'[{"hex": "abc123", "flight": "\xff"}]', "is not UTF-8 text"),
                 (b'[{"hex": "def456", "alt_baro": 5000}]', "has no valid record"),
                 (b'[{"hex": "def456", "lat": 91, "lon": 20}]', "has no valid record")]
        for data, reason in cases:
            self.source.write_bytes(data)
            with self.assertRaises(ValueError) as caught:
                plot(self.source, self.output)
            self.assertIn(f"{self.source} {reason}", str(caught.exception))
            self.assertFalse(self.output.exists())

    def test_records_without_a_position_are_not_invalid(self):
        snapshot = {"now": 10, "messages": 100, "aircraft": [
            dict(self.first, seen_pos=0.5), dict(hex="def456", alt_baro=12000, seen=3.0),
            dict(hex="def456", flight="TEST42  "), dict(hex="def456", lat=None, lon=None)]}
        self.source.write_text(json.dumps(snapshot), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, 0)]})
        self.assertEqual(counts, dict(self.none, no_position=3))

    def test_altitude_comes_from_the_first_field_with_a_number(self):
        place = dict(hex="abc123", lat=10, lon=20)
        rows = [dict(place, alt_geom=9000), dict(place, alt_baro="ground", alt_geom=150),
                dict(place, altitude=None, alt_baro=300), dict(place, alt_baro=250, alt_geom=400),
                dict(place, altitude=100, alt_baro=250)]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, alt) for alt in (9000, 150, 300, 250, 100)]})
        self.assertEqual(counts, self.none)

    def test_position_without_an_altitude_is_drawn_at_zero(self):
        place = dict(hex="abc123", lat=10, lon=20)
        rows = [place, dict(place, alt_baro="ground"), dict(place, altitude=None),
                dict(place, altitude=True), dict(place, alt_baro=300)]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        tracks, counts = read_tracks(self.source)
        self.assertEqual(tracks, {"abc123": [(20, 10, alt) for alt in (0, 0, 0, 0, 300)]})
        self.assertEqual(counts, dict(self.none, no_altitude=4))
        self.assertEqual(plot(self.source, self.output, max_altitude=0), (1, counts))

    def test_summary_line_names_each_count(self):
        rows = [self.first, dict(hex="abc123"), dict(self.next, alt_baro="ground"), None]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        result = StringIO()
        arguments = ["plot_flightpaths.py", str(self.source), str(self.output)]
        with patch("sys.argv", arguments), redirect_stdout(result):
            main()
        self.assertEqual(result.getvalue(),
                         f"Saved {self.output}. Tracks: 1. Records without a position: 1. "
                         "Positions without an altitude, drawn at 0 ft: 1. Invalid records: 1.\n")

    def test_array_of_snapshots_and_individual_records(self):
        documents = [
            {"now": 10, "aircraft": [self.first, None]},
            {"now": 11, "aircraft": []},
            {"now": 12, "aircraft": [self.next]},
            dict(self.other, hex="~ABC123"),
        ]
        self.source.write_text(json.dumps(documents, indent=2), encoding="utf-8-sig")
        expected = {"abc123": [(20, 10, 0), (-2, 1, 300)], "~abc123": [(3, 2, 600)]}
        self.assertEqual(read_tracks(self.source), (expected, dict(self.none, invalid=1)))

    def test_malformed_snapshot_does_not_produce_partial_plot(self):
        for bad in ({"aircraft": None}, {"aircraft": self.other}):
            rows = [json.dumps([{"aircraft": [self.first]}]), json.dumps([bad])]
            self.source.write_text("\n".join(rows), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Expected a list in aircraft"):
                plot(self.source, self.output)
            self.assertFalse(self.output.exists())

    def test_unrepresentable_and_invalid_numbers_do_not_discard_good_rows(self):
        rows = [dict(self.first, **{key: 10**400}) for key in ("lat", "lon", "altitude")]
        rows.extend([dict(self.first, lon=True), dict(self.next, alt_baro=-50)])
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        self.assertEqual(read_tracks(self.source),
                         ({"abc123": [(-2, 1, -50)]}, dict(self.none, invalid=4)))

    def test_extreme_altitudes_are_skipped_before_plotting(self):
        huge = '{"hex":"abc123","lon":1,"lat":2,"altitude":' + '9' * 5000 + '}'
        lines = [huge, json.dumps(dict(self.first, altitude=1e308)), json.dumps(self.next)]
        self.source.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(plot(self.source, self.output), (1, dict(self.none, invalid=2)))

    def test_antimeridian_breaks_lines_but_counts_one_track(self):
        rows = [dict(self.first, lon=lon, altitude=alt)
                for lon, alt in [(178, 900), (179, 800), (-179, 0), (179, 700)]]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        points = read_tracks(self.source)[0]["abc123"]
        self.assertEqual(list(_segments(points)), [points[:2], points[2:3], points[3:]])
        self.assertEqual(plot(self.source, self.output, max_altitude=0, labels=True), (1, self.none))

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
                                  list_callsigns=True, callsign_labels=True), (1, self.none))
        self.assertEqual(results.getvalue(), "TEST42\n")

    def test_numeric_callsign_and_complete_track(self):
        rows = [dict(self.first), dict(self.next, flight="123"), self.other]
        self.source.write_text(json.dumps(rows), encoding="utf-8")
        with self.assertRaises(ValueError):
            plot(self.source, self.output, callsigns="letter")
        self.assertEqual(plot(self.source, self.output, callsigns="present",
                              max_altitude=0, ground=True), (1, self.none))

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
