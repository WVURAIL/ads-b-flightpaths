"""Plot local ADS-B observations in a new PNG. No receiver or network is needed."""

import argparse
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

_ALTITUDE_FIELDS = ("altitude", "alt_baro", "alt_geom")
_JSON_SPACE = re.compile(r"[ \t\n\r]*")


def observations(source):
    """Yield the records of every JSON value in the file, in file order.

    A value is a record, a snapshot with an aircraft list, or an array of
    either. Values may follow one another, as in JSON Lines or in a file made
    by appending snapshots.
    """
    try:
        text = source.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError(f"{source} is not UTF-8 text: {error}") from None
    # Plot in double precision. Even very long integer literals decode to infinity
    # instead of aborting an otherwise valid capture at Python's integer digit limit.
    decoder = json.JSONDecoder(parse_int=float)
    start = _JSON_SPACE.match(text).end()
    while start < len(text):
        try:
            doc, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError as error:
            raise ValueError(f"{source} is not valid JSON at line {error.lineno}, "
                             f"column {error.colno}: {error.msg}") from None
        start = _JSON_SPACE.match(text, end).end()
        for item in doc if isinstance(doc, list) else [doc]:
            if isinstance(item, dict) and "aircraft" in item:
                if not isinstance(item["aircraft"], list):
                    raise ValueError("Expected a list in aircraft")
                yield from item["aircraft"]
            else:
                yield item


def _finite_number(value):
    """Exclude booleans, nonfinite values and unrepresentable integer arguments."""
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def _callsign(row):
    value = row.get("flight")
    if not isinstance(value, str) or not value.isascii():
        return None
    value = value.strip().upper()
    return value if re.fullmatch(r"[A-Z0-9]{1,8}", value) else None


def _has_position(row):
    """Tell whether a record reports where the aircraft is."""
    # The data.json of older dump1090 versions sets validposition to 0 and writes
    # 0 for lat and lon until it has located the aircraft. aircraft.json leaves
    # lat and lon out instead.
    if "validposition" in row:
        return row["validposition"] == 1
    place = row.get("lon"), row.get("lat")
    return place != (None, None) and place != (0, 0)


def _read_capture(source):
    tracks = {}
    names = {}
    counts = dict(no_position=0, no_altitude=0, invalid=0)
    for row in observations(source):
        address = row.get("hex") if isinstance(row, dict) else None
        if not (isinstance(address, str) and re.fullmatch(r"~?[0-9a-fA-F]{6}", address)):
            counts["invalid"] += 1
            continue
        if not _has_position(row):
            counts["no_position"] += 1
            continue
        # A position on the ground or with no altitude number is drawn at 0 ft.
        altitudes = [row[key] for key in _ALTITUDE_FIELDS if type(row.get(key)) in (float, int)]
        coords = row.get("lon"), row.get("lat"), altitudes[0] if altitudes else 0
        if not (all(_finite_number(v) for v in coords)
                and abs(coords[0]) <= 180 and abs(coords[1]) <= 90
                and math.ulp(coords[2]) <= 1):  # preserve at least whole-foot resolution
            counts["invalid"] += 1
            continue
        if not altitudes:
            counts["no_altitude"] += 1
        address = address.lower()
        tracks.setdefault(address, []).append(coords)
        name = _callsign(row)
        if name:
            names.setdefault(address, set()).add(name)
    if not tracks:
        raise ValueError(f"{source} has no valid record with an aircraft address and a position")
    return tracks, names, counts


def read_tracks(source):
    """Return the tracks and the counts of records left out or drawn at 0 ft."""
    tracks, _, counts = _read_capture(source)
    return tracks, counts


def _selected(names, mode):
    if mode == "all":
        return True
    if mode == "present":
        return bool(names)
    if mode == "letter":
        return any(name[0].isalpha() for name in names)
    raise ValueError("Choose all, present or letter for callsign filtering")


def _segments(points):
    """Break a line that would span the plot across the 180-degree meridian."""
    start = 0
    for index in range(1, len(points)):
        if abs(points[index][0] - points[index - 1][0]) > 180:
            yield points[start:index]
            start = index
    yield points[start:]


def plot(source, output, *, max_altitude=None, labels=False,
         callsigns="all", callsign_labels=False, list_callsigns=False, ground=False):
    if output.suffix.lower() != ".png":
        raise ValueError("Choose a new .png file")
    if max_altitude is not None and not _finite_number(max_altitude):
        raise ValueError("The altitude limit must be finite")
    if labels and callsign_labels:
        raise ValueError("Choose one label type")
    tracks, names, counts = _read_capture(source)
    visible = set()
    lowest = 0
    figure = Figure(figsize=(10, 7), layout="constrained")
    axes = figure.add_subplot(projection="3d")
    count = 0
    for address, points in tracks.items():
        if max_altitude is not None and min(p[2] for p in points) > max_altitude:
            continue
        identifiers = names.get(address, set())
        if not _selected(identifiers, callsigns):
            continue
        visible.update(identifiers)
        lowest = min(lowest, min(p[2] for p in points))
        color = None
        for segment in _segments(points):
            line, = axes.plot(*zip(*segment), marker=".", markersize=4, color=color)
            color = line.get_color()
        if labels:
            axes.text(*points[0], address)
        elif callsign_labels and len(identifiers) == 1:
            axes.text(*points[0], next(iter(identifiers)))
        count += 1
    if not count:
        raise ValueError("No tracks match the selected filters")
    if ground:
        axes.set_zlim(bottom=lowest, top=max(1, axes.get_zlim()[1]))
    axes.set(xlabel="Longitude (degrees)", ylabel="Latitude (degrees)",
             zlabel="Altitude (ft)", title=f"ADS-B tracks ({count})")
    image = BytesIO()
    FigureCanvasAgg(figure).print_png(image)
    with output.open("xb") as stream:
        stream.write(image.getbuffer())
    if list_callsigns and visible:
        print(*sorted(visible), sep="\n")
    return count, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="local JSON or JSON Lines file")
    parser.add_argument("output", type=Path, help="new PNG file")
    parser.add_argument("--max-altitude", type=float, help="include whole tracks reaching this height or lower (ft)")
    label_group = parser.add_mutually_exclusive_group()
    label_group.add_argument("--labels", action="store_true", help="show aircraft hex addresses")
    label_group.add_argument("--callsign-labels", action="store_true",
                             help="label only tracks reporting one consistent callsign")
    parser.add_argument("--callsigns", choices=("all", "present", "letter"), default="all",
                        help="select complete tracks by reported callsign")
    parser.add_argument("--list-callsigns", action="store_true",
                        help="print unique callsigns from plotted tracks to standard output")
    parser.add_argument("--ground", action="store_true",
                        help="include zero altitude without hiding negative readings")
    args = parser.parse_args()
    try:
        count, counts = plot(**vars(args))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
    print(f"Saved {args.output}. Tracks: {count}. "
          f"Records without a position: {counts['no_position']}. "
          f"Positions without an altitude, drawn at 0 ft: {counts['no_altitude']}. "
          f"Invalid records: {counts['invalid']}.",
          file=sys.stderr if args.list_callsigns else sys.stdout)


if __name__ == "__main__":
    main()
