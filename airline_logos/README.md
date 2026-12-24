# Worldwide airline logo library

The bot bundles **3,990 validated PNG logo files** and **3,089 named airline
records**, so worldwide logo lookup does not depend on a third-party logo API at
runtime. Two invisible source images were rejected during the build.

`airline_logos.py` resolves all of the following:

- Full and short names: `Air Astana`, `Air Cairo`, `SWISS`, `THAI`, `FlyArystan`.
- IATA and ICAO codes: `KC` / `KZR`, `SM` / `MSC`.
- Flight-number prefixes: `KC123`, `KZR-123`, `SM456`, `MSC 456`.
- Diacritics and punctuation variants: for example, `Aeromexico` and
  `Aeroméxico`.

An explicit recognized airline name takes priority over the flight-code
fallback. Ambiguous shortened names are not guessed. Existing Uzbekistan
Airways, Centrum Air and Fly Khiva files in the repository root retain priority;
`airastana.png` and `aircairo.png` are also dedicated local overrides.

## Files

- `catalog.json`: merged names, aliases, callsigns and IATA/ICAO mappings.
- `manifest.json`: source and pinned revision for every generated PNG.
- `AAA.png` ...: one best available light-background logo per ICAO designator.
- `NOTICE.md`: catalog license notices and logo trademark disclaimer.

## Rebuilding

The application never runs the builder. To refresh the library, maintainers can
use `scripts/build_airline_logos.py` with these pinned inputs:

1. `Jxck-S/airline-logos` at
   `e0b218991caef4832e0db911136173e8eead942a` (Avcodes, FR24, RadarBox and
   FlightAware fallback images, in that priority order).
2. `soaring-symbols/soaring-symbols` at
   `7e38683048e27fc73751cd669cf1b83b512008fc` (preferred current SVG wordmarks
   and curated catalog data).
3. `aviation-codes` npm package `0.1.0`, exporting all ICAO records to a JSON
   array with its Node.js API.
4. `imgmongelli/airlines-logos-dataset` `airlines.json` at
   `7b001fb8d5d0a2f875d57b2b5a8a8056b2fbc63a`.

Then run:

```bash
python scripts/build_airline_logos.py \
  --jxck-dir /path/to/airline-logos \
  --soaring-dir /path/to/soaring-symbols \
  --aviation-json /path/to/aviation-airlines.json \
  --fleet-json /path/to/airlines-logos.json
```

Soaring SVGs are rasterized at high resolution with PyMuPDF. Oversized raster
logos are downscaled with their aspect ratio preserved and saved as lossless
PNG; blank/white-on-white candidates automatically fall through to the next
source.
