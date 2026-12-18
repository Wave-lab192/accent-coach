// Google Apps Script: receives one attempt per POST from the Accent Coach backend
// and appends it to the "Attempts" tab of the spreadsheet this script is bound to.
const COLS = ['time', 'text', 'overall', 'phonemes', 'stress', 'intonation', 'issues'];

function doPost(e) {
  const row = JSON.parse(e.postData.contents);
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const sh = ss.getSheetByName('Attempts') || ss.insertSheet('Attempts');
  if (sh.getLastRow() === 0) sh.appendRow(COLS);
  sh.appendRow(COLS.map(c => row[c] ?? ''));
  return ContentService.createTextOutput('ok');
}
