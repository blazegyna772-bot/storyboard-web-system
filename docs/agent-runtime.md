# Agent 运行边界

## 两档 Run

- `panel-review`、`episode-review`、`delivery-review`：单集局部复核。正式输入完整内联，不开放 Shell、文件、网络、MCP、个人 Skill、插件或多 Agent。
- `series-assets`、`series-direction`、`series-art`：必须依赖全集视角的生产 Agent。它们分批读取锁定后的全集上下文，输出待审候选。

## 全集上下文

全集 Agent 必须先调用 `get_series_manifest`，再用 `read_episode_batch` 覆盖 manifest 中的全部分集，并按职责读取正式资产目录和已有全集分析。可调用的工具只有 App 自己提供的 `series_context`：

- `get_series_manifest`
- `read_episode_batch`
- `read_asset_catalog`
- `read_existing_series_analysis`
- `read_confirmed_asset_candidate`（仅导演/美术，用于读取本次锁定的已确认资产候选基线）

工具只读取当前 Run 的锁定快照，不读取真实项目目录。MCP 工具声明为只读、幂等、封闭世界；后台运行不弹出交互式批准，但外层仍保持只读沙箱、临时 HOME、隔离 CODEX_HOME 和最小 Provider 环境。

## 正式真源

Agent 输出不是正式真源。模型原始结果保存在 `raw-output.json`；只有通过递归 Schema、引用、证据和运行覆盖校验后，才生成 `candidate-output.json`。`candidate-output.json` 会补充稳定关系 ID、运行时覆盖和正式落点预览，但仍不会写入正式真源。

“确认候选”表示用户认可该候选可作为后续 Agent 的输入或进入差异应用流程，不等于已经应用。正式写入仍必须提供字段差异预览和单独的人工确认动作。

## 全集 Agent 顺序

1. 运行资产与连续状态 Agent。
2. 严格校验通过后，由人工确认资产候选。
3. 导演与美术 Agent 锁定同一条已确认资产候选作为 cohort 基线后运行。
4. 导演、美术各自确认后，才能进入后续跨域一致性审阅和正式差异应用。

运行时覆盖不再由模型自报。服务端从成功完成的 MCP 调用事件生成 `coverage.json`，验证 manifest、全部分集和人物/场景/道具三类资产目录均被实际读取。

证据区分 `screenplay`、`asset-catalog` 和 `series-analysis`。剧本 `exact` 证据必须是锁定剧本文本中的精确连续片段；概括必须标记为 `paraphrase`。资产目录和已有分析不得伪装成集或场证据。
