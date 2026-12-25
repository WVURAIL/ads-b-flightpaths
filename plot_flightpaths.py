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


def observations(source):
    """Flatten records and snapshots, including arrays of snapshots in file order."""
    text = source.read_text(encoding="utf-8-sig")
    # Plot in double precision. Even very long integer literals decode to infinity
    # instead of aborting an otherwise valid capture at Python's integer digit limit.
    decoder = json.JSONDecoder(parse_int=float)
    try:
        documents = [decoder.decode(text)]
    except json.JSONDecodeError:
        documents = (decoder.decode(line) for line in text.splitlines() if line.strip())
    for doc in documents:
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


def _read_capture(source):
    tracks = {}
    names = {}
    skipped = 0
    for row in observations(source):
        if isinstance(row, dict):
            address = row.get("hex")
            coords = row.get("lon"), row.get("lat"), row.get("altitude", row.get("alt_baro"))
            if (isinstance(address, str) and re.fullmatch(r"~?[0-9a-fA-F]{6}", address)
                    and all(_finite_number(v) for v in coords)
                    and abs(coords[0]) <= 180 and abs(coords[1]) <= 90
                    and math.ulp(coords[2]) <= 1):  # preserve at least whole-foot resolution
                address = address.lower()
                tracks.setdefault(address, []).append(coords)
                name = _callsign(row)
                if name:
                    names.setdefault(address, set()).add(name)
                continue
        skipped += 1
    if not tracks:
        raise ValueError("No valid positions with aircraft address, longitude, latitude and altitude")
    return tracks, names, skipped


def read_tracks(source):
    """Return complete tracks and the number of unusable positions."""
    tracks, _, skipped = _read_capture(source)
    return tracks, skipped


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
    tracks, names, skipped = _read_capture(source)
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
    return count, skipped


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
        count, skipped = plot(**vars(args))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
    print(f"Saved {count} tracks to {args.output}. Skipped {skipped} invalid records.",
          file=sys.stderr if args.list_callsigns else sys.stdout)


if __name__ == "__main__":
    main()
