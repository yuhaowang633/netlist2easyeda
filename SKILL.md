---
name: netlist2easyeda
description: >-
  Generate a real JLCEDA Pro / EasyEDA Pro schematic from a component+net JSON
  spec using the official lceda-pro CLI Source APIs, then export the Protel2
  netlist and diff it against the spec. Trigger on "Netlist2EasyEDA",
  "网表生成原理图", "spec to schematic", "生成嘉立创EDA工程", "网表 diff",
  "netlist verification", or when an agent needs to materialize a circuit
  netlist as an editable EDA project and prove connectivity.
---

# Netlist2EasyEDA Skill

把「元件 + 网络清单」变成嘉立创 EDA 专业版里的真实工程，并用导出的网表自检。

## 前置检查（每次会话）

```bash
lceda-pro doctor
lceda-pro mode query
```

- `doctor.value.connected` 必须为 `true`（桌面客户端已启动）；
- 客户端版本需 **≥ 4.1.83**（Source API 门槛）；
- 在线 / 半离线模式可用；全离线无系统库，不可用。

## 输入

一个 JSON 规格文件（见 `examples/`）：

```json
{
  "name": "case_name",
  "components": [
    { "ref": "R1", "lcsc": "C25804", "x": 0, "y": 0 }
  ],
  "nets": [
    { "name": "A", "pins": ["R1.1"] }
  ],
  "stubLength": 14
}
```

- `lcsc` 用立创 C 编号，避免模糊搜索选错料；
- `pins` 写成 `位号.引脚号`（也支持符号引脚名）；
- 坐标可省略，缺省按 4 列网格自动排布。

## 执行

```bash
python n2e.py <spec.json> --json
```

工具会：

1. `lceda-pro open --headless true` 开一个无头会话；
2. 新建工程与原理图（**等待约 4 秒初始化、切换工程后再等约 3 秒**，否则 `createSchematic` 会返回空）；
3. 按 LCSC 放置器件，读取 `SCH_SourcePin.getGeometry` 的真实引脚坐标；
4. 每个引脚按 `side` 拉短线并贴网络标签；
5. `waitForPersistReady` 等落盘，打开图页并 `waitForAllDocsConsistent`；
6. 导出 `Protel2` 网表，与规格逐网络 diff。

## 判读结果

- `ok: true` 且 `problems: []` → PASS；
- `problems` 里：
  - `missing_net`：规格有、网表没有；
  - `missing_pins` / `extra_pins`：同一网络内引脚不一致；
  - `unexpected_net`：网表多出规格之外的网络；
- `pin_failures`：规格里的引脚在器件符号上找不到。

修规格（不是改生成的工程）后重跑，直到 PASS。

## 典型用法

1. 用户给自然语言需求 → Agent 先写成元件+网络 JSON；
2. 运行 `n2e.py`；
3. 把 `problems` 反馈给用户或自行修正；
4. PASS 后，工程已在 EDA 工作区，可继续人工排版、画 PCB。

## 边界

- 单页原理图；暂不支持多页/层级；
- 同一器件同名引脚的多义消歧未实现；
- 生成工程默认保留，不会自动删除；
- 全离线模式不可用；
- 源数据写入与画布刷新是两条异步链路，读取网表前必须等两个 barrier。

## 参考

- CLI 与 Source API 文档：`lceda-pro --help`、`lceda-pro doc api --search Source`
- 本项目仓库：https://github.com/yuhaowang633/netlist2easyeda
