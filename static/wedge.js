/* BondCanvas Wedge proof workbench (楔键校样) — self-contained panel logic. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const state = { pack: null, centers: {}, candidates: [], recommendedKey: null,
    tradeoff: null, report: null, assignments: null, selectedReturn: null };

  async function api(path, options = {}) {
    const opts = Object.assign({ headers: {} }, options);
    if (opts.body && !(opts.body instanceof FormData)) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    const r = await fetch(path, opts);
    const type = r.headers.get('content-type') || '';
    if (!r.ok) {
      let msg = r.statusText;
      try { const e = type.includes('json') ? await r.json() : { error: await r.text() }; msg = e.error || msg; } catch (_) {}
      throw new Error(msg);
    }
    return type.includes('json') ? r.json() : r;
  }
  function status(text, isError) { const el = $('wpPackStatus'); if (!el) return; el.textContent = text || ''; el.className = 'wp-status' + (isError ? ' error' : ''); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
  function comboText(combo) { return (combo || []).map(c => c || '?').join(''); }
  function badge(config) { return `<span class="wp-badge ${config === 'S' ? 's' : config === 'R' ? 'r' : 'unknown'}">${esc(config || '?')}</span>`; }

  function renderPackInfo() {
    const p = state.pack;
    if (!p) return;
    const ids = Object.keys(p.identity);
    $('wpPackInfo').innerHTML = `
      <div><b>Pack:</b> ${esc(p.material || 'same-format paper pack')} · <code>${esc(p.directory || p.source_label)}</code></div>
      <div><b>Plate capture:</b> ${esc(p.plate_capture)} · graph <code>${esc(p.plate_graph)}</code> · ${p.media[p.plate_capture].width}×${p.media[p.plate_capture].height} · sha256 <code>${p.media[p.plate_capture].photo_sha256.slice(0, 12)}…</code></div>
      <div class="wp-chips">${ids.map(c => `<span class="wp-chip">designated center <b>${esc(c)}</b> true identity ${badge(p.identity[c])}</span>`).join('')}</div>
      <div><b>Protected historical glyphs (馆藏点名旧楔记):</b></div>
      <ul>${p.protected_historical_glyphs.map(g => `<li><code>${esc(g.edge.join('–'))}</code> narrow@<b>${esc(g.narrow_at)}</b> · ${g.style === 'wedge' ? 'solid wedge 实楔' : 'hashed 虚楔'}</li>`).join('')}</ul>
      <div class="note">Full size: scale ${p.size_rules.full.scale}, min separation ${p.size_rules.full.minimum_separation_px}px · Classroom: scale ${p.size_rules.half.scale}, min ${p.size_rules.half.minimum_separation_px}px · ${esc(p.size_rules.half.resampling || '')}</div>
      ${p.reading_rule ? `<div class="note" style="margin-top:6px"><b>Work-card reading rule 读法：</b>${esc(p.reading_rule)}</div>` : ''}`;
  }

  function renderPlanner() {
    const p = state.pack;
    $('wpPlanner').innerHTML = Object.keys(p.identity).map(center => {
      const bonds = state.centers[center] || [];
      const options = bonds.map(b =>
        `<option value="${esc(b.bond_id)}">${esc(b.bond_id)} · ${esc(b.edge.join('–'))} (${esc(b.other_element)} ${esc(b.other_atom)}) · now ${esc(b.current_style)}</option>`).join('');
      return `<div class="wp-center-card" data-center="${esc(center)}">
        <div class="wp-center-head">Center ${esc(center)} ${badge(p.identity[center])}
          <span class="note">one mark only · narrow end fixed at ${esc(center)}</span></div>
        <div class="wp-planner-row">
          <select data-role="bond" data-center="${esc(center)}">${options}</select>
          <select data-role="style" data-center="${esc(center)}">
            <option value="wedge">solid wedge 实楔</option>
            <option value="hashed">hashed wedge 虚楔</option>
          </select>
        </div></div>`;
    }).join('');
    document.querySelectorAll('#wpPlanner select[data-role=bond]').forEach(sel => {
      sel.onchange = () => { state.assignments = null; };
    });
    document.querySelectorAll('#wpPlanner select[data-role=style]').forEach(sel => {
      sel.onchange = () => { state.assignments = null; };
    });
  }

  function collectAssignments() {
    return Object.keys(state.pack.identity).map(center => {
      const bondSel = document.querySelector(`#wpPlanner select[data-role=bond][data-center="${center}"]`);
      const styleSel = document.querySelector(`#wpPlanner select[data-role=style][data-center="${center}"]`);
      return { center, bond_id: bondSel.value, style: styleSel.value, narrow_at: center };
    });
  }
  function applyAssignmentsToPlanner(assignments) {
    for (const a of assignments) {
      const b = document.querySelector(`#wpPlanner select[data-role=bond][data-center="${a.center}"]`);
      const s = document.querySelector(`#wpPlanner select[data-role=style][data-center="${a.center}"]`);
      if (b) b.value = a.bond_id;
      if (s) s.value = a.style;
    }
  }

  function sepCell(sep) {
    if (!sep) return '—';
    return `${sep.narrowest_distance_px}px / req ${sep.required_min_separation_px} ` +
      (sep.all_pairs_pass ? '✅' : '❌') + (sep.any_merge ? ' 粘连!' : '');
  }

  function renderCandidateTable() {
    const rows = state.candidates;
    const html = `<table class="wp-table"><thead><tr>
      <th>#</th><th>Plan (center:bond:style)</th><th>Old marks kept</th><th>Full narrow</th><th>Full</th>
      <th>Half narrow</th><th>Half</th><th>Readback</th><th>Identity</th><th>Use</th></tr></thead><tbody>` +
      rows.map(r => `<tr class="${r.recommended ? 'recommended' : r.usable ? '' : 'infeasible'}">
        <td>${r.rank}</td><td><code>${esc(r.assignment_key)}</code></td>
        <td>${r.retention_count}/2 ${esc((r.retained_edges || []).map(e => e.join('–')).join(', '))}</td>
        <td>${r.full_narrowest_px}</td><td>${r.full_pass ? 'PASS' : 'FAIL'}</td>
        <td>${r.half_narrowest_px}</td><td>${r.half_pass ? 'PASS' : 'FAIL'}${r.half_any_merge ? '/merge' : ''}</td>
        <td>${comboText(r.stereo_combo)}</td><td>${r.identity_pass ? '✅' : '❌'}</td>
        <td><button data-key="${esc(r.assignment_key)}">Use plan</button></td></tr>`).join('') +
      '</tbody></table>';
    $('wpCandidateTable').innerHTML = html;
    $('wpCandidateTable').querySelectorAll('button[data-key]').forEach(btn => {
      btn.onclick = () => {
        const row = state.candidates.find(r => r.assignment_key === btn.dataset.key);
        applyAssignmentsToPlanner(row.assignment);
        runEvaluation();
      };
    });
  }

  function renderDecision(report) {
    const d = report.decision;
    const ok = d.usable;
    const el = $('wpDecision');
    el.className = 'wp-decision' + (ok ? '' : ' fail');
    el.textContent = (ok ? 'USABLE MASTER · 可用母版' : 'NOT USABLE · 未过门') + '\n' + d.reasons.join('\n');
  }

  function renderReport(report) {
    state.report = report;
    const st = report.stereo;
    let out = [];
    out.push('ASSIGNMENT ' + report.assignment_key);
    for (const c of Object.keys(st.reads)) {
      const r = st.reads[c];
      out.push(`  ${c}: CIP order ${(r.cip_priority_order || []).join('>')} -> parity ${r.config} ` +
        `(D=${r.chiral_volume}, steering=${r.steering_config}, agrees=${r.crosscheck_agrees}); identity card=${report.identity_card[c]} ` +
        `match=${report.stereo_matches_identity[c]}`);
    }
    for (const scale of ['full', 'half']) {
      const sep = report.separation[scale];
      out.push(`\n[${scale}] scale=${sep.scale} grid=${sep.grid_wh.join('x')} req>=${sep.required_min_separation_px} ` +
        `resampling=${sep.resampling} pass=${sep.all_pairs_pass} merge=${sep.any_merge}`);
      for (const p of sep.pairs) {
        out.push(`  ${p.pair.join(' vs ')} ${p.styles.join('/')}: d=${p.distance_px}px ` +
          `merged=${p.merged_components} pass=${p.passes} (dark px ${p.a_dark_pixels}/${p.b_dark_pixels})`);
      }
    }
    out.push(`\nHistorical retention ${report.historical.retention_count}/${report.historical.retention_total}:`);
    for (const h of report.historical.retained) out.push(`  KEPT ${JSON.stringify(h.glyph)}`);
    for (const h of report.historical.missing) out.push(`  MISSING ${JSON.stringify(h.glyph)}`);
    $('wpReport').textContent = out.join('\n');
    const assignments = encodeURIComponent(JSON.stringify(report.assignment));
    const bust = Date.now();
    $('wpSheetFull').src = `/api/wedge-proof/sheet?pack_id=${state.pack.pack_id}&assignment=${assignments}&scale=1&annotate=true&r=${bust}`;
    $('wpSheetHalf').src = `/api/wedge-proof/sheet?pack_id=${state.pack.pack_id}&assignment=${assignments}&scale=0.5&annotate=true&r=${bust}`;
    renderDecision(report);
  }

  async function loadPack(source) {
    status('Opening pack…');
    try {
      let data;
      if (source === 'zip' && $('wpPackZip').files.length) {
        const fd = new FormData();
        fd.append('pack', $('wpPackZip').files[0]);
        data = await api('/api/wedge-proof/open-pack', { method: 'POST', body: fd });
      } else {
        data = await api('/api/wedge-proof/open-pack', { method: 'POST', body: { source: source || 'practice' } });
      }
      state.pack = data.pack; state.centers = data.centers;
      renderPackInfo(); renderPlanner();
      await loadCandidates(true);
      await runEvaluation(true);
      await loadRecords();
      const count = (state.pack.return_captures || state.pack.returns || []).length;
      status(`Pack ${state.pack.plate_capture} opened · ${count} return papers indexed`);
    } catch (e) { status('Open pack failed: ' + e.message, true); }
  }

  async function loadCandidates(auto) {
    const data = await api('/api/wedge-proof/candidates', { method: 'POST', body: { pack_id: state.pack.pack_id } });
    state.candidates = data.candidates;
    state.recommendedKey = data.recommended_id;
    state.tradeoff = data.tradeoff;
    renderCandidateTable();
    const rec = state.candidates.find(r => r.assignment_key === data.recommended_id);
    if (rec) applyAssignmentsToPlanner(rec.assignment);
    if (!auto) status(`Enumerated ${state.candidates.length} legal plans; recommended ${data.recommended_id}`);
  }

  async function runEvaluation(silent) {
    if (!state.pack) return;
    const assignments = collectAssignments();
    state.assignments = assignments;
    if (!silent) status('Running full/half separation and stereo readback…');
    try {
      const data = await api('/api/wedge-proof/evaluate', { method: 'POST',
        body: { pack_id: state.pack.pack_id, assignments } });
      renderReport(data.report);
      if (!silent) status(data.report.decision.usable ? 'Checks pass — master is usable.' : 'Checks fail — inspect the report/table.');
    } catch (e) { if (!silent) status('Evaluate failed: ' + e.message, true); }
  }

  async function saveMaster() {
    if (!state.report) await runEvaluation();
    const assignments = state.assignments || collectAssignments();
    status('Saving master ledger + immutable BondCanvas finding…');
    try {
      const data = await api('/api/wedge-proof/save-master', { method: 'POST',
        body: { pack_id: state.pack.pack_id, assignments, tradeoff: state.tradeoff && state.assignments &&
          state.assignments.map(a => a.center + ':' + a.bond_id + ':' + a.style).join('|') === state.recommendedKey
          ? state.tradeoff : null } });
      status(`Master saved: ${data.master.id} · Finding ${data.finding_id} (reopen via Saved findings / records)`);
      await loadRecords();
      $('wpMasterList').value = data.master.id;
    } catch (e) { status('Save master failed: ' + e.message, true); }
  }

  function renderReturnList() {
    const list = $('wpReturnList');
    const captures = state.pack.return_captures || state.pack.returns || [];
    list.innerHTML = captures.map(name =>
      `<div class="wp-return-card"><div class="wp-return-head"><b>${esc(name)}</b>
        <button data-return="${esc(name)}">Analyze cues · 读回</button>
        <button class="wp-cue-btn" data-cue="${esc(name)}">Cue sheet PNG</button></div>
        <div class="note">returns-graph.bcg topology only · photo + paired support</div></div>`).join('');
    list.querySelectorAll('button[data-return]').forEach(b => b.onclick = () => analyzeReturn(b.dataset.return));
    list.querySelectorAll('button[data-cue]').forEach(b => b.onclick = () => cueSheet(b.dataset.cue));
  }

  function conclusionHtml(comp) {
    const cls = comp.registration === 'same_substance' ? 'same' :
      comp.registration === 'separate_other_stereo' ? 'separate' : 'candidate';
    return `<div class="wp-conclusion ${cls}"><b>${esc(comp.label)}</b><br>${esc(comp.conclusion)}</div>`;
  }

  function renderReturnDetail(name, data) {
    state.selectedReturn = name;
    const rr = data.return_read, comp = data.comparison;
    const centers = Object.keys(state.pack.identity);
    let rows = centers.map(c => {
      const it = rr.centers[c], pr = it.photo_reading, sr = it.support_reading, st = it.stereo_readback;
      return `<div class="wp-center-card"><div class="wp-center-head">${esc(c)} ${badge(st && st.config)}
        <span class="wp-badge ${pr.glyph_state === 'wedge' ? 's' : pr.glyph_state === 'hashed' ? 'r' : 'unknown'}">${esc(pr.glyph_state)}</span>
        <span class="note">${esc(it.evidence_tier)}</span></div>
        <div class="wp-evid">nomination <code>${esc(it.nomination.edge.join('–'))}</code> narrow@${esc(it.nomination.narrow_at)}` +
        (it.nomination.operator_override ? ' · <b>operator re-mark</b>' : '') + `<br>
        photo points: ink-control ${pr.control_dark}/${pr.ink_control.length} dark ·
        gap-test ${pr.gap_dark}/${pr.gap_test.length} dark · centerline ink runs ${pr.centerline_runs.runs} · max width ${pr.max_width_px}px ·
        geometry corroborates=${pr.geometry_corroborates}<br>
        support: ${esc(sr.mask_status)}${sr.state ? ' → ' + esc(sr.state) : ''}
        (control dark ${sr.control_dark}/9, gap dark ${sr.gap_dark}/9) · mask-missed points: ${it.mask_missed_points.length}</div></div>`;
    }).join('');
    const edgeOptions = (center) => (state.centers[center] || []).map(b =>
      `<option value="${esc(b.bond_id)}">${esc(b.bond_id)} ${esc(b.edge.join('–'))}</option>`).join('');
    $('wpReturnDetail').innerHTML = `
      <div class="wp-return-card"><div class="wp-return-head"><b>${esc(name)}</b>
        <span class="note">origin ${esc(rr.origin.photo)} · sha ${rr.origin.photo_sha256.slice(0, 10)}… · support ${esc(rr.origin.support || 'none')}</span></div>
        ${conclusionHtml(comp)}
        <div class="wp-pointgrid">${rows}</div>
        <div class="wp-row">
          <button id="wpSaveReturn">Save return record · 保存回片证据</button>
          <button class="wp-cue-btn" id="wpReturnCueImg">Show cue overlay sheet</button>
        </div>
        <div class="wp-recompute" id="wpRecomputeBox"><b>Re-select endpoints / pen type and recompute 改选可重算：</b>
          ${centers.map(c => `<label class="note">${c} edge
            <select data-rc-edge="${c}">${edgeOptions(c)}</select>
            style <select data-rc-style="${c}"><option value="">keep read</option><option value="wedge">solid</option><option value="hashed">hashed</option></select></label>`).join('')}
          <button id="wpRecomputeBtn">Recompute · 重算</button></div>
        <div class="wp-row"><button class="wp-cue-btn" id="wpToggleRecompute">Recompute with re-marked endpoints</button></div>
        <img id="wpCueImg" alt="cue overlay" style="width:100%;border:1px solid #ccd6d0;border-radius:6px;display:none"></div>`;
    $('wpSaveReturn').onclick = () => saveReturn(name, null);
    $('wpReturnCueImg').onclick = () => cueSheetInto(name, $('wpCueImg'));
    $('wpToggleRecompute').onclick = () => $('wpRecomputeBox').classList.toggle('open');
    $('wpRecomputeBtn').onclick = () => recomputeReturn(name);
  }

  function overridesFromBox() {
    const ov = {};
    for (const c of Object.keys(state.pack.identity)) {
      const edgeSel = document.querySelector(`[data-rc-edge="${c}"]`);
      const styleSel = document.querySelector(`[data-rc-style="${c}"]`);
      const bondId = edgeSel.value;
      const bond = (state.centers[c] || []).find(b => b.bond_id === bondId);
      const o = { edge: bond.edge, narrow_at: c };
      if (styleSel.value) o.style = styleSel.value;
      ov[c] = o;
    }
    return ov;
  }

  async function analyzeReturn(name, overrides) {
    status(`Reading ${name} cues on photo + support…`);
    try {
      const data = await api('/api/wedge-proof/returns/analyze', { method: 'POST',
        body: { pack_id: state.pack.pack_id, capture: name, overrides: overrides || null,
          master_id: $('wpMasterList').value || null } });
      renderReturnDetail(name, data);
      status(`${name}: ${data.comparison.label}`);
    } catch (e) { status('Return analysis failed: ' + e.message, true); }
  }

  async function saveReturn(name, overrides) {
    try {
      const data = await api('/api/wedge-proof/returns/save', { method: 'POST',
        body: { pack_id: state.pack.pack_id, capture: name, overrides, master_id: $('wpMasterList').value || null } });
      status(`Return record saved: ${data.return_record.id} · ${data.comparison.label}`);
      await loadRecords();
    } catch (e) { status('Save return failed: ' + e.message, true); }
  }

  async function recomputeReturn(name) {
    const overrides = overridesFromBox();
    const rec = await api(`/api/wedge-proof/returns/return-${name.replace('return-', '')}`).catch(() => null);
    const id = rec ? rec.return_record.id : `return-${name.replace('return-', '')}`;
    try {
      const data = await api(`/api/wedge-proof/returns/${encodeURIComponent(id)}/recompute`,
        { method: 'POST', body: { overrides } });
      renderReturnDetail(name, { return_read: data.return_record.evidence, comparison: data.comparison });
      status(`Recomputed ${name} with re-selected marks → ${data.comparison.label} (history appended)`);
      await loadRecords();
    } catch (e) { status('Recompute failed: ' + e.message, true); }
  }

  async function cueSheet(name) {
    const blob = await api('/api/wedge-proof/returns/cue-sheet', { method: 'POST',
      body: { pack_id: state.pack.pack_id, capture: name } });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = `${name}-cue-sheet.png`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }
  async function cueSheetInto(name, img) {
    const blob = await api('/api/wedge-proof/returns/cue-sheet', { method: 'POST',
      body: { pack_id: state.pack.pack_id, capture: name } });
    img.src = URL.createObjectURL(blob);
    img.style.display = 'block';
  }

  async function loadRecords() {
    if (!state.pack) return;
    const data = await api('/api/wedge-proof/records');
    const led = data.ledger;
    const ml = $('wpMasterList');
    const current = ml.value;
    ml.innerHTML = '<option value="">(latest recommended)</option>' +
      (led.masters || []).map(m => `<option value="${esc(m.id)}">${esc(m.id)} · ${comboText(m.combo)} · kept ${esc(m.retention)}</option>`).join('');
    if (current) ml.value = current;
    $('wpRecordList').innerHTML = (led.masters || []).map(m =>
      `<button class="item wp-rec" data-master="${esc(m.id)}">Master ${esc(m.id)} — combo ${comboText(m.combo)} · identity ${m.identity_pass ? '✓' : '✗'} · old marks ${esc(m.retention)} · half min ${m.half_narrowest_px}px · finding ${esc((m.finding_id || '').slice(0, 8))}</button>`).join('') +
      (led.returns || []).map(r =>
        `<button class="item wp-rec" data-return-rec="${esc(r.id)}">Return ${esc(r.capture)} — ${esc(r.label)} · combo ${comboText(r.combo)}</button>`).join('');
    $('wpRecordList').querySelectorAll('button[data-master]').forEach(b => b.onclick = () => reopenMaster(b.dataset.master));
    $('wpRecordList').querySelectorAll('button[data-return-rec]').forEach(b => b.onclick = () => reopenReturn(b.dataset.returnRec));
    renderReturnList();
  }

  async function reopenMaster(id) {
    const data = await api(`/api/wedge-proof/masters/${encodeURIComponent(id)}`);
    const m = data.master;
    state.pack = state.pack || { pack_id: m.pack_id };
    if (!state.centers || !Object.keys(state.centers).length) {
      const open = await api('/api/wedge-proof/open-pack', { method: 'POST', body: { source: 'practice' } });
      state.pack = open.pack; state.centers = open.centers; renderPackInfo(); renderPlanner();
    }
    applyAssignmentsToPlanner(m.assignment);
    state.report = { assignment_key: m.assignment_key, assignment: m.assignment, stereo: m.stereo,
      identity_card: m.identity_card, stereo_matches_identity: m.identity_pass ? Object.fromEntries(Object.keys(m.identity_card).map(c => [c, true])) : {},
      separation: m.separation, decision: m.decision, historical: m.historical };
    renderReport(state.report);
    $('wpMasterList').value = id;
    status(`Reopened master ${id} (finding ${m.bondcanvas && m.bondcanvas.finding_id})`);
  }

  async function reopenReturn(id) {
    const data = await api(`/api/wedge-proof/returns/${encodeURIComponent(id)}`);
    const rec = data.return_record;
    if (!state.pack) {
      const open = await api('/api/wedge-proof/open-pack', { method: 'POST', body: { source: 'practice' } });
      state.pack = open.pack; state.centers = open.centers; renderPackInfo(); renderPlanner();
    }
    renderReturnDetail(rec.capture, { return_read: rec.evidence, comparison: rec.comparison });
    if (rec.cue_sheet) $('wpCueImg').src = `/api/wedge-proof/sheet-file?path=${encodeURIComponent(rec.cue_sheet)}`;
    status(`Reopened return record ${id}`);
  }

  // ---- wiring ----
  $('wpLoadPractice').onclick = () => loadPack('practice');
  $('wpLoadZip').onclick = () => loadPack('zip');
  $('wpRun').onclick = () => runEvaluation(false);
  $('wpSaveMaster').onclick = saveMaster;
  $('wpReopenMaster').onclick = () => { const id = $('wpMasterList').value; if (id) reopenMaster(id); else status('Choose a saved master first.', true); };
  const entry = $('wpOpenEntry');
  if (entry) entry.onclick = () => { const panel = $('wedgeProofPanel'); panel.open = true; panel.scrollIntoView({ behavior: 'smooth', block: 'start' }); };

  // Auto-load the bundled practice pack when the server has it (this workspace).
  loadPack('practice').catch(e => status('Practice pack not auto-loaded: ' + e.message + ' — use Load or ZIP.', true));
})();
