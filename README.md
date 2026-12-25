# ADS-B flight paths

[plot_flightpaths.py](plot_flightpaths.py) plots aircraft positions recorded from a dump1090 ADS-B receiver. It reads one file of JSON records and writes a three-dimensional plot of longitude, latitude and altitude to a new PNG file. It does not connect to a receiver or to the network.

## Install

Use Python 3.12 or later. From this folder, run

```sh
python -m pip install -r requirements.txt
```

## Plot a capture

```sh
python plot_flightpaths.py capture.json tracks.png
```

The output name must end in `.png`. The program does not overwrite an existing file. When it is done it prints one line:

```
Saved tracks.png. Tracks: 1. Records without a position: 1. Positions without an altitude, drawn at 0 ft: 0. Invalid records: 0.
```

## Input layouts

The program reads two dump1090 layouts. All values in the examples are made up. Either example, saved as `capture.json`, gives the line above.

### data.json

Older dump1090 versions serve `data.json`. It is an array of aircraft records.

```json
[
{"hex":"abc123", "squawk":"1200", "flight":"TEST42  ", "lat":10.000000, "lon":20.000000, "validposition":1, "altitude":30000,  "vert_rate":0,"track":90, "validtrack":1,"speed":250, "messages":10, "seen":0},
{"hex":"def456", "squawk":"0000", "flight":"", "lat":0.000000, "lon":0.000000, "validposition":0, "altitude":5000,  "vert_rate":0,"track":0, "validtrack":0,"speed":0, "messages":3, "seen":1}
]
```

The second record has `validposition` 0 and 0 for `lat` and `lon`. It has no position.

### aircraft.json

dump1090-fa writes `aircraft.json`. It is an object with the time `now` and an `aircraft` list. A record leaves out the fields that dump1090-fa has no data for. The dump1090-fa file [README-json.md](https://github.com/flightaware/dump1090/blob/master/README-json.md) describes the fields.

```json
{ "now" : 1700000000.0,
  "messages" : 1000,
  "aircraft" : [
    {"hex":"abc123","flight":"TEST42  ","alt_baro":30000,"alt_geom":30500,"lat":10.000000,"lon":20.000000,"seen_pos":0.5,"messages":10,"seen":0.1},
    {"hex":"def456","alt_baro":5000,"messages":3,"seen":1.0}
  ]
}
```

The second record has no `lat` and `lon`. It has no position.

### Several snapshots in one file

A snapshot holds at most one position for each aircraft. A track needs several snapshots. Put them in one file, one after another, in time order. The program reads every JSON value in the file to the end. This loop appends `aircraft.json` to `capture.json` about once a second. In place of `aircraft.json`, give the path of the file that dump1090-fa writes. Stop the loop with Ctrl+C.

```sh
while sleep 1; do cat aircraft.json >> capture.json; done
```

An array of snapshots, an array of records, a single record and JSON Lines are read too. Text that is not JSON stops the program with an error that gives the file, the line and the column. An `aircraft` field that is not a list stops the program too.

## Which records are plotted

A record needs an aircraft address and a position to be plotted.

- The address is `hex`: six hexadecimal digits, with `~` in front for an address that is not an ICAO address.
- The position is `lat` and `lon` in degrees. When the record has `validposition`, it has a position only if that field is 1. When it has no `validposition`, it has no position if `lat` and `lon` are both missing or both exactly 0.
- The altitude in feet is the first of `altitude`, `alt_baro` and `alt_geom` that holds a number. A position with no such number, for example with `"alt_baro": "ground"`, is drawn at 0 ft. It also counts as 0 ft for `--max-altitude`.

The line printed at the end counts three kinds of record.

- Records without a position are left out.
- Positions without an altitude are drawn at 0 ft.
- Invalid records are left out. A record is invalid when it has no usable `hex`, a latitude beyond 90 degrees, a longitude beyond 180 degrees, a `lat` or `lon` that is not a number, or an altitude too large to keep whole feet.

The program does not read `now`, `seen`, `seen_pos` or any other time field. A position that the receiver still lists is plotted again from each snapshot.

## Read the plot

Each aircraft address gives one track. Its positions are joined in file order. Two flights of the same aircraft in one file are joined into one track. A longitude step of more than 180 degrees starts a new line in the same color. Both horizontal axes are in degrees, so the east to west scale in distance depends on the latitude.

- `--max-altitude 5000` keeps the tracks that reach 5,000 ft or lower and plots each of them whole.
- `--ground` starts the altitude axis at 0 ft, or lower when a plotted track goes below 0 ft.
- `--labels` writes the aircraft address at the first position of each track.

## Select tracks by callsign

```sh
python plot_flightpaths.py capture.json selected.png --callsigns letter --callsign-labels --list-callsigns
```

With either example above this plots one track and prints `TEST42`.

- The callsign is the `flight` field without the spaces around it, in capital letters. It is used when it has one to eight ASCII letters or digits.
- `--callsigns present` keeps the tracks that have a callsign in at least one plotted record. `--callsigns letter` keeps the tracks that have a callsign starting with a letter. The default, `all`, keeps every track.
- `--callsign-labels` writes the callsign at the first position of each track that has exactly one callsign. It cannot be combined with `--labels`.
- `--list-callsigns` prints the callsigns of the plotted tracks, sorted, one on each line. The line with the counts then goes to standard error.

## Captures and plots stay out of the repository

This repository is public and holds no recorded data. A capture or a plot of real data shows roughly where the receiver is. `.gitignore` leaves out JSON and PNG files.

## Run the tests

```sh
python -m unittest discover -s .
```

The tests use made-up records. GitHub runs them on each push to `main` and on each pull request.
