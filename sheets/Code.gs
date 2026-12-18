// Google Apps Script: receives attempts from the Accent Coach backend and appends them to three tabs
// of the spreadsheet this script is bound to: Attempts (one row per take), Sounds (one row per sound),
// Ear (one row per listening-quiz answer).
const TABS = {
  Attempts: ['attempt_id', 'time', 'mode', 'text', 'overall', 'phonemes', 'stress', 'intonation', 'focus', 'missed'],
  Sounds: ['attempt_id', 'time', 'word', 'target', 'heard', 'result', 'position', 'group'],
  Ear: ['time', 'pair', 'played', 'picked', 'correct'],
};

function append_(name, rows) {
  if (!rows || !rows.length) return;
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName(name) || ss.insertSheet(name);
  const cols = TABS[name];
  if (sh.getLastRow() === 0) sh.appendRow(cols);
  sh.getRange(sh.getLastRow() + 1, 1, rows.length, cols.length)
    .setValues(rows.map(r => cols.map(c => r[c] ?? '')));
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const data = JSON.parse(e.postData.contents);
    if (data.attempt) append_('Attempts', [data.attempt]);
    append_('Sounds', data.sounds);
    append_('Ear', data.ear);
    return ContentService.createTextOutput('ok');
  } finally {
    lock.releaseLock();
  }
}
