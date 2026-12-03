#!/usr/bin/env node
'use strict';

function pad(value) {
  return String(value).padStart(2, '0');
}

// Returns the next Friday strictly after the supplied local date.
function nextFriday(input = new Date()) {
  const date = new Date(input);
  if (Number.isNaN(date.getTime())) throw new TypeError('Invalid date');
  date.setHours(0, 0, 0, 0);
  let delta = (5 - date.getDay() + 7) % 7;
  if (delta === 0) delta = 7;
  date.setDate(date.getDate() + delta);
  return `${date.getFullYear()}/${pad(date.getMonth() + 1)}/${pad(date.getDate())}`;
}

function sheetName(issueNumber, keyword) {
  const value = `${issueNumber}-${keyword}`
    .replace(/[\\/:?*\[\]]/g, '-')
    .trim();
  if (!value || value.length > 31) throw new RangeError('Invalid or overlong sheet name');
  return value;
}

function internalHyperlink(sheet, displayText) {
  const escapedSheet = String(sheet).replace(/'/g, "''");
  const escapedText = String(displayText).replace(/"/g, '""');
  return `=HYPERLINK("#'${escapedSheet}'!A1","${escapedText}")`;
}

function clearContentRange(lastColumn, lastRow, firstColumn = 'M', firstRow = 2) {
  if (!/^[A-Z]+$/.test(lastColumn) || !Number.isInteger(lastRow) || lastRow < firstRow) {
    throw new TypeError('Invalid used range');
  }
  return `${firstColumn}${firstRow}:${lastColumn}${lastRow}`;
}

function statusForProjects(allProjectsChecked, unresolvedProjects = []) {
  if (!allProjectsChecked || unresolvedProjects.length > 0) return '排查中';
  return '已完成';
}

function validateRecord(record) {
  const required = ['issueNumber', 'keyword', 'projects', 'reporter', 'startDate', 'documentLink', 'impact', 'description', 'status'];
  const missing = required.filter(key => record[key] === undefined || record[key] === '');
  if (missing.length) throw new TypeError(`Missing fields: ${missing.join(', ')}`);
  if (record.status === '已完成' && record.allProjectsChecked !== true) {
    throw new Error('Cannot mark completed before all affected projects are checked');
  }
  return true;
}

module.exports = {
  nextFriday,
  sheetName,
  internalHyperlink,
  clearContentRange,
  statusForProjects,
  validateRecord,
};

if (require.main === module) {
  const [command, ...args] = process.argv.slice(2);
  if (command === 'next-friday') console.log(nextFriday(args[0] ? new Date(args[0]) : new Date()));
  else if (command === 'sheet-name') console.log(sheetName(args[0], args[1]));
  else if (command === 'hyperlink') console.log(internalHyperlink(args[0], args[1]));
  else if (command === 'clear-range') console.log(clearContentRange(args[0], Number(args[1])));
  else throw new Error('Unknown command');
}
