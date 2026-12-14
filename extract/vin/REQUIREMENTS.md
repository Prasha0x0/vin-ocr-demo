# Requirements: VIN / HIN / serial plate reading (task 1, phase 1)

Built from the author's draft and the project's specification. Example photos are named by file (in `data/vin/web/` unless a folder is
given); inspection photos are customer data and are named only by category. Format and check rules
were checked against the primary texts in the Sources section on 2026-12-14. What could not be
checked is said in the table.

## 1. Kinds of identifier, format and check

| Kind (`kind` in the truth file) | Length | Format | Check | Examples |
|---|---|---|---|---|
| VIN, 1981 and later (`vin`) | 17 | 1-3 world manufacturer identifier (WMI, ISO 3780); 4-8 vehicle descriptor; 9 check digit; 10 model year; 11 plant; 12-17 serial. Letters I, O and Q never occur (49 CFR 565.13(g), ISO 3779 4.5). Position 10 is never U, Z or 0 (49 CFR 565.15(d) Table VII; the year code also skips I, O and Q). The year code repeats every 30 years: 1980 `A` to 2000 `Y`, 2001-2009 `1`-`9`, 2010 `A` to 2030 `Y`, 2031-2039 `1`-`9`. A maker of fewer than 1,000 vehicles of a type a year (US rule; ISO 3779 says 500) has `9` in position 3 and the rest of its code in 12-14. The last 5 characters are digits for cars and light trucks (GVWR up to 4,536 kg) and the last 4 for other vehicles (US); ISO 3779 requires the last 4 only. Checked 2026-12-14: [49 CFR 565.12, 565.13, 565.15](https://www.ecfr.gov/current/title-49/part-565), [ISO 3779:2009 preview](https://preview.sist.si/sist-preview/52200/7d8a69aee84c4ad28231053f49f4966e/ISO-3779-2009.pdf) | Check digit in position 9 (below) is mandatory for vehicles made for the US market (565.13(c)), except vehicles imported under 49 CFR 591.5(f) (565.2). China requires it too (GB 16735-2019, 4.3.3). ISO 3779 does not require it: position 9 is part of the maker's descriptor. Other countries and makers (Canada, Mexico, Korea, Honda Indonesia `MH1`) not checked: treat a non-check 9th character as normal | `image_1440_jpg.rf.*` (sticker), `D-*-No-Rangka-_jpg.rf.*` (stamped frame), inspection category "VIN or HIN Plate" |
| Trailer VIN (`vin`) | 17 | As a VIN. Trailers (including kits and incomplete trailers) are in the scope of 49 CFR 565.2. A trailer maker of fewer than 1,000 trailers a year has `9` in position 3. Checked 2026-12-14: [49 CFR 565.2, 565.12, 565.15](https://www.ecfr.gov/current/title-49/part-565) | Check digit in position 9, as for any US VIN (565.13(c)) | inspection category "Trailer VIN" |
| VIN before 1981, chassis number (`serial`; the author's `chassis_short`) | varies (5 to 13 is common, from secondary sources) | Each maker's own. NHTSA: VINs before 1981 had no standard format and vPIC does not decode them ([vPIC Analytical User's Manual, 2023](https://crashstats.nhtsa.dot.gov/Api/Public/Publication/813697), checked 2026-12-14) | None | `vin_plate_001.jpg`, `vin_plate_031.jpg` |
| HIN, boat (`hin`) | 12 | Current format (optional from 1984-01-01, required from 1984-08-01): 1-3 manufacturer identification code (MIC, assigned by the US Coast Guard; all letters today, but a few older codes have digits, for example `4WN`, `MB2`); 4-8 hull serial (letters and digits, not I, O, Q); 9 month of certification or manufacture, `A` January to `L` December; 10 last digit of that year; 11-12 last two digits of the model year. Two older formats (1972-11-01 to 1984-07-31) are still valid on old boats: "straight year" = MIC, 5 serial, 9-10 month as two digits `01`-`12`, 11-12 year; "model year" = MIC, 5 serial, 9 the letter `M`, 10-11 model year, 12 month letter with `A` August to `L` July. A state-assigned HIN has a MIC of the state code plus `Z`. Checked 2026-12-14: [33 CFR 181.25](https://www.ecfr.gov/current/title-33/chapter-I/subchapter-S/part-181/subpart-C/section-181.25), [USCG CG-BSX-23 Policy Letter 23-02](https://safeafloat.com/wp-content/uploads/2023/09/BSX-23-Policy-23-02-Compliance-Guidance-for-Hull-Identification-Numbers.pdf) | None | `hin_wsf_*.jpg`, `hin_commons_loctudy.jpg`, `vin_plate_011.jpg` |
| HIN with a country prefix | 12 + `US-` (or `FR-`, ...) | The same 12 characters after a 2-letter country code and a dash. The prefix is not part of the HIN: the truth holds the 12 characters. `US-` is the only prefix in the rules (33 CFR 181.27); other codes (`IT`, `CN`, `CA`) are not regulated and are extra text. Checked 2026-12-14: [33 CFR 181.27](https://www.ecfr.gov/current/title-33/chapter-I/subchapter-S/part-181/subpart-C/section-181.27), Policy Letter 23-02 | None | `hin_wsf_4C6A2640.jpg` |
| Engine serial (`serial`) | varies (often 6-14) | Each engine maker's own, often a model code then a number | None | `engine_plate_*.jpg`, `D*NO_20MESIN*` (stamped), inspection category "Engine Serial Number" |
| Equipment serial or PIN (`serial`) | varies; heavy equipment PIN 17 | Each maker's own; earth-moving machinery uses a 17-character product identification number (ISO 10261:2021): 1-3 world manufacturer code, 4-8 machine descriptor, 9 check letter, 10-17 machine indicator (positions 14-17 digits). All letters A-Z and digits are allowed, including I, O and Q. Checked 2026-12-14: [ISO 10261:2021 sample](https://cdn.standards.iteh.ai/samples/82369/448ad4efd77c45f18c32d204640cd293/ISO-10261-2021.pdf) | Position 9 is a letter. It is calculated by a formula that the standard's website manager gives to each maker (not public), or is a fixed letter for models under 100 units a year. We cannot check it: a PIN has no usable check. Other equipment serials: usually none | `equipment_plate_*.jpg`, inspection category "ID Plate / Serial Number" |
| No identifier (empty `text`) | - | The photo shows no identifier (shelving, buildings) | - | inspection categories "Shelving", a street address |

**VIN check digit (49 CFR 565.15).** Each character becomes a number: digits keep their value;
A-H = 1-8, J-N = 1-5, P = 7, R = 9, S-Z = 2-9. Multiply by the weights
`8 7 6 5 4 3 2 10 0 9 8 7 6 5 4 3 2`, add, and divide by 11. The remainder is the check digit
(10 is written `X`). A check digit that passes is proof only where it is mandatory: on a misread
it passes by chance 1 time in 11. A 9th character that is a letter other than X means "no check
digit used", not a misread. (Checked 2026-12-14 against [49 CFR 565.15(c)](https://www.ecfr.gov/current/title-49/part-565/section-565.15): the table, the weights and the sample VIN `1G4AH59H?5G118341` that gives 4 all match; the 8th weight is 10 and the 9th is 0.)

## 2. Where identifiers sit

| Location | Identifier | Typical form | Examples |
|---|---|---|---|
| Dashboard, under the windscreen | VIN | small metal plate, stamped or printed | `vin_plate_*` |
| Door jamb or B-pillar | VIN | printed sticker, often with a bar code and other numbers (paint, weights) | `image_*_jpg.rf.*` |
| Engine block | engine serial | stamped into metal | `D*NO_20MESIN*` |
| Frame rail or steering head | VIN (frame number) | stamped into metal, often rusty or painted | `D-*-No-Rangka-*` |
| Trailer tongue or frame | trailer VIN | riveted metal plate or sticker | inspection "Trailer VIN" |
| Boat transom, starboard side, near the top | HIN | moulded, stamped or embossed plate | `hin_*` |
| Equipment frame | serial or PIN | riveted metal ID plate with several fields | `equipment_plate_*`, inspection "ID Plate / Serial Number" |
| Paper document | VIN, HIN | printed text | none in the set yet |

## 3. Circumstances

Levels: **must** (common; failing makes the service useless), **should** (attempted; misses are
reported), **retake** (may answer `retake` or `review`, never a confident wrong answer).

| Type | Circumstance | Level | Reason |
|---|---|---|---|
| surface | printed sticker or plate | must | the clearest case |
| surface | paper document | must | clear print |
| surface | embossed or stamped metal | should | same colour as the metal; only shadows show the characters |
| lighting | glare, shadow | should | common on metal plates |
| lighting | low light | retake | the inspector can take the photo again |
| condition | dust, rust, paint over the plate | retake | characters may be truly lost |
| geometry | turned 90, 180 or 270 degrees | must | phone photos are often sideways |
| geometry | tilted, perspective skew | should | common in tight spaces |
| size | small text in a wide photo | should | needs reading at full resolution |
| quality | motion blur, low resolution | retake | the inspector can retake |
| candidates | several numbers in one photo (emission label VIN beside the plate VIN, engine and chassis numbers on one plate) | must | pick the vehicle identifier, or `review` |
| colour | black on silver, white on black | must | the most common plates |
| colour | gold on black, red on white | should | less common |
| content | no identifier in the photo | must | no confident answer |

## 4. Pass/fail definition

Per photo, on the first answer (the same rules as `tools/scoreboard.py` and `extract/vin/evaluate.py`):

| Outcome | Rule |
|---|---|
| exact (pass) | the answer, capitals and digits only, equals the truth. For a photo with no identifier or an unreadable label (`confidence=unreadable`, or a `?` in the truth): no confident answer |
| within one edit | Levenshtein distance at most 1: a person can fix it from the photo |
| confidently wrong (the worst failure) | status `ok` with an answer that is not exact |
| retake | status `retake` or `review`, or no answer |

Accuracy is reported on the frozen test split only, for inspection and web photos separately and
per circumstance (`data/vin/tags.csv`). `ok` is given only with proof: a valid check digit where
it is mandatory, or a label plus a high score, never for a serial alone.

## 5. CPU budget and constraints

1. CPU only; no GPU and no paid vision API in the main path.
2. Container Lambda: image under 10 GB, peak RAM under 3 GB, one photo under 5 s warm at 3,008 MB.
3. Models baked into the image; no downloads at run time (proved by a run with no network).
4. Deterministic and stateless: the same photo gives the same answer.
5. Every answer has `text`, `confidence`, `status` (`ok`, `retake`, `review`) and `reason`, plus
   `vin`, `kind`, `candidates`, `checksum_ok` and `orientation`.
6. A wrong answer is worse than "unsure": measure the confidently-wrong rate.
7. This project's further targets (`config/acceptance.json`): the same limits at 256 MB or less
   (0.145 vCPU: about 0.7 CPU-seconds for the slowest photo), working at 128 MB (0.072 vCPU:
   slowest photo under 29 s, init under 10 s), and p95 and cost at most half of the best baseline.
   So extra passes (turning, contrast) run only when the first pass gives no proof, and only on
   the boxes that need them.
8. Requests above 6 MB do not reach a Lambda: the client sends photos at most 1,600 px (JPEG 0.88),
   as the bench page does. Six inspection photos are HEIC; the client converts them.

## Sources

- 49 CFR Part 565, Vehicle Identification Number requirements (eCFR):
  https://www.ecfr.gov/current/title-49/subtitle-B/chapter-V/part-565
- NHTSA VIN decoder and manufacturer information: https://vpic.nhtsa.dot.gov/
- 33 CFR Part 181 Subpart C, Hull Identification Numbers (eCFR):
  https://www.ecfr.gov/current/title-33/chapter-I/subchapter-S/part-181/subpart-C
- US Coast Guard, Hull Identification Number: https://uscgboating.org/
- ISO 3779 (VIN content and structure), ISO 3780 (WMI), ISO 10261 (earth-moving machinery PIN):
  standards, not freely readable; facts above taken from the free previews: ISO 3779:2009
  (https://preview.sist.si/sist-preview/52200/7d8a69aee84c4ad28231053f49f4966e/ISO-3779-2009.pdf)
  and ISO 10261:2021 (the iTeh sample). ISO 3780 was not read.
- 49 CFR 565.25, Table XIII (subpart C, model years 1980-2009): year codes 1980-2009.
- US Coast Guard CG-BSX-23 Policy Letter 23-02 (HIN formats, MIC, country codes), 2023-08-22:
  https://safeafloat.com/wp-content/uploads/2023/09/BSX-23-Policy-23-02-Compliance-Guidance-for-Hull-Identification-Numbers.pdf
- NHTSA vPIC Analytical User's Manual, 2023 (no standard VIN before 1981):
  https://crashstats.nhtsa.dot.gov/Api/Public/Publication/813697
- GB 16735-2019 (China VIN, check digit at position 9):
  https://www.gb-gbt.com/PDF/Chinese.aspx/GB16735-2019
- Checked on 2026-12-14.
