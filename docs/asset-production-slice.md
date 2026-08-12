# 资产纵向切片 v0.1

## 目标

把现有可运行资产库扩展为一条可验证的数据链：

```text
全集资产与版本
→ 集/场使用关系
→ 稀疏状态历史
→ 本集资产快照
```

字段仍允许在真实生产后调整，但以下关系固定：全集资产与版本是身份真源；使用关系决定本集使用哪个版本；状态只记录持续变化；本集快照由程序编译，不可反向充当真源。

## 正式文件

### `true_sources/{characters,scenes,props}.json`

沿用现有文件。每个版本必须具有稳定的 `asset_id` 和 `version_id`。描述、图片和提示词属于该版本的生产信息。

### `asset_usage.json`

保存资产版本的集/场使用关系：

```json
{
  "schemaVersion": "asset-usage/v1",
  "assignments": [
    {
      "assignmentId": "AUS-001",
      "episodeId": "EP01",
      "sceneId": "1-1",
      "kind": "characters",
      "assetId": "CHAR-TUANTUAN",
      "versionId": "CHAR-TUANTUAN_v01",
      "source": "manual",
      "note": "村居阶段"
    }
  ]
}
```

分配错误由人工修正本文件的业务关系，不修改无误的资产本体。

### `asset_states.json`

只保存会影响后续生产的持续状态变化：

```json
{
  "schemaVersion": "asset-states/v2",
  "events": [
    {
      "eventId": "AST-001",
      "episodeId": "EP01",
      "sceneId": "1-2",
      "kind": "characters",
      "assetId": "CHAR-TUANTUAN",
      "versionId": "CHAR-TUANTUAN_v01",
      "intrinsicState": "右膝擦伤",
      "relationState": "回到茅草屋",
      "source": "manual",
      "note": "跨集继承",
      "sequence": 10,
      "sourceQuote": "团团强忍疼痛，从地上爬起来"
    }
  ]
}
```

`sequence` 表示同一场内的变化顺序，`sourceQuote` 保存可核对的剧本文本依据。同一场允许连续发生多次变化；未来形成 panel 后再建立映射，不要求全集阶段预先存在 panel。瞬时动作、不影响后续的情绪和普通镜头信息不进入状态历史。

### `artifacts/episode_assets/EPxx.json`

程序根据前三类真源编译，包含本集资产、版本、场次范围、进入状态、本集状态事件、描述和参考图。文件保存 `sourceDigest`；任一上游输入改变后，界面显示“待重编译”。

单集工作台只消费已经落盘的正式快照，不直接消费尚未确认的实时投影。上游改变但尚未重编译时，资产审阅页可以对照新投影与旧快照，单集生成装配仍显示旧快照并提示重编译，避免未确认修改悄悄进入生产。

## 人工边界

- 漏资产：先补入全集资产库，再建立本集使用关系。
- 版本分配错误：只修改使用关系。
- 持续状态错误：修改对应状态事件。
- 本集快照不得直接编辑；保存上游修正后重新编译。
- 当前不做自动反向维护、复杂影响传播或自动覆盖下游生产结果。

## 初始建议

“生成使用建议”只对剧本中的资产名称和别名做确定性匹配，不调用 LLM，也不直接写入真源。单一版本可以形成待审建议；同一资产存在多个版本且剧本没有明确版本证据时，必须返回冲突并交给人工选择。用户删除错误项并保存后，建议才成为正式使用关系。

本地 `WORK/资产闭环演示` 是可删除的演示项目，包含多版本资产、集场使用、同场多次状态变化和前三集快照；正式项目数据保持不变。
