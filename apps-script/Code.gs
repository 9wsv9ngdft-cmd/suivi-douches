/**
 * Suivi Douches : la base partagée de la famille, dans un Google Sheet.
 * À coller dans Extensions → Apps Script du Google Sheet, puis
 * Déployer → Nouveau déploiement → Application Web
 *   - Exécuter en tant que : Moi
 *   - Qui a accès : Tout le monde
 * Garde la CLE pour toi et ta famille : elle protège les données.
 */
const CLE = 'METS-TA-CLE-ICI'; // remplace par une clé secrète (ne la publie pas sur GitHub)

const COLS = ['id', 'date', 'personne', 'who', 'start', 'end', 'bathMs', 'waterMs', 'mode', 'liters', 'cost', 'demo'];
const ENTETES = ['id', 'Date', 'Personne', 'id_personne', 'debut_ms', 'fin_ms', 'salle_de_bain_ms', 'eau_ms', 'Mode', 'Litres', 'Coût (€)', 'Exemple'];

function feuille_(nom, entetes) {
  const ss = SpreadsheetApp.getActive();
  let f = ss.getSheetByName(nom);
  if (!f) {
    f = ss.insertSheet(nom);
    if (entetes) { f.appendRow(entetes); f.setFrozenRows(1); }
  }
  return f;
}

function etat_() {
  const p = feuille_('passages', ENTETES);
  const v = p.getDataRange().getValues();
  v.shift();
  const sess = v.filter(r => r[0]).map(r => ({
    id: String(r[0]), who: String(r[3]), start: Number(r[4]), end: Number(r[5]),
    bathMs: Number(r[6]), waterMs: Number(r[7]), mode: String(r[8]),
    liters: Number(r[9]), cost: Number(r[10]), demo: r[11] === true || r[11] === 'TRUE'
  }));
  const e = feuille_('etat');
  const cfg = e.getRange('A1').getValue();
  const act = e.getRange('A2').getValue();
  return { cfg: cfg ? JSON.parse(cfg) : null, act: act ? JSON.parse(act) : {}, sess: sess };
}

function ligne_(s) {
  return [s.id, new Date(s.start), s.name || s.who, s.who, s.start, s.end, s.bathMs, s.waterMs, s.mode, s.liters, s.cost, !!s.demo];
}

function appliquer_(o) {
  const e = feuille_('etat');
  if (o.op === 'setCfg') {
    e.getRange('A1').setValue(JSON.stringify(o.cfg));
  } else if (o.op === 'setAct') {
    const a = JSON.parse(e.getRange('A2').getValue() || '{}');
    if (o.a) a[o.mid] = o.a; else delete a[o.mid];
    e.getRange('A2').setValue(JSON.stringify(a));
  } else if (o.op === 'add' || o.op === 'addMany') {
    const p = feuille_('passages', ENTETES);
    const lignes = (o.list || [o.s]).map(ligne_);
    if (lignes.length) p.getRange(p.getLastRow() + 1, 1, lignes.length, COLS.length).setValues(lignes);
  } else if (o.op === 'del' || o.op === 'delMany') {
    const ids = new Set(o.ids || [o.id]);
    const p = feuille_('passages', ENTETES);
    const n = p.getLastRow();
    if (n < 2) return;
    const v = p.getRange(1, 1, n, 1).getValues();
    for (let i = v.length - 1; i >= 1; i--) if (ids.has(String(v[i][0]))) p.deleteRow(i + 1);
  }
}

function sortie_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function doGet(e) {
  if ((e.parameter.k || '') !== CLE) return sortie_({ error: 'cle' });
  return sortie_(etat_());
}

function doPost(e) {
  const b = JSON.parse(e.postData.contents);
  if (b.k !== CLE) return sortie_({ error: 'cle' });
  const verrou = LockService.getScriptLock();
  verrou.waitLock(15000);
  try { appliquer_(b.op); } finally { verrou.releaseLock(); }
  return sortie_(etat_());
}
