#!/usr/bin/env node
/* Joi Daily Scripts helper. Uses the app's own brand.js (prompts, normalizers, dates), so what this writes is exactly
   what the app's "Plan this week" / "Write this script" / "Write today's 3 scripts" buttons would write.

   node daily.js tasks  <brand.js> <dataDir>                 -> prints JSON: what is missing today + the prompts
   node daily.js plan   <brand.js> <dataDir> <answer.json>   -> writes <dataDir>/out/weeks/<weekOf>.json
   node daily.js script <brand.js> <dataDir> <answer.json> <taskId>  -> writes <dataDir>/out/scripts/<id>.json (1 or more)

   <dataDir> holds the app's documents as JSON files (any nesting), e.g. from ArtifactData list with out_dir:
   .../scripts/<id>.json, .../weeks/<monday>.json, .../meta/settings.json. A file may be the document itself or
   {id, data, ...}. Nothing here talks to the network. */
'use strict';
const fs = require('fs');
const path = require('path');

const [, , cmd, brandPath, dataDir, answerPath, taskId] = process.argv;
if (!cmd || !brandPath || !dataDir) { console.error('usage: see header'); process.exit(2); }

// Load brand.js as the browser would.
global.window = global;
require(path.resolve(brandPath));
const J = global.JCE, U = J.util;

function walk(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) { if (e.name !== 'out') walk(p, out); } else if (e.name.endsWith('.json')) out.push(p);
  }
  return out;
}
function load() {
  const data = { scripts: {}, weeks: {}, meta: {} };
  for (const f of walk(dataDir)) {
    const parts = f.split(path.sep);
    const col = parts[parts.length - 2];
    if (!(col in data)) continue;
    let o; try { o = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { continue; }
    const id = (o && o.id) || path.basename(f, '.json');
    const doc = o && o.data && typeof o.data === 'object' ? o.data : o;
    data[col][id] = Object.assign({}, doc, { id });
  }
  // A plan or script made earlier in this same run counts too.
  for (const col of ['scripts', 'weeks']) {
    const d = path.join(dataDir, 'out', col);
    if (!fs.existsSync(d)) continue;
    for (const f of fs.readdirSync(d)) {
      const doc = JSON.parse(fs.readFileSync(path.join(d, f), 'utf8'));
      data[col][path.basename(f, '.json')] = Object.assign({}, doc, { id: path.basename(f, '.json') });
    }
  }
  return data;
}
function writeOut(col, id, doc) {
  const d = path.join(dataDir, 'out', col);
  fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(d, id + '.json'), JSON.stringify(doc, null, 2));
  return path.join(d, id + '.json');
}
function readAnswer() {
  let t = fs.readFileSync(answerPath, 'utf8').trim();
  const m = t.match(/```(?:json)?\s*([\s\S]*?)```/); if (m) t = m[1].trim();
  const a = t.indexOf('{'), b = t.lastIndexOf('}');
  if (a < 0 || b < a) throw new Error('answer has no JSON object');
  return JSON.parse(t.slice(a, b + 1));
}

const today = U.todayET();
const weekOf = U.mondayOf(today);
const data = load();
const settings = J.settings(data.meta.settings);
const scripts = Object.values(data.scripts);
const recent = scripts.slice().sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0)).slice(0, 25).map(s => s.title);
const week = data.weeks[weekOf];
const rowsToday = ((week && week.rows) || []).filter(r => r.date === today);
const byRow = {};
scripts.forEach(s => { if (s.rowId) byRow[s.rowId] = s; });
const scriptsToday = scripts.filter(s => s.date === today && s.status !== 'skipped');

if (cmd === 'tasks') {
  const tasks = [];
  if (!week || !(week.rows || []).length) {
    tasks.push({ id: 'plan', kind: 'plan', prompt: J.prompts.planWeek({ weekOf, today, settings, notes: '', recent }) });
  } else if (rowsToday.length) {
    rowsToday.filter(r => !byRow[r.id]).forEach(r => tasks.push({ id: 'row:' + r.id, kind: 'row', title: r.title, prompt: J.prompts.scriptFromRow(r, today) }));
  } else if (scriptsToday.length < 3) {
    tasks.push({ id: 'today', kind: 'today', count: 3 - scriptsToday.length, prompt: J.prompts.todayScripts({ today, settings, recent, count: 3 - scriptsToday.length }) });
  }
  console.log(JSON.stringify({ today, weekOf, perDay: settings.perDay, weekPlanned: !!(week && (week.rows || []).length), rowsToday: rowsToday.length, scriptsToday: scriptsToday.length, tasks }, null, 2));
} else if (cmd === 'plan') {
  const plan = U.normalizePlan(readAnswer(), weekOf, settings.perDay);
  if (!plan.rows.length) throw new Error('plan has no usable rows');
  const f = writeOut('weeks', weekOf, { weekOf, rows: plan.rows, recordFirst: plan.recordFirst, notes: '', plannedAt: Date.now(), plannedBy: 'daily routine' });
  console.log(JSON.stringify({ ok: true, weekOf, rows: plan.rows.length, file: f }));
} else if (cmd === 'script') {
  const ans = readAnswer();
  const files = [];
  const save = (raw, base, extra) => {
    const id = U.uid('s');
    const doc = Object.assign(U.normalizeScript(raw, base), { status: 'ready', createdAt: Date.now(), createdDate: today, by: 'daily routine' }, extra);
    if (!doc.hook && !(doc.beats || []).length) throw new Error('script has no hook and no beats');
    files.push({ id, title: doc.title, file: writeOut('scripts', id, doc) });
  };
  if (taskId && taskId.startsWith('row:')) {
    const row = rowsToday.find(r => 'row:' + r.id === taskId);
    if (!row) throw new Error('no row ' + taskId + ' today');
    if (byRow[row.id]) { console.log(JSON.stringify({ ok: true, skipped: 'script exists' })); process.exit(0); }
    save(ans, row, { rowId: row.id, date: row.date, time: row.time });
  } else if (taskId === 'today') {
    const list = Array.isArray(ans.scripts) ? ans.scripts : ans.hook ? [ans] : [];
    if (!list.length) throw new Error('answer has no scripts');
    const used = new Set(scriptsToday.map(s => s.time));
    const free = J.TIMES.filter(t => !used.has(t));
    list.slice(0, Math.max(0, 3 - scriptsToday.length)).forEach((s, i) => save(s, null, { date: today, time: free[i] || '', createdAt: Date.now() + i }));
  } else throw new Error('unknown task ' + taskId);
  console.log(JSON.stringify({ ok: true, written: files }, null, 2));
} else { console.error('unknown command ' + cmd); process.exit(2); }
