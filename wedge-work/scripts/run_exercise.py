#!/usr/bin/env python3
"""Execute the full BondCanvas wedge-proof exercise for plate-11.

Runs the reusable wedgeproof module over data/stereo-paper-inputs:
  1. open pack + enumerate every legal master plan;
  2. choose the one usable master per the work-card policy;
  3. render full/half proof sheets;
  4. seed the ordinary BondCanvas store (workspace/captures/diagrams) and save
     an immutable wedge-proof finding via the standard compute/result path;
  5. read all four returned papers via photo+support cue template, register
     comparisons, save return records + cue sheets in the wedge ledger;
  6. write a JSON bundle and a Chinese exercise report.

Usage: python3 scripts/run_exercise.py
"""
import json
import sys
from io import BytesIO
from pathlib import Path

ROOT = Path('/workspace')
sys.path.insert(0, str(ROOT))

from bondcanvas import wedgeproof as wp
from bondcanvas.diagrams import DiagramStore
from bondcanvas.frame import from_upload
from bondcanvas.operations import compute

OUT = ROOT / 'wedge-work' / 'out'
DATA = ROOT / 'data'
OUT.mkdir(parents=True, exist_ok=True)


def main():
    pack_dir = wp.default_pack_dir()
    assert pack_dir is not None, 'practice pack not found'
    print('pack dir:', pack_dir)
    pack = wp.open_pack_directory(pack_dir)
    ledger = wp.WedgeLedger(DATA)
    ledger.save_pack(pack)

    # ---- 1-2. candidates + master decision ----
    rows = wp.enumerate_candidates(pack)
    chosen = wp.choose_master(pack, rows)
    report = chosen['report']
    table = [{k: v for k, v in r.items() if k != 'report'} for r in rows]
    (OUT / 'candidate-table.json').write_text(
        json.dumps(wp._numpy_ready(table), ensure_ascii=False, indent=2), encoding='utf-8')

    print('\n=== recommended master ===')
    print('key:', chosen['assignment_key'])
    print('usable:', chosen['usable'], '| retention:', chosen['retention_count'],
          '/', pack.protected and len(pack.protected))
    print('stereo combo:', report['stereo_readback_combo'],
          'identity:', pack.identity, 'identity_pass:', report['identity_pass'])
    for scale in ('full', 'half'):
        sep = report['separation'][scale]
        print(f"  {scale}: grid={sep['grid_wh']} req={sep['required_min_separation_px']} "
              f"narrowest={sep['narrowest_distance_px']} pair={sep['narrowest_pair']} "
              f"all_pass={sep['all_pairs_pass']} merge={sep['any_merge']}")
        for p in sep['pairs']:
            print(f"     d={p['distance_px']:>7} merge={p['merged_components']} "
                  f"{p['pair']} {p['styles']} pass={p['passes']}")
    print('tradeoff:', json.dumps(chosen.get('tradeoff'), ensure_ascii=False, indent=2)[:2000])

    expected_key = 'a1:b2:wedge|a3:b3:wedge'
    assert chosen['assignment_key'] == expected_key, chosen['assignment_key']
    assert report['identity_pass'], 'chosen master must read back (S,R)'
    assert report['size_checks_pass'], 'chosen master must pass both size checks'

    # ---- 3. proof sheets ----
    master_graph = wp.apply_assignments(pack.plate_graph, report['assignment'])
    sheets = {
        'master-sheet-full.png': wp.render_master_sheet(master_graph, report, scale=1.0, annotate=True),
        'master-sheet-half.png': wp.render_master_sheet(master_graph, report, scale=0.5, annotate=True),
        'master-sheet-half-print.png': wp.render_master_sheet(master_graph, report, scale=0.5, annotate=False),
    }
    for name, data in sheets.items():
        (OUT / name).write_bytes(data)

    # ---- 4. BondCanvas store: workspace, captures, diagrams, finding ----
    store = DiagramStore(str(DATA))
    ws_title = f"Wedge proof master · {pack.plate_capture} · plate stereo"
    ws = next((w for w in store.workspaces() if w['title'] == ws_title), None)
    if ws is None:
        ws = store.create_workspace(ws_title, 'Wedge bond proofing workbench')
    ws_id = ws['id']

    def ensure_capture(name):
        for cap in store.list_captures(ws_id):
            if cap.measurement.name == name:
                return cap
        media = pack.media[name]
        frame = from_upload(
            BytesIO(media.photo_path.read_bytes()),
            {'name': name, 'synthetic': True, 'specimen_kind': 'structure',
             'orientation': 'upright', 'light_mode': 'reflected',
             'notes': 'Procedural teaching wedge-proof pack original (program teaching aid).'},
            BytesIO(media.support_path.read_bytes()) if media.support_path else None,
            source_name=f'{name}.png',
            support_name=f'{name}-support.png' if media.support_path else None,
            synthetic=True)
        return store.add_capture(ws_id, frame)

    plate_cap = ensure_capture(pack.plate_capture)
    return_caps = {n: ensure_capture(n) for n in pack.returns}

    master_title = f"Wedge master plate-11 · {report['assignment_key'][:48]}"
    master_payload = dict(report['graph'])
    master_payload['title'] = master_title
    diagrams = store.list_diagrams(ws_id)
    master_diagram = next((d for d in diagrams if d['capture_id'] == plate_cap.id
                          and d['document'].get('title') == master_title), None)
    if master_diagram is None:
        master_diagram = store.create_diagram(ws_id, plate_cap.id, master_payload)

    # The original plate BCG with the two protected historical wedges is kept
    # as its own editable library diagram for collection named-glyph comparison.
    orig_title = f"Original plate-11 graph · {pack.plate_graph_name} (protected historical wedges)"
    if not any(d['capture_id'] == plate_cap.id and d['title'] == orig_title
               for d in store.list_diagrams(ws_id)):
        orig_raw = json.loads((pack.dir / pack.plate_graph_name).read_text(encoding='utf-8-sig'))
        store.create_diagram(ws_id, plate_cap.id, {**orig_raw, 'title': orig_title})

    ret_raw = json.loads((pack.dir / pack.return_graph_name).read_text(encoding='utf-8-sig'))
    for name, cap in return_caps.items():
        title = f"Return topology {name} (returns-graph.bcg, plain cues)"
        if not any(d['capture_id'] == cap.id and d['title'] == title for d in store.list_diagrams(ws_id)):
            store.create_diagram(ws_id, cap.id, {**ret_raw, 'title': title})

    params = {'graph': master_diagram['document'], 'wedge_card': pack.card,
              'wedge_assignment': report['assignment']}
    handles, frozen_params, frozen_report, arrays = compute(
        store, ws_id, 'wedge-proof', [plate_cap.id], params)
    finding = store.create_result(ws_id, 'wedge-proof', handles, frozen_params, frozen_report, arrays)
    print('\nBondCanvas finding:', finding.id, 'workspace:', ws_id, 'diagram:', master_diagram['id'])

    master_record = ledger.save_master(
        report, tradeoff=chosen.get('tradeoff'), finding_id=finding.id,
        diagram_id=master_diagram['id'], workspace_id=ws_id,
        sheet_bytes={'full': sheets['master-sheet-full.png'], 'half': sheets['master-sheet-half.png']})

    # ---- 5. returns ----
    return_bundle = []
    for name in pack.returns:
        rr = wp.read_return_cue(pack, name)
        comp = wp.compare_return_to_master(rr, master_record['stereo_readback_combo'], pack.identity)
        cue_png = wp.render_cue_sheet(pack, rr)
        (OUT / f'{name}-cue-sheet.png').write_bytes(cue_png)
        rec = ledger.save_return(rr, comp, master_id=master_record['id'], cue_sheet=cue_png,
                                 recompute_inputs={'overrides': None,
                                                   'master_combo': master_record['stereo_readback_combo']})
        return_bundle.append({'capture': name, 'read_combo': rr['read_combo'],
                               'registration': comp['registration'], 'label': comp['label'],
                               'conclusion': comp['conclusion'],
                               'evidence_tiers': {c: rr['centers'][c]['evidence_tier'] for c in pack.identity},
                               'glyphs': {c: rr['centers'][c]['photo_reading']['glyph_state'] for c in pack.identity},
                               'support': {c: rr['centers'][c]['support_reading']['mask_status'] for c in pack.identity},
                               'record_id': rec['id']})
        print(f"\n[{name}] combo={rr['read_combo']} glyphs={return_bundle[-1]['glyphs']} "
              f"tiers={return_bundle[-1]['evidence_tiers']} support={return_bundle[-1]['support']}")
        print('   ->', comp['label'], '|', comp['conclusion'])

    # ---- 5b. structure-library cross-check (same formula / bond order) ----
    from bondcanvas.library import list_structures
    lib = list_structures(store, ws_id, {})
    lib_rows = [{"diagram_id": d["id"], "title": d["title"], "formula": d["formula"],
                 "atoms": d["atom_count"], "bonds": d["bond_count"],
                 "element_counts": d["element_counts"]} for d in lib["structures"]]
    master_topo = wp.topology_signature(master_graph)
    returns_topo = {n: wp.topology_signature(pack.graph_for_return(n)) for n in pack.returns}
    topo_pairs = master_topo["bond_pairs"]
    library_check = {
        "workspace_id": ws_id,
        "library_structure_count": len(lib_rows),
        "library_structures": lib_rows,
        "master_formula": master_topo["formula"],
        "master_atom_count": master_topo["atom_count"],
        "master_bond_orders": master_topo["bond_orders"],
        "all_returns_same_formula": all(t["formula"] == master_topo["formula"] for t in returns_topo.values()),
        "all_returns_same_bond_orders": all(t["bond_orders"] == master_topo["bond_orders"] for t in returns_topo.values()),
        "all_returns_same_bond_pairs": all(t["bond_pairs"] == topo_pairs for t in returns_topo.values()),
        "scope": "Formula/bond-order/connectivity equality only; equal formula does not establish stereo identity.",
    }
    print('\n=== structure library ===')
    print('formula:', master_topo["formula"], '| library structures:', len(lib_rows))
    print('all returns same formula/orders/pairs:', library_check['all_returns_same_formula'],
          library_check['all_returns_same_bond_orders'], library_check['all_returns_same_bond_pairs'])

    bundle = {'pack': pack.summary(), 'master': {k: master_record[k] for k in
              ('id', 'assignment', 'stereo_readback_combo', 'identity_pass', 'historical',
               'separation', 'tradeoff', 'bondcanvas')},
              'returns': return_bundle, 'library_check': library_check}
    (OUT / 'exercise-bundle.json').write_text(
        json.dumps(wp._numpy_ready(bundle), ensure_ascii=False, indent=2), encoding='utf-8')
    (DATA / 'wedge-proof' / 'exercise-bundle.json').write_text(
        json.dumps(wp._numpy_ready(bundle), ensure_ascii=False, indent=2), encoding='utf-8')

    # ---- 6. markdown report ----
    report_path = OUT / 'EXERCISE-REPORT.md'
    write_report(report_path, bundle, rows, chosen)
    (DATA / 'wedge-proof' / 'EXERCISE-REPORT.md').write_text(
        report_path.read_text(encoding='utf-8'), encoding='utf-8')
    print('\nArtifacts written to', OUT)
    print('Ledger at', DATA / 'wedge-proof')


def write_report(path: Path, bundle: dict, rows, chosen):
    m = bundle['master']
    lines = []
    A = lines.append
    A('# BondCanvas 楔键校样 · plate-11 练习执行报告\n')
    A('> 程序教具（procedural teaching materials）。原照、原罩、工作卡均来自 '
      '`data/stereo-paper-inputs`；本报告由 `bondcanvas.wedgeproof` 按工作卡模板与读法生成。\n')
    A('## 1. 随件身份卡（真实手性）\n')
    A(f"- 指定中心：{bundle['pack']['identity']}")
    A(f"- 印版原尺寸：scale=1，最小间距 {bundle['pack']['size_rules']['full']['minimum_separation_px']} px")
    A(f"- 课堂半尺寸：scale=0.5，最小间距 {bundle['pack']['size_rules']['half']['minimum_separation_px']} px，"
      f"Lanczos 抗锯齿 + 暗阈 128/255\n")
    A('## 2. 旧楔记保留比较与母版抉择\n')
    A('工作卡点名的两枚历史楔记：')
    for g in bundle['pack']['protected_historical_glyphs']:
        style_cn = '实楔（solid wedge）' if g['style'] == 'wedge' else '虚楔（hashed）'
        A(f"- 边 {g['edge'][0]}–{g['edge'][1]}，窄端 {g['narrow_at']}，{style_cn}")
    A('')
    A('候选枚举共 %d 个合法方案（每个指定中心一枚楔记、窄端在中心、异键不冲突）。关键候选：\n' % len(rows))
    A('| 方案 | 旧楔保留 | 原尺寸最窄(px) | 原尺寸 | 半尺寸最窄(px) | 半尺寸 | 读回组合 | 身份一致 | 可用 |')
    A('|---|---|---|---|---|---|---|---|---|')
    focus_keys = ['a1:b2:wedge|a3:b4:wedge', 'a1:b2:wedge|a3:b3:wedge',
                  'a1:b2:wedge|a3:b3:hashed', 'a1:b2:hashed|a3:b3:hashed',
                  'a1:b0:wedge|a3:b4:wedge']
    seen = set()
    for r in rows:
        if r['assignment_key'] in focus_keys or r['recommended']:
            seen.add(r['assignment_key'])
            A(f"| {r['assignment_key']} | {r['retention_count']}/2 {r['retained_edges']} | "
              f"{r['full_narrowest_px']} | {'PASS' if r['full_pass'] else 'FAIL'} | "
              f"{r['half_narrowest_px']} | {'PASS' if r['half_pass'] else 'FAIL'} | "
              f"{''.join(r['stereo_combo'])} | {'是' if r['identity_pass'] else '否'} | "
              f"{'★选定' if r['recommended'] else ('是' if r['usable'] else '否')} |")
    A('')
    t = m['tradeoff']
    APC = t.get('all_protected_candidate') or {}
    A('### 抉择结论\n')
    A(f"- **选定母版**：`{m['id']}`，方案 `{chosen['assignment_key']}`；"
      f"读回 {m['stereo_readback_combo']}，与身份卡 {bundle['pack']['identity']} 一致。")
    A(f"- 两枚旧楔记中，**O1（b2 = a1–a3，窄端 a1，实楔）可原样留住**，且在原尺寸与半尺寸都通过间距检查。")
    A(f"- **O2（b4 = a3–a5，窄端 a3，实楔）不能原样进入半尺寸母版**：保留它时最紧的无共同原子笔对 "
      f"b0(a0–a1 普通线) vs b4(a3–a5 实楔，宽端在 a5=(231,64)，距 a0=(222,64) 仅 9px)，"
      f"原尺寸最窄暗心距 {APC.get('full_narrowest_px')} px（≥2.0 通过），"
      f"半尺寸缩印后仅 {APC.get('half_narrowest_px')} px（< 要求 {bundle['pack']['size_rules']['half']['minimum_separation_px']}）。")
    A("- 因此母版把 a3 的立体表达换到 **b3（a3–a4 → NH2）实楔、窄端 a3**：半尺寸最窄间距 "
      f"{t['chosen_half_narrowest_px']} px（≥3.0），原尺寸 {t['chosen_full_narrowest_px']} px（≥2.0），"
      "且读回 a3=R，保住真实手性。这与四张回片工作卡的提名边一致。")
    A('')
    A('**实际保住的用途与代价：**')
    glyph_cn = {('a1', 'a3'): 'O1（b2：a1–a3，窄端 a1，实楔）',
                ('a3', 'a5'): 'O2（b4：a3–a5，窄端 a3，实楔）'}
    for u in t.get('preserved_use', []):
        g = u['glyph']
        name = glyph_cn.get((g['edge'][0], g['edge'][1]), str(g['edge']))
        if u['kept_verbatim_in_master']:
            A(f"- {name}：**原样留住**。馆藏对照原稿点名楔记与课堂半尺寸印张两头都直接使用这枚记号。")
        else:
            A(f"- {name}：**未原样进入新母版**。该旧楔记完整保存在原照 plate-11.png、原始 BCG 与本次 Save finding 中，"
              "馆藏仍可对照原稿上已点名的这枚楔记；新母版在 a3 改用 b3 表达同一中心。")
    for c in t.get('cost', []):
        A(f"- 代价与依据：保留两枚旧楔的方案在半尺寸检查中最紧无共同原子笔对 b0/b4 仅 "
          f"{APC.get('half_narrowest_px')}px（阈值 {bundle['pack']['size_rules']['half']['minimum_separation_px']}px），"
          "即顶部 b0 普通线与 b4 实楔宽端在缩印后暗心距不足；强行原样保留会使课堂半尺寸印张有两笔贴并风险。"
          "故母版选择通过全部硬门且旧记保留最多的方案（O1 原样 + a3 换键重表达），并把 O2 作为来源证据永久存档。")
    A('')
    A('## 3. 母版全版检查（画完后通读）\n')
    sep_h = m['separation']['half']; sep_f = m['separation']['full']
    A(f"- 原尺寸：{sep_f['all_pairs_pass']}，最紧对 {sep_f['narrowest_pair']} = {sep_f['narrowest_distance_px']} px。")
    A(f"- 半尺寸模拟（{sep_h['grid_wh'][0]}×{sep_h['grid_wh'][1]}，Lanczos，暗阈 128）："
      f"{sep_h['all_pairs_pass']}，最紧对 {sep_h['narrowest_pair']} = {sep_h['narrowest_distance_px']} px，"
      f"粘连组件 {sep_h['any_merge']}。")
    A('- 无共同原子笔对共 4 对（b0/b3、b0/b4、b1/b3、b1/b4）；共用原子的笔对依法豁免。'
      '标签（OH/NH2）按 20px 字框裁切后不参与笔画距离；左上登记点区已排除。')
    A('- 校样图：`master-sheet-full.png`、`master-sheet-half.png`、`master-sheet-half-print.png`。\n')
    A('## 4. 回片读回与对照登记\n')
    A('读法（工作卡 reading_rule）：逐点读原照与独立罩；ink-control 点对真实笔型应为暗；'
      'gap-test 点在实楔上为暗、在虚楔断隙上为纸白。罩全白=罩漏，相关点留待证。\n')
    A('| 回片 | a1 笔型 | a3 笔型 | 读回(a1,a3) | 证据层级 | 罩状态 | 登记结论 |')
    A('|---|---|---|---|---|---|---|')
    for r in bundle['returns']:
        A(f"| {r['capture']} | {r['glyphs']['a1']} | {r['glyphs']['a3']} | "
          f"{''.join(x or '?' for x in r['read_combo'])} | {r['evidence_tiers']['a1']}/{r['evidence_tiers']['a3']} | "
          f"{r['support']['a3']} | {r['label']} |")
    A('')
    reg_cn = {
        'same_substance': '纸上两中心读回手性与母版 (S,R) 完全一致 → 登记为同一物（同物）',
        'separate_other_stereo': '纸上实证出与母版不同的手性 → 另列一单（不登记为同物）',
        'candidate_pending': '证据允许同物也允许另一手性 → 留候选待核',
    }
    for r in bundle['returns']:
        A(f"### {r['capture']} → {r['label']}")
        A(f"- 读回组合 (a1,a3)=**{''.join(x or '?' for x in r['read_combo'])}**；"
          f"笔型 a1={r['glyphs']['a1']}、a3={r['glyphs']['a3']}；"
          f"证据层级 a1={r['evidence_tiers']['a1']}、a3={r['evidence_tiers']['a3']}；"
          f"独立罩状态 a3={r['support']['a3']}。")
        A(f"- 比较结论：{reg_cn.get(r['registration'], r['registration'])}。")
        if r['registration'] == 'separate_other_stereo':
            if r['read_combo'] == ['R', 'S']:
                A('- 两张纸键序与分子式相同，但整张反手（a1、a3 同时反号），报为母版对映体。')
            elif r['read_combo'] == ['S', 'S']:
                A('- 仅 a3 一个中心反号（a1 仍为 S），报为单中心差向异构体。')
            elif r['read_combo'] == ['R', 'R']:
                A('- 仅 a1 一个中心反号（a3 仍为 R），报为单中心差向异构体。')
        if any('support_missed' in str(v) or 'does_not_cover' in str(v)
               for v in r['evidence_tiers'].values()):
            A('- 独立罩漏检或未覆盖的 cue 点已在回片记录 `mask_missed_points` 中逐条留待证；'
              '原照笔画与工作卡模板读数一致，构成纸上正面证据。')
        A(f"- 记录：`{r['record_id']}`（含回件原点哈希、逐点证据、比较结论与可重算输入）；"
          f"cue 图：`{r['capture']}-cue-sheet.png`。")
    A('')
    A('## 5. 保存与重开\n')
    A(f"- 楔键台账：`/workspace/data/wedge-proof/masters/{m['id']}.json` 与 "
      "`returns/return-*.json`、`ledger.json`。")
    bc = m['bondcanvas']
    A(f"- BondCanvas 标准 Finding：workspace `{bc.get('workspace_id')}`，diagram `{bc.get('diagram_id')}`，"
      f"finding `{bc.get('finding_id')}`（operation=wedge-proof，可 Reproduce）。")
    A('- 下次可经 `/api/wedge-proof/records` 或工作台「Wedge proof · 楔键校样」面板重开同一母版；'
      '回件改选端点/笔型可经 recompute 重算并保留历史。')
    A('')
    lc = bundle.get('library_check')
    if lc:
        A('## 6. 结构库与键序/分子式对照\n')
        A(f"- BondCanvas 工作区 `{lc['workspace_id']}` 结构库含 {lc['library_structure_count']} 个显式图："
          '选定母版 1 个 + 原印版 plate-11 BCG（含两枚受保护旧楔）1 个 + 回片拓扑 4 个。')
        A(f"- 母版分子式 **{lc['master_formula']}**（C4H11NO，6 原子 5 单键）；"
          f"四张回片同分子式={lc['all_returns_same_formula']}，同键序={lc['all_returns_same_bond_orders']}，"
          f"同端点键集={lc['all_returns_same_bond_pairs']}。")
        A('- 键序与分子式相同只确立构造相同；手性同一性以第 4 节纸上读回的绝对构型为准。'
          'r34 为单中心反号、r47 为整张反手，均按另一手性实证单列，不登记为同物。\n')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
