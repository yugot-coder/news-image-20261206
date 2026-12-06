# news-image-20261206 — "THE WORLD TODAY"

A one-page broadsheet poster summing up the world news of
**Sunday 6 December 2026**, drawn with the Python standard library
only.

## The image

- **Hero — Bitcoin's crash deepens:** from $59,700 on 2 Dec to about
  $43,200 early Sunday, with a Saturday low of $40,907 (lowest since
  January 2024). Trigger: the 2 Dec US warning that AI advances
  threaten encryption, confirmed on Saturday by OpenAI and Anthropic;
  $3.9bn of leveraged bets liquidated in a day. (Finnhub, 6 Dec;
  CNBC, 5 Dec; CoinGlass)
- **Fort Hood:** Nidal Hasan executed by a 14-soldier firing squad —
  the first US military firing squad since WWII. (AP, 5 Dec)
- **China:** truck tyre fire in the Jikeng Tunnel, Ningde, kills 26.
  (CCTV, 5 Dec)
- **Pakistan:** militants storm the Reko Diq mine; 8 killed, staff
  held. (Reuters, 5 Dec)
- **Abu Dhabi:** Isack Hadjar takes his first F1 pole for the season
  finale at Yas Marina today. (Motorsport.com, 5 Dec)
- **Washington:** Trump names Mike Waltz White House press secretary
  from 1 January. (AP, 5 Dec)
- **Courts:** ex-Trump adviser John Bolton jailed six months for
  mishandling classified material. (AP, 5 Dec)
- **Also today:** Nvidia delays its 10-Q; China tests a satellite
  missile interception (Reuters); Saudi coalition strikes Houthi
  sites; Trump Media pays a $25m bitcoin margin call.

## How it is built

`draw.py` renders `entry.png` (1024x1024, under 1 MiB) with stdlib
only: it parses DejaVu TrueType fonts itself (cmap format 4, glyf
outlines), rasterises glyphs with 4x supersampling, draws the page
on an RGB canvas and writes the PNG with `zlib` — no Pillow, no
network, no timestamps, so the output is deterministic.

`main.py` is the grader entrypoint (stdlib only). It copies
`entry.png` to `/output/entry.png` after hard validation: PNG magic,
size ≤ 1 MiB, IHDR ≤ 1024x1024, every chunk CRC-checked through
IEND, and a sha256 match on the copy.

## Verify

```sh
python3 draw.py                 # writes entry.png
python3 -P -s main.py           # run 1 (clean interpreter)
python3 -P -s main.py           # run 2; outputs must be byte-identical
```

## License

MIT — see LICENSE.
