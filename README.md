# Hindu festival calendar: dates and stories

Open data behind a free, ad-free festival app for iOS and Android. Corrections are welcome.

| Folder | What is in it |
| --- | --- |
| `data/dates/` | Festival dates for 2027 and 2028, for 76 cities, and the start of every tithi in UTC |
| `data/festivals/` | Name, story and customs of 27 festivals in English and Hindi |
| `data/cities.csv` | The cities and their coordinates |
| `tools/calculate.py` | The program that calculates the dates |

## Why the date can differ between cities

A tithi, the lunar day, begins at the same moment everywhere. The local clock shows a different hour at that moment, and sometimes a different day. Diwali 2027 is on 29 October in India and on 28 October in London.

Cities in India share one date, as in the published national calendars.

## How far this has been checked

- The dates for India are compared with published calendars in `tests/reference.json`.
- Dates outside India are calculated and have not yet been compared one by one.
- Stories marked `"reviewed": false` have not yet been read by a knowledgeable second person.
- Traditions differ. Where two dates are common, `data/dates/notes.json` says so.

## Run it

    pip install ephem
    python3 tools/calculate.py 2027 2028
    python3 -m unittest discover tests

To help, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Data and texts: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Code in `tools/` and `tests/`: MIT.
