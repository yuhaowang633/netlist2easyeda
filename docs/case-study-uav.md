# Case Study · 127-component UAV flight controller

`#嘉立创EDA AI生态热身赛`

This is a real stress test of Netlist2EasyEDA, not a toy example.

## Target

A custom STM32H743VIT6 flight controller (550mm quadcopter, PX4, 6S) with
127 schematic components across six functional modules:

| Page | Module | Contents |
|---|---|---|
| P1 | 01_power | battery input, INA226, TPS5450 5V, TLV62569 3.3V, load switches, USB-C |
| P2 | 02_mcu | STM32H743VIT6, crystals, reset, BOOT0, SWD, decoupling |
| P3 | 03_sensors | dual IMU (ICM-42688-P / ICM-45686), BMP388, pull-ups |
| P4 | 04_osd_video | AT7456E, 27MHz crystal, video chain, camera/VTX connectors |
| P5 | 05_storage_io | microSD, GPS/ELRS/flow/lidar/telemetry/spare UART connectors |
| P6 | 06_gpio_aux | buzzer, LEDs, safety switch, motor series resistors |

## Result (lceda-pro 4.1.126, half-offline)

```json
{
  "ok": true,
  "components": 127,
  "wires": 441,
  "nets_expected": 106,
  "nets_actual": 106,
  "problems": [],
  "pin_failures": []
}
```

- 6 pages in one project; same-name net labels connect across pages.
- Exported Protel2 netlist matches the source netlist exactly: 0 missing
  pins, 0 extra pins, 0 unexpected nets.
- Full run: ~83 seconds.

## Engineering issues this case exposed and fixed

1. **Library symbols are not consistent with datasheet pin names.**
   STM32H743 pins are named `VDD`/`VSS` on multiple pins (not `VDD1..VDD5`);
   INA226 uses `VS+`/`VIN+`/`VIN-`; ICM-42688 uses composite names such as
   `AP_SCL/AP_SCLK`; USB-C and microSD use alphanumeric pin numbers
   (`A1B12`, `CD`). The matcher now resolves by pin number → exact name →
   sign-aware fuzzy matching, with explicit per-part aliases.
2. **Semiconductor part numbers were mis-normalized as resistor values**
   (`S8050` → `S8050Ω`), silently falling back to a 10k resistor. Fixed with
   a direct LCSC table for diodes/LEDs/transistors/headers.
3. **Source writes do not snap or merge.** Component spacing too small could
   make stubs of adjacent components coincide; the generator now uses a
   700×500 grid per page.
4. **Netlist export needs two barriers.** Wait for `waitForPersistReady`
   and `waitForAllDocsConsistent` before exporting; otherwise the netlist is
   empty or stale.
5. **Protel2 pin numbers may be alphanumeric.** The diff parser accepts
   `A1B12`, `CD`, etc., not just digits.

## Reproduce

```bash
# requires lceda-pro >= 4.1.83 on PATH, editor/runtime available
python gen_board_project.py
```

The generator lives in the board project workspace, not in this repository's
minimal examples, because it depends on the board's private netlist model.
The important reusable lessons are implemented in `n2e.py` and documented
here.

## BOM / LCSC review (2026-12-07)

The first generated project used 24 approximate part numbers. Every draft code
was then resolved with `lib_Device.getByLcscIds` against the editor library
and the generator's part tables were corrected. The regenerated project still
exports 106/106 nets with 0 differences.

Real defects the review caught:

1. **Safety-switch connector was the wrong size.** `J10` mapped to
   `C54950602`, which is a 2.54 mm **4-pin** header; the netlist has a 2-pin
   switch. Replaced with `C189893` (SM02B-GHS-TB, JST GH 1.25 2P), the same
   connector family as J1–J12.
2. **Blue and red LEDs shared one code.** Both used the red part
   `C965799`; blue now uses `C965807`.
3. Ten capacitors, three inductors, three diodes and the buzzer had been
   falling back to placeholder codes or wrong values (e.g. 10 µF 1206 mapped
   to `C5137565`, a 0603 part). All resolved to package-correct parts:
   `C13585` 10 µF 1206 25 V, `C89632` 10 µF 1206 50 V, `C15850` 10 µF 0805,
   `C12891` 22 µF 1206, `C163508` 1 nF, `C43314` 100 µF radial,
   `C9900004272` 470 µF 35 V SMD, `C149584` 10 µH, `C9900026809` 2.2 µH,
   `C88976` 600 Ω ferrite, `C2090379` 0.5 mΩ 2512, `C511853` SS54,
   `C5119706` SS34, `C7544821` 5 V buzzer.

Remaining caveats are footprint-level, not connectivity-level: the 470 µF
bulk capacitor is now an SMD electrolytic (was radial RAD8), and the 10 µH
inductor's current rating must be confirmed ≥5 A against its datasheet.

## Layout pass (2026-12-07)

The first project placed parts on a fixed 700×500 grid. On an A4 sheet that
made the drawing ~70 inches tall: at 9 % zoom the components collapsed into
a line of dots outside the title-block frame. The generator now lays out
each page from real symbol geometry:

1. Read `lib_Symbol.getGeometry` for every device: `fullBBox` plus pin sides.
2. Shelf-pack each page: reserved width = bbox + 2×(stub + longest net-label
   text), with extra vertical room for parts that have top/bottom pins
   (their labels render vertically).
3. Export each page to PNG (`sch_ManufactureData.getPngFile`) and inspect.

Two API findings came out of this pass:

- **`modifySchematicPageTitleBlock` with the `Size` key is a silent no-op in
  the offline/headless path.** The page frame is actually a title-block
  device (`Drawing-Symbol_A4`); the reliable way to change paper size is to
  remove that component and add `Drawing-Symbol_A3` (or A2) at (0, 0), then
  hide the auto-assigned designator with `updateAttribute`.
- Frame components are not listed by the Source API, but their primitive ids
  are in the synced `.esch2` source; the generator parses them from disk after
  `waitForPersistReady` and performs the swap in a second `invoke`.

Result: every page's components and labels sit inside its frame — five A3
sheets and the MCU page (P2) promoted to A2 because its top/bottom pin
labels need the extra vertical room — and the netlist diff stays at 106/106
after the relayout (coordinates only; no component or net changed). Only
cosmetic gap: the A3/A2 frame symbols leave the title block's “Size” cell
blank.

## Caveat

The regenerated project is a connectivity-verified schematic with reviewed
part numbers. The 8 entries still listed as "draft" by the generator are a
heuristic flag for codes not in the curated table (all `C99…`/8-digit codes,
each individually verified present in the library) — not unverified parts.

## Generated project

`Documents/LCEDA-Pro/projects/飞控_AI生成 1796638717674/`
