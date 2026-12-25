# ADS-B flight paths

[plot_flightpaths.py](plot_flightpaths.py) plots aircraft positions from a local JSON file. It reads the input once and writes a static three-dimensional plot to a new PNG. Choose a fresh name for each plot. No receiver, network connection or display is needed.

## Plot a capture

Use Python 3.10 or later with Matplotlib. From this folder, run

```sh
python -m pip install "matplotlib>=3.8"
python plot_flightpaths.py observations.json tracks.png
```

Save the following synthetic example as `observations.json`. Each snapshot has an `aircraft` list.

```json
[
  {"aircraft": [{"hex": "abc123", "flight": "TEST42", "lat": 0, "lon": 0, "altitude": 0}]},
  {"aircraft": [{"hex": "abc123", "flight": "TEST42", "lat": 1, "lon": -2, "alt_baro": 300}]}
]
```

The plotter accepts an individual position, a snapshot, or an array of either. For JSON Lines, put one complete document on each line. Separate multiline snapshots need an enclosing array and commas. Malformed JSON or an `aircraft` field that is not a list stops the plot.

Each position needs a six-digit hexadecimal aircraft address (optionally prefixed with `~`), numeric latitude and longitude in degrees, and numeric altitude in feet. Supply `altitude` or, if that field is absent, `alt_baro`. Zero is valid. The plotter skips and counts incomplete positions, out-of-range coordinates, nonfinite numbers and nonnumeric heights such as `"ground"`. It also skips extreme altitudes too large to plot with whole-foot precision.

## Read the plot

Use one continuous observation per file. The plot connects positions in **file order** by aircraft address. It ignores timestamps and position age, so repeated or stale positions stay in the plot and separate flights can be joined. Longitude changes greater than 180° start a new line in the same color to avoid drawing across the map at the antimeridian. The horizontal axes show degrees, so distances on the plot depend on latitude.

- `--max-altitude 5000` shows the whole track of each aircraft that reaches 5,000 feet or lower.
- `--labels` adds aircraft addresses. Labels are off by default. A plot still reveals the locations of the observations.
- `--ground` includes zero on the altitude axis and preserves below-zero observations.

## Select identified tracks

```sh
python plot_flightpaths.py observations.json selected.png --callsigns letter --callsign-labels --list-callsigns
```

This example plots one synthetic track and prints `TEST42`. Only enable labels and printed identifiers when the output can stay private.

- `--callsigns present` keeps an entire track if a valid position reports a callsign. `--callsigns letter` requires at least one beginning with a letter. The default `all` includes unidentified tracks. The callsign and altitude tests can be satisfied by different positions in one track.
- `--callsign-labels` displays the callsign when there is exactly one distinct value for the address. If the value changes, the track stays unlabeled. Use `--labels` separately to show addresses.
- `--list-callsigns` prints one sorted, unique callsign per line after the plot is saved. The status message goes to standard error. This includes all valid identifiers seen on the selected tracks. The program never creates a separate identifier log.

The optional `flight` field accepts one to eight ASCII letters or digits after trimming. Case and surrounding whitespace are ignored. Use a continuous capture. Neither a callsign nor an aircraft address alone reliably separates individual flights.

## Check the installation

Run `python -m unittest discover -s .` in this folder. Tests use synthetic input. No receiver configuration or saved aircraft data is included.
