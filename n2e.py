#!/usr/bin/env python3
"""Netlist2EasyEDA — 从元件+网络清单生成嘉立创 EDA 专业版原理图，并回读网表校验。

流程：
  1. 读取 JSON 规格（元件、网络、位置）
  2. 启动 lceda-pro 无头会话
  3. 在编辑器中新建工程/原理图，按 LCSC 编号放置器件
  4. 读取每个器件的引脚几何，为每个网络引脚拉短线并贴网络标签
  5. 等待落盘，打开图页，导出 Protel2 网表
  6. 将实际网表与输入规格逐网络 diff，输出 PASS/FAIL 报告

用法：
  python n2e.py examples/01_series.json
  python n2e.py examples/01_series.json --keep   # 保留生成的 EDA 工程
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CLI = "lceda-pro"

DRIVER = r"""
const SPEC = __SPEC__;
const wait = ms => new Promise(r => eda.sys_Timer.setTimeoutTimer('n2e-wait-' + Math.random(), ms, r));
const out = { steps: [] };
await wait(4000);
const ts = Date.now();
const projectName = 'N2E ' + (SPEC.name || 'case') + ' ' + ts;

const projectUuid = await eda.dmt_Project.createProject(
  projectName, undefined, undefined, undefined,
  'Netlist2EasyEDA generated project: ' + (SPEC.name || 'case'));
if (!projectUuid) throw new Error('createProject failed');
await eda.dmt_Project.openProject(projectUuid);
await eda.dmt_Project.waitForReady(projectUuid).catch(() => false);
await eda.dmt_Project.getCurrentProjectInfo().catch(() => null);
await wait(3000);

const schUuid = await eda.dmt_Schematic.createSchematic();
if (!schUuid) throw new Error('createSchematic failed');
await eda.dmt_Project.waitForReady().catch(() => false);
const info = await eda.dmt_Schematic.getSchematicInfo(schUuid);
const schematicName = info.name;
const pageName = info.page && info.page[0] ? info.page[0].name : 'P1';
const pageUuid = info.page && info.page[0] ? info.page[0].uuid : undefined;
out.projectUuid = projectUuid;
out.schematicName = schematicName;
out.pageName = pageName;

const comps = [];
let idx = 0;
for (const c of SPEC.components) {
  const dev = await eda.lib_Device.getByLcscIds(c.lcsc);
  if (!dev || !dev.symbol) throw new Error('LCSC not found: ' + c.lcsc);
  const x = c.x != null ? c.x : (idx % 4) * 60;
  const y = c.y != null ? c.y : -Math.floor(idx / 4) * 50;
  idx++;
  const res = await eda.sch_SourcePrimitiveComponent.add({
    projectId: projectUuid, schematicName, pageName,
    libraryUuid: dev.symbol.libraryUuid, name: dev.name,
    x, y, designator: c.ref,
  });
  if (!res || !res.ok) throw new Error('place failed ' + c.ref + ': ' + JSON.stringify(res));
  comps.push({ ref: c.ref, lcsc: c.lcsc, primitiveId: res.value.primitiveId });
}
await eda.sch_SourceDocument.waitForPersistReady({ projectId: projectUuid, timeoutMs: 60000 });

const pinMap = {};
for (const c of comps) {
  const g = await eda.sch_SourcePin.getGeometry({
    projectId: projectUuid, schematicName, pageName, primitiveId: c.primitiveId,
  });
  pinMap[c.ref] = (g && g.ok ? g.value : []).map(p => ({
    pinNumber: p.pinNumber, pinName: p.pinName, x: p.x, y: p.y, side: p.side,
  }));
}
out.pins = pinMap;

function findPin(ref, pin) {
  const list = pinMap[ref] || [];
  return list.find(p => String(p.pinNumber) === String(pin))
      || list.find(p => String(p.pinName) === String(pin));
}

const STUB = SPEC.stubLength != null ? SPEC.stubLength : 14;
const failures = [];
for (const net of SPEC.nets) {
  for (const sel of net.pins) {
    const parts = sel.split('.');
    const ref = parts[0];
    const pin = parts.slice(1).join('.');
    const p = findPin(ref, pin);
    if (!p) { failures.push({ net: net.name, pin: sel, error: 'pin not found' }); continue; }
    let ex = p.x, ey = p.y;
    if (p.side === 'left') ex = p.x - STUB;
    else if (p.side === 'right') ex = p.x + STUB;
    else if (p.side === 'top') ey = p.y + STUB;
    else if (p.side === 'bottom') ey = p.y - STUB;
    await eda.sch_SourcePrimitiveWire.add({
      projectId: projectUuid, schematicName, pageName,
      line: [[p.x, p.y], [ex, ey]], net: net.name,
    });
    await eda.sch_SourcePrimitiveAttribute.addNetLabel({
      projectId: projectUuid, schematicName, pageName,
      net: net.name, x: ex, y: ey,
    });
  }
}
out.failures = failures;
await eda.sch_SourceDocument.waitForPersistReady({ projectId: projectUuid, timeoutMs: 60000 });

const tabId = await eda.dmt_EditorControl.openDocument(pageUuid);
await eda.dmt_EditorControl.waitForDocumentReady(tabId, 60000);
await eda.sch_Document.waitForAllDocsConsistent({ timeoutMs: 60000 }).catch(() => false);
out.netlist = await eda.sch_Netlist.getNetlist('Protel2');
out.components = comps;
out.projectName = projectName;
return out;
"""


def run(cmd, timeout=180):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def parse_json_envelope(text):
    text = (text or "").strip()
    if not text:
        raise RuntimeError("empty CLI output")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        i, j = text.find("{"), text.rfind("}")
        if i >= 0 and j > i:
            return json.loads(text[i:j + 1])
        raise


def open_headless():
    p = run([CLI, "open", "--headless", "true"])
    env = parse_json_envelope(p.stdout)
    sid = (env.get("value") or {}).get("sessionId")
    if not sid:
        raise RuntimeError(f"open headless failed: {p.stdout or p.stderr}")
    return sid


def close_session(sid):
    run([CLI, "session", "close", sid], timeout=60)


def invoke(sid, code_file, timeout=300000):
    p = run([CLI, "invoke", "--session", sid, "--code-file", str(code_file),
             "--timeout", str(timeout)], timeout=timeout / 1000 + 30)
    env = parse_json_envelope(p.stdout)
    if not env.get("ok"):
        raise RuntimeError("invoke failed: " + json.dumps(env.get("error"), ensure_ascii=False))
    return env.get("value")


def parse_protel(text):
    """解析 Protel2 网表为 {net: set('R1-2')}。"""
    nets = {}
    lines = [ln.strip() for ln in (text or "").splitlines()]
    i = 0
    while i < len(lines):
        if lines[i] == "(":
            j = i + 1
            while j < len(lines) and not lines[j]:
                j += 1
            if j >= len(lines):
                break
            net = lines[j]
            pins = set()
            j += 1
            while j < len(lines) and lines[j] != ")":
                m = re.match(r"^(\S+)-(\d+)\b", lines[j])
                if m:
                    pins.add(f"{m.group(1)}-{m.group(2)}")
                j += 1
            nets[net] = pins
            i = j + 1
            continue
        i += 1
    return nets


def spec_to_expected(spec):
    expected = {}
    for net in spec["nets"]:
        name = net["name"].upper()
        pins = set()
        for sel in net["pins"]:
            ref, pin = sel.split(".", 1)
            pins.add(f"{ref}-{pin}")
        expected[name] = pins
    return expected


def diff(expected, actual):
    problems = []
    for net, pins in expected.items():
        got = actual.get(net)
        if got is None:
            problems.append({"type": "missing_net", "net": net, "expected": sorted(pins)})
            continue
        missing = pins - got
        extra = got - pins
        if missing:
            problems.append({"type": "missing_pins", "net": net, "pins": sorted(missing)})
        if extra:
            problems.append({"type": "extra_pins", "net": net, "pins": sorted(extra)})
    for net, pins in actual.items():
        if net not in expected:
            problems.append({"type": "unexpected_net", "net": net, "pins": sorted(pins)})
    return problems


def main():
    ap = argparse.ArgumentParser(description="Netlist2EasyEDA")
    ap.add_argument("spec", help="JSON spec file")
    ap.add_argument("--keep", action="store_true", help="keep the generated EDA project")
    ap.add_argument("--json", action="store_true", help="print raw JSON result")
    args = ap.parse_args()

    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec.setdefault("name", spec_path.stem)

    workdir = Path(tempfile.mkdtemp(prefix="n2e-"))
    driver = workdir / "driver.js"
    driver.write_text(DRIVER.replace("__SPEC__", json.dumps(spec, ensure_ascii=False)),
                      encoding="utf-8")

    t0 = time.time()
    sid = open_headless()
    try:
        value = invoke(sid, driver)
    finally:
        close_session(sid)

    netlist = value.get("netlist", "")
    actual = parse_protel(netlist)
    expected = spec_to_expected(spec)
    problems = diff(expected, actual)
    ok = not problems and not value.get("failures")

    result = {
        "case": spec.get("name"),
        "ok": ok,
        "elapsed_s": round(time.time() - t0, 1),
        "project": {
            "uuid": value.get("projectUuid"),
            "name": value.get("projectName"),
            "schematic": value.get("schematicName"),
            "page": value.get("pageName"),
            "kept": bool(args.keep),
        },
        "components": value.get("components", []),
        "expected_nets": {k: sorted(v) for k, v in expected.items()},
        "actual_nets": {k: sorted(v) for k, v in actual.items()},
        "problems": problems,
        "pin_failures": value.get("failures", []),
    }

    runs = Path(__file__).resolve().parent / "runs"
    runs.mkdir(exist_ok=True)
    (runs / f"{spec['name']}.protel2").write_text(netlist, encoding="utf-8")
    out_json = runs / f"{spec['name']}-result.json"
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[{ 'PASS' if ok else 'FAIL' }] {spec['name']}  ({result['elapsed_s']}s)")
        print(f"  project: {value.get('projectName')}  {'(kept)' if args.keep else '(will remain in workspace)'}")
        print(f"  components: {len(value.get('components', []))}")
        print(f"  nets: expected {len(expected)}, actual {len(actual)}")
        if problems:
            print("  problems:")
            for p in problems:
                print("   ", json.dumps(p, ensure_ascii=False))
        if value.get("failures"):
            print("  pin failures:")
            for f in value["failures"]:
                print("   ", json.dumps(f, ensure_ascii=False))
        print(f"  raw netlist: {netlist[:400].replace(chr(13), '')}")

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
