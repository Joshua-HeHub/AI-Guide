#!/usr/bin/env node

const REDMINE_BASE_URL = 'https://203.0.113.10:8443';

function indent(lines, spaces = 2) {
  const prefix = ' '.repeat(spaces);
  return lines.map((line) => `${prefix}${line}`).join('\n');
}

export function buildIssueUrl(issueIdExpression = 'issueId') {
  return `${REDMINE_BASE_URL}/issues/${issueIdExpression}`;
}

export function buildFillIssueNotesSnippet(noteExpression = 'noteContent') {
  return [
    'await page.evaluate((text) => {',
    indent([
      'if (typeof text !== "string" || !text.trim()) throw new Error("Approved note is empty");',
      "const ta = document.getElementById('issue_notes');",
      'if (!ta) throw new Error("Issue notes field missing");',
      '',
      'ta.value = text;',
      "ta.dispatchEvent(new Event('input', { bubbles: true }));",
      "ta.dispatchEvent(new Event('change', { bubbles: true }));",
    ]),
    `}, ${noteExpression});`,
  ].join('\n');
}

export function buildSubmitIssueNotesSnippet(
  formSelector = 'form#issue-form, form.edit_issue',
  noteExpression = 'noteContent',
  issueIdExpression = 'issueId',
) {
  return [
    `const expectedIssue = String(${issueIdExpression});`,
    `const expectedNote = ${noteExpression};`,
    'if (!/^\\d+$/.test(expectedIssue)) throw new Error("Explicit issue ID required");',
    'if (typeof expectedNote !== "string" || !expectedNote.trim()) throw new Error("Approved note is empty");',
    'const [redmineResponse] = await Promise.all([',
    indent([
      'page.waitForResponse(response => response.request().method() === "POST"',
      '  && new URL(response.url()).pathname === `/issues/${expectedIssue}`, { timeout: 20000 }),',
      'page.evaluate(({ selector, expectedIssue, expectedNote }) => {',
      indent([
        'const form = document.querySelector(selector);',
        'if (!form) throw new Error("Issue form missing");',
        'const action = new URL(form.action, location.href);',
        'if (action.origin !== location.origin || action.pathname !== `/issues/${expectedIssue}`)',
        '  throw new Error("Issue form target mismatch");',
        'const notes = form.querySelector("textarea[name=\\\"issue[notes]\\\"]");',
        'if (!notes || notes.value !== expectedNote) throw new Error("Note differs from approved content");',
        'const submit = form.querySelector("input[type=submit], button[type=submit]");',
        'if (!submit) throw new Error("Issue submit button missing");',
        'if (form.requestSubmit) form.requestSubmit(submit); else submit.click();',
      ]),
      `}, { selector: ${JSON.stringify(formSelector)}, expectedIssue, expectedNote }),`,
    ]),
    ']);',
    'if (redmineResponse.status() < 200 || redmineResponse.status() >= 400)',
    '  throw new Error("Note POST not confirmed; read back before any retry");',
  ].join('\n');
}

export function buildVerifyIssueJournalSnippet(
  noteExpression = 'noteContent', issueIdExpression = 'issueId',
) {
  return [
    `const journalIssue = String(${issueIdExpression});`,
    'if (!/^\\d+$/.test(journalIssue)) throw new Error("Explicit issue ID required");',
    `await page.goto(${JSON.stringify(REDMINE_BASE_URL)} + '/issues/' + journalIssue);`,
    'return await page.evaluate(({ expectedIssue, expectedNote }) => {',
    indent([
      'if (location.pathname !== `/issues/${expectedIssue}`) throw new Error("Issue readback target mismatch");',
      'if (typeof expectedNote !== "string" || !expectedNote.trim()) throw new Error("Expected note is empty");',
      'const normalize = text => text.replace(/\\s+/g, " ").trim();',
      'const journals = Array.from(document.querySelectorAll(".journal"));',
      'const matching = journals.filter(journal => normalize(journal.textContent).includes(normalize(expectedNote)));',
      'if (matching.length > 1) throw new Error("Duplicate note; expected a single saved journal");',
      'if (matching.length !== 1) throw new Error("Complete note not verified as saved");',
      'return { verified: true, matchingJournals: matching.length, count: journals.length };',
    ]),
    `}, { expectedIssue: journalIssue, expectedNote: ${noteExpression} });`,
  ].join('\n');
}

export function buildUploadScreenshotSnippet() {
  return [
    "const buf = await page.screenshot({ type: 'png', fullPage: false });",
    "const base64 = buf.toString('base64');",
    '',
    'const uploadResult = await page.evaluate(async (b64) => {',
    indent([
      "const authToken = document.querySelector('input[name=\"authenticity_token\"]')?.value;",
      '',
      'const binary = atob(b64);',
      'const bytes = new Uint8Array(binary.length);',
      'for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);',
      "const blob = new Blob([bytes], { type: 'application/octet-stream' });",
      '',
      "const res = await fetch('/uploads.js', {",
      indent([
        "method: 'POST',",
        'headers: {',
        indent([
          "'Content-Type': 'application/octet-stream',",
          "'X-CSRF-Token': authToken,",
          "'X-Requested-With': 'XMLHttpRequest',",
          "'Accept': 'application/json, text/javascript, */*'",
        ]),
        '},',
        'body: blob,',
        "credentials: 'include'",
      ]),
      '});',
      '',
      'if (!res.ok) throw new Error("Screenshot upload failed; no issue update was sent");',
      'return { status: res.status, body: await res.text() };',
    ]),
    '}, base64);',
  ].join('\n');
}

export function buildParseUploadTokenSnippet() {
  return [
    "const tokenMatch = uploadResult.body.match(/\\.val\\('([^']+)'\\)/);",
    'const uploadToken = tokenMatch?.[1];',
    'const attachId = uploadToken?.split(\'.\')[0];',
  ].join('\n');
}

export function buildAttachScreenshotSnippet({
  issueIdExpression = 'issueId',
  tokenExpression = 'uploadToken',
  filenameExpression = "'screenshot.png'",
  noteExpression = 'noteContent',
} = {}) {
  return [
    'await page.evaluate(async ({ token, fname, note, issueId }) => {',
    indent([
      'if (!/^\\d+$/.test(String(issueId)) || location.pathname !== `/issues/${issueId}`)',
      '  throw new Error("Attachment issue target mismatch");',
      'if (!token || typeof note !== "string" || !note.trim()) throw new Error("Approved attachment input missing");',
      "const authToken = document.querySelector('input[name=\"authenticity_token\"]')?.value;",
      'if (!authToken) throw new Error("Issue form token missing");',
      '',
      'const formData = new FormData();',
      'formData.append(\'authenticity_token\', authToken);',
      'formData.append(\'issue[notes]\', note);',
      'formData.append(\'attachments[0][token]\', token);',
      'formData.append(\'attachments[0][filename]\', fname);',
      'formData.append(\'attachments[0][content_type]\', \'image/png\');',
      "formData.append('_method', 'put');",
      '',
      'const response = await fetch(`/issues/${issueId}`, {',
      indent([
        "method: 'POST',",
        "headers: { 'X-CSRF-Token': authToken },",
        'body: formData,',
        "credentials: 'include',",
        "redirect: 'follow'",
      ]),
      '});',
      'if (!response.ok) throw new Error("Attachment update not confirmed; read back before retry");',
    ]),
    `}, { token: ${tokenExpression}, fname: ${filenameExpression}, note: ${noteExpression}, issueId: ${issueIdExpression} });`,
  ].join('\n');
}

export function buildOneShotNoteSnippet({
  issueIdExpression = 'issueId',
  noteExpression = 'noteContent',
  formSelector = 'form.edit_issue',
} = {}) {
  return [
    `const draftIssue = String(${issueIdExpression});`,
    `const draftNote = ${noteExpression};`,
    'if (!/^\\d+$/.test(draftIssue) || typeof draftNote !== "string" || !draftNote.trim())',
    '  throw new Error("Explicit issue ID and approved note required");',
    `await page.goto(${JSON.stringify(REDMINE_BASE_URL)} + '/issues/' + draftIssue);`,
    'const alreadySaved = await page.evaluate(({ issue, note }) => {',
    indent([
      'if (location.pathname !== `/issues/${issue}`) throw new Error("Issue target mismatch");',
      'const normalize = text => text.replace(/\\s+/g, " ").trim();',
      'const matches = Array.from(document.querySelectorAll(".journal"))',
      '  .filter(journal => normalize(journal.textContent).includes(normalize(note)));',
      'if (matches.length > 1) throw new Error("Duplicate note already present; no update sent");',
      'return matches.length === 1;',
    ]),
    '}, { issue: draftIssue, note: draftNote });',
    'if (alreadySaved) return { verified: true, alreadySaved: true };',
    `await page.goto(${JSON.stringify(REDMINE_BASE_URL)} + '/issues/' + draftIssue + '/edit');`,
    '',
    buildFillIssueNotesSnippet(noteExpression),
    '',
    buildSubmitIssueNotesSnippet(formSelector, noteExpression, issueIdExpression),
    '',
    buildVerifyIssueJournalSnippet(noteExpression, issueIdExpression),
  ].join('\n');
}

export function buildSnippet(name, options = {}) {
  switch (name) {
    case 'fill-note':
      return buildFillIssueNotesSnippet(options.noteExpression);
    case 'submit-note':
      return buildSubmitIssueNotesSnippet(options.formSelector, options.noteExpression, options.issueIdExpression);
    case 'verify-journal':
      return buildVerifyIssueJournalSnippet(options.noteExpression, options.issueIdExpression);
    case 'upload-screenshot':
      return buildUploadScreenshotSnippet();
    case 'parse-upload-token':
      return buildParseUploadTokenSnippet();
    case 'attach-screenshot':
      return buildAttachScreenshotSnippet(options);
    case 'one-shot-note':
      return buildOneShotNoteSnippet(options);
    default:
      throw new Error(`Unknown snippet name: ${name}`);
  }
}

function printHelp() {
  const lines = [
    'Usage: node redmine-browser-snippets.mjs <snippet-name>',
    '',
    'Available snippets:',
    '  fill-note',
    '  submit-note',
    '  verify-journal',
    '  upload-screenshot',
    '  parse-upload-token',
    '  attach-screenshot',
    '  one-shot-note',
  ];
  console.log(lines.join('\n'));
}

const isMainModule = process.argv[1] && process.argv[1].endsWith('redmine-browser-snippets.mjs');

if (isMainModule) {
  const snippetName = process.argv[2];
  if (!snippetName || snippetName === 'help' || snippetName === '--help' || snippetName === '-h') {
    printHelp();
  } else {
    try {
      console.log(buildSnippet(snippetName));
    } catch (error) {
      console.error(error.message);
      process.exitCode = 1;
    }
  }
}