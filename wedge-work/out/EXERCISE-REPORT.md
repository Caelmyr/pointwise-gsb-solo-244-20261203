# BondCanvas 楔键校样 · plate-11 练习执行报告

> 程序教具（procedural teaching materials）。原照、原罩、工作卡均来自 `data/stereo-paper-inputs`；本报告由 `bondcanvas.wedgeproof` 按工作卡模板与读法生成。

## 1. 随件身份卡（真实手性）

- 指定中心：{'a1': 'S', 'a3': 'R'}
- 印版原尺寸：scale=1，最小间距 2.0 px
- 课堂半尺寸：scale=0.5，最小间距 3.0 px，Lanczos 抗锯齿 + 暗阈 128/255

## 2. 旧楔记保留比较与母版抉择

工作卡点名的两枚历史楔记：
- 边 a1–a3，窄端 a1，实楔（solid wedge）
- 边 a3–a5，窄端 a3，实楔（solid wedge）

候选枚举共 32 个合法方案（每个指定中心一枚楔记、窄端在中心、异键不冲突）。关键候选：

| 方案 | 旧楔保留 | 原尺寸最窄(px) | 原尺寸 | 半尺寸最窄(px) | 半尺寸 | 读回组合 | 身份一致 | 可用 |
|---|---|---|---|---|---|---|---|---|
| a1:b2:wedge|a3:b3:wedge | 1/2 [['a1', 'a3']] | 7.0 | PASS | 4.0 | PASS | SR | 是 | ★选定 |
| a1:b2:wedge|a3:b4:wedge | 2/2 [['a1', 'a3'], ['a3', 'a5']] | 3.162 | PASS | 2.236 | FAIL | SR | 是 | 否 |
| a1:b2:wedge|a3:b3:hashed | 1/2 [['a1', 'a3']] | 7.0 | PASS | 4.0 | PASS | SS | 否 | 否 |
| a1:b0:wedge|a3:b4:wedge | 1/2 [['a3', 'a5']] | 0.0 | FAIL | 0.0 | FAIL | SR | 是 | 否 |
| a1:b2:hashed|a3:b3:hashed | 0/2 [] | 7.0 | PASS | 4.0 | PASS | RS | 否 | 否 |

### 抉择结论

- **选定母版**：`master-plate11-a1-b2-wedge_a3-b3-wedge`，方案 `a1:b2:wedge|a3:b3:wedge`；读回 ['S', 'R']，与身份卡 {'a1': 'S', 'a3': 'R'} 一致。
- 两枚旧楔记中，**O1（b2 = a1–a3，窄端 a1，实楔）可原样留住**，且在原尺寸与半尺寸都通过间距检查。
- **O2（b4 = a3–a5，窄端 a3，实楔）不能原样进入半尺寸母版**：保留它时最紧的无共同原子笔对 b0(a0–a1 普通线) vs b4(a3–a5 实楔，宽端在 a5=(231,64)，距 a0=(222,64) 仅 9px)，原尺寸最窄暗心距 3.162 px（≥2.0 通过），半尺寸缩印后仅 2.236 px（< 要求 3.0）。
- 因此母版把 a3 的立体表达换到 **b3（a3–a4 → NH2）实楔、窄端 a3**：半尺寸最窄间距 4.0 px（≥3.0），原尺寸 7.0 px（≥2.0），且读回 a3=R，保住真实手性。这与四张回片工作卡的提名边一致。

**实际保住的用途与代价：**
- O1（b2：a1–a3，窄端 a1，实楔）：**原样留住**。馆藏对照原稿点名楔记与课堂半尺寸印张两头都直接使用这枚记号。
- O2（b4：a3–a5，窄端 a3，实楔）：**未原样进入新母版**。该旧楔记完整保存在原照 plate-11.png、原始 BCG 与本次 Save finding 中，馆藏仍可对照原稿上已点名的这枚楔记；新母版在 a3 改用 b3 表达同一中心。
- 代价与依据：保留两枚旧楔的方案在半尺寸检查中最紧无共同原子笔对 b0/b4 仅 2.236px（阈值 3.0px），即顶部 b0 普通线与 b4 实楔宽端在缩印后暗心距不足；强行原样保留会使课堂半尺寸印张有两笔贴并风险。故母版选择通过全部硬门且旧记保留最多的方案（O1 原样 + a3 换键重表达），并把 O2 作为来源证据永久存档。

## 3. 母版全版检查（画完后通读）

- 原尺寸：True，最紧对 ['b0', 'b4'] = 7.0 px。
- 半尺寸模拟（224×146，Lanczos，暗阈 128）：True，最紧对 ['b0', 'b4'] = 4.0 px，粘连组件 False。
- 无共同原子笔对共 4 对（b0/b3、b0/b4、b1/b3、b1/b4）；共用原子的笔对依法豁免。标签（OH/NH2）按 20px 字框裁切后不参与笔画距离；左上登记点区已排除。
- 校样图：`master-sheet-full.png`、`master-sheet-half.png`、`master-sheet-half-print.png`。

## 4. 回片读回与对照登记

读法（工作卡 reading_rule）：逐点读原照与独立罩；ink-control 点对真实笔型应为暗；gap-test 点在实楔上为暗、在虚楔断隙上为纸白。罩全白=罩漏，相关点留待证。

| 回片 | a1 笔型 | a3 笔型 | 读回(a1,a3) | 证据层级 | 罩状态 | 登记结论 |
|---|---|---|---|---|---|---|
| return-21 | wedge | wedge | SR | photo_only_support_missed/photo_only_support_missed | blank_overlay_missed | 登记为同物 |
| return-34 | wedge | hashed | SS | photo_only_support_missed/photo_only_support_missed | blank_overlay_missed | 单列：仅 a3 中心反号（非对映异构体） |
| return-47 | hashed | hashed | RS | photo_only_support_missed/photo_only_support_missed | blank_overlay_missed | 单列：整张反手（全中心反转的对映体） |
| return-57 | wedge | wedge | SR | photo_only_support_missed/dual_photo_and_support | covered | 登记为同物 |

### return-21 → 登记为同物
- 读回组合 (a1,a3)=**SR**；笔型 a1=wedge、a3=wedge；证据层级 a1=photo_only_support_missed、a3=photo_only_support_missed；独立罩状态 a3=blank_overlay_missed。
- 比较结论：纸上两中心读回手性与母版 (S,R) 完全一致 → 登记为同一物（同物）。
- 独立罩漏检或未覆盖的 cue 点已在回片记录 `mask_missed_points` 中逐条留待证；原照笔画与工作卡模板读数一致，构成纸上正面证据。
- 记录：`return-21`（含回件原点哈希、逐点证据、比较结论与可重算输入）；cue 图：`return-21-cue-sheet.png`。
### return-34 → 单列：仅 a3 中心反号（非对映异构体）
- 读回组合 (a1,a3)=**SS**；笔型 a1=wedge、a3=hashed；证据层级 a1=photo_only_support_missed、a3=photo_only_support_missed；独立罩状态 a3=blank_overlay_missed。
- 比较结论：纸上实证出与母版不同的手性 → 另列一单（不登记为同物）。
- 仅 a3 一个中心反号（a1 仍为 S），报为单中心差向异构体。
- 独立罩漏检或未覆盖的 cue 点已在回片记录 `mask_missed_points` 中逐条留待证；原照笔画与工作卡模板读数一致，构成纸上正面证据。
- 记录：`return-34`（含回件原点哈希、逐点证据、比较结论与可重算输入）；cue 图：`return-34-cue-sheet.png`。
### return-47 → 单列：整张反手（全中心反转的对映体）
- 读回组合 (a1,a3)=**RS**；笔型 a1=hashed、a3=hashed；证据层级 a1=photo_only_support_missed、a3=photo_only_support_missed；独立罩状态 a3=blank_overlay_missed。
- 比较结论：纸上实证出与母版不同的手性 → 另列一单（不登记为同物）。
- 两张纸键序与分子式相同，但整张反手（a1、a3 同时反号），报为母版对映体。
- 独立罩漏检或未覆盖的 cue 点已在回片记录 `mask_missed_points` 中逐条留待证；原照笔画与工作卡模板读数一致，构成纸上正面证据。
- 记录：`return-47`（含回件原点哈希、逐点证据、比较结论与可重算输入）；cue 图：`return-47-cue-sheet.png`。
### return-57 → 登记为同物
- 读回组合 (a1,a3)=**SR**；笔型 a1=wedge、a3=wedge；证据层级 a1=photo_only_support_missed、a3=dual_photo_and_support；独立罩状态 a3=covered。
- 比较结论：纸上两中心读回手性与母版 (S,R) 完全一致 → 登记为同一物（同物）。
- 独立罩漏检或未覆盖的 cue 点已在回片记录 `mask_missed_points` 中逐条留待证；原照笔画与工作卡模板读数一致，构成纸上正面证据。
- 记录：`return-57`（含回件原点哈希、逐点证据、比较结论与可重算输入）；cue 图：`return-57-cue-sheet.png`。

## 5. 保存与重开

- 楔键台账：`/workspace/data/wedge-proof/masters/master-plate11-a1-b2-wedge_a3-b3-wedge.json` 与 `returns/return-*.json`、`ledger.json`。
- BondCanvas 标准 Finding：workspace `ad586ddf1dcd48469ccfb37c7198cebe`，diagram `9b214ac1711d4bb09c05ed20baa535b4`，finding `67bf23cda29c49a9b37b113aefbcc19f`（operation=wedge-proof，可 Reproduce）。
- 下次可经 `/api/wedge-proof/records` 或工作台「Wedge proof · 楔键校样」面板重开同一母版；回件改选端点/笔型可经 recompute 重算并保留历史。

## 6. 结构库与键序/分子式对照

- BondCanvas 工作区 `ad586ddf1dcd48469ccfb37c7198cebe` 结构库含 6 个显式图：选定母版 1 个 + 原印版 plate-11 BCG（含两枚受保护旧楔）1 个 + 回片拓扑 4 个。
- 母版分子式 **C4H11NO**（C4H11NO，6 原子 5 单键）；四张回片同分子式=True，同键序=True，同端点键集=True。
- 键序与分子式相同只确立构造相同；手性同一性以第 4 节纸上读回的绝对构型为准。r34 为单中心反号、r47 为整张反手，均按另一手性实证单列，不登记为同物。

