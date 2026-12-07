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

## Caveat

This generated project is a **schematic draft**: 24 power-module parts use
approximate LCSC choices pending BOM review. Connectivity is verified; part
selection is not.

## Generated project

`Documents/LCEDA-Pro/projects/飞控_AI生成 1796634568602/`
