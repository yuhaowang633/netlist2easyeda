# Netlist2EasyEDA

**从「元件 + 网络清单」自动生成嘉立创 EDA 专业版原理图，并回读网表逐网络自检。**

`#嘉立创EDA AI生态热身赛`

---

## 它解决什么问题

AI 能生成电路方案、选型、甚至写出网表，但最后一步“把网表变成 EDA 里可编辑、可导出制造文件的原理图”通常还得人工点。Netlist2EasyEDA 补上这一段：

```text
JSON 规格（器件 LCSC 编号 + 网络连接）
        │
        ▼
lceda-pro CLI 无头会话
        │  ① 新建工程 / 原理图
        │  ② 按 LCSC 编号放置器件
        │  ③ 读取每个器件的真实引脚几何
        │  ④ 每个引脚拉短线 + 贴网络标签
        ▼
导出 Protel2 网表
        │
        ▼
与输入规格逐网络 diff → PASS / FAIL + 差异明细
```

生成的不只是“图”——是嘉立创 EDA 专业版里的**真实工程**（`.eprj3`），可以直接打开、继续编辑、导出 BOM/PCB。

## 为什么用“网络标签”而不是画长线

- 自动布线式长线在原理图里极易交叉、压字，人工难以复核；
- 每个引脚拉短线 + 同名网络标签，是 EDA 里标准且可读的画法；
- 电气连通性由网表导出验证，不依赖“看起来连上了”。

## 环境要求

| 项 | 要求 |
|---|---|
| 嘉立创 EDA 专业版 | **v4.1.83+**（Source API）；本项目实测 v4.1.126 |
| CLI | `lceda-pro` 在 PATH 中，且客户端已启动 |
| Python | 3.10+ |
| 运行模式 | 在线 / 半离线（需要系统器件库） |

## 快速开始

```bash
# 1. 确认客户端可被 CLI 访问
lceda-pro doctor

# 2. 运行示例（会自动新建一个测试工程）
python n2e.py examples/01_series.json
```

预期输出：

```text
[PASS] 01_series  (14.9s)
  project: N2E 01_series 1796632926526
  components: 2
  nets: expected 3, actual 3
```

生成的工程会留在嘉立创 EDA 工作区（`Documents/LCEDA-Pro/projects/`），可直接打开查看。

## 测试用例（3 个，均已实测 PASS）

| 用例 | 内容 | 预期网络 | 实测 |
|---|---|---|---|
| `examples/01_series.json` | 两个 10k 串联（A—MID—B） | 3 | PASS，14.9s |
| `examples/02_divider.json` | 三个 10k 分压（VCC—MID1—MID2—GND） | 4 | PASS，14.7s |
| `examples/03_rc.json` | 10k + 1µF 低通（IN—OUT—GND） | 3 | PASS，15.5s |

每次运行的原始 Protel2 网表与结果 JSON 会写入 `runs/`，可直接复核。

运行命令：

```bash
python n2e.py examples/01_series.json
python n2e.py examples/02_divider.json
python n2e.py examples/03_rc.json
```

## 规格文件格式

```json
{
  "name": "01_series",
  "components": [
    { "ref": "R1", "lcsc": "C25804", "x": 0, "y": 0 },
    { "ref": "R2", "lcsc": "C25804", "x": 80, "y": 0 }
  ],
  "nets": [
    { "name": "A",   "pins": ["R1.1"] },
    { "name": "MID", "pins": ["R1.2", "R2.1"] },
    { "name": "B",   "pins": ["R2.2"] }
  ],
  "stubLength": 14
}
```

- `lcsc`：立创商城 C 编号，器件符号/封装由编辑器库自动解析；
- `x` / `y`：器件锚点坐标（可选，缺省按 4 列网格自动排布）；
- `pins`：`位号.引脚`，优先按引脚号匹配，也支持符号上的引脚名；
- `stubLength`：引脚引出线长度（可选，默认 14）。

## 实现要点（对企业/评委）

- 使用官方 **Source API**（`sch_SourcePrimitiveComponent.add`、`sch_SourcePrimitiveWire.add`、`sch_SourcePrimitiveAttribute.addNetLabel`），不模拟鼠标操作；
- 写入后使用 `SCH_SourceDocument.waitForPersistReady` 等待落盘，再打开图页并用 `SCH_Document.waitForAllDocsConsistent` 等待画布一致；
- 通过 `LIB_Device.getByLcscIds` 按 C 编号精确取器件，避免模糊搜索误选；
- 从 `SCH_SourcePin.getGeometry` 读取真实引脚坐标与所在边，按 `side` 生成引出线，避免相邻引脚引出线重叠被并入同一网络；
- 网表用 `SCH_Netlist.getNetlist('Protel2')` 导出，Python 端解析后与规格逐网络 diff。

## 已知限制

1. 引脚选择目前以“引脚号优先、引脚名兜底”，不支持同一器件多个同名引脚的高级消歧；
2. 只生成单页原理图；多页/层级图尚未支持；
3. 器件解析依赖在线/半离线库，全离线模式不可用；
4. 生成工程默认保留在工作区，暂未提供一键清理；
5. 复杂器件的电源/地符号仍用网络标签表示，未套用电源符号样式。

## 作为 AI Agent 技能使用

仓库内的 `SKILL.md` 可直接作为 Claude Code / 兼容 SKILL.md 的 Agent 技能安装。Agent 的职责是把用户的自然语言需求转成上面的 JSON 规格，然后调用：

```bash
python n2e.py <spec.json> --json
```

读取 `problems` 字段并回修规格，直到 PASS。

## License

[GPL-3.0-only](LICENSE)。

---

*English: Netlist2EasyEDA turns a component+net JSON spec into a real JLCEDA Pro `.eprj3` schematic through the official CLI Source APIs, then exports the Protel2 netlist and diffs it against the spec. Three runnable cases included; all pass on lceda-pro 4.1.126.*
