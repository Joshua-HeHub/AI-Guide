import assert from 'node:assert/strict';
import test from 'node:test';
import vm from 'node:vm';
import {
  buildAttachScreenshotSnippet,
  buildFillIssueNotesSnippet,
  buildOneShotNoteSnippet,
  buildSubmitIssueNotesSnippet,
  buildVerifyIssueJournalSnippet,
} from './redmine-browser-snippets.mjs';

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

function pageWith(document, pathname = '/issues/32231') {
  return {
    goto: async () => {},
    evaluate: async (operation, argument) => {
      const callback = vm.runInNewContext(`(${operation.toString()})`, {
        document, location: { pathname },
        Event: class { constructor(type) { this.type = type; } },
      });
      return callback(argument);
    },
  };
}

test('missing notes field is an error, not a successful no-op', async () => {
  const page = pageWith({ getElementById: () => null });
  await assert.rejects(new AsyncFunction('page', 'noteContent', buildFillIssueNotesSnippet())(
    page, 'Approved note',
  ), /missing/i);
});

test('fill requires nonempty approved text', async () => {
  const page = pageWith({ getElementById: () => ({ dispatchEvent() {} }) });
  await assert.rejects(new AsyncFunction('page', 'noteContent', buildFillIssueNotesSnippet())(
    page, '   ',
  ), /empty/i);
});

test('fill preserves the approved text and dispatches input/change', async () => {
  const events = [];
  const field = { value: '', dispatchEvent(event) { events.push(event.type); } };
  const page = pageWith({ getElementById: () => field });
  await new AsyncFunction('page', 'noteContent', buildFillIssueNotesSnippet())(
    page, 'First line\n\nSecond line',
  );
  assert.equal(field.value, 'First line\n\nSecond line');
  assert.deepEqual(events, ['input', 'change']);
});

test('journal verification searches all entries, independent of display order', async () => {
  for (const texts of [
    ['Earlier note', 'header Approved note footer'],
    ['header Approved note footer', 'Earlier note'],
  ]) {
    const page = pageWith({ querySelectorAll: () => texts.map(textContent => ({ textContent })) });
    const result = await new AsyncFunction('page', 'noteContent', 'issueId',
      buildVerifyIssueJournalSnippet())(page, 'Approved note', 32231);
    assert.equal(result.verified, true);
    assert.equal(result.matchingJournals, 1);
  }
});

test('readable page or matching prefix does not prove complete note saved', async () => {
  const page = pageWith({ querySelectorAll: () => [{ textContent: 'Approved note prefix only' }] });
  await assert.rejects(new AsyncFunction('page', 'noteContent', 'issueId',
    buildVerifyIssueJournalSnippet())(page, 'Approved note prefix only but missing the rest', 32231),
  /verify|saved|match/i);
});

test('journal verification rejects a different issue', async () => {
  const page = pageWith({ querySelectorAll: () => [{ textContent: 'Approved note' }] }, '/issues/31105');
  await assert.rejects(new AsyncFunction('page', 'noteContent', 'issueId',
    buildVerifyIssueJournalSnippet())(page, 'Approved note', 32231), /issue|target/i);
});

test('duplicate notes cannot be reported as a clean single submission', async () => {
  const page = pageWith({ querySelectorAll: () => [
    { textContent: 'Approved note' }, { textContent: 'Approved note' },
  ] });
  await assert.rejects(new AsyncFunction('page', 'noteContent', 'issueId',
    buildVerifyIssueJournalSnippet())(page, 'Approved note', 32231), /duplicate|once|single/i);
});

test('submission waits for response and uses native form submission', () => {
  const snippet = buildSubmitIssueNotesSnippet();
  assert.match(snippet, /waitForResponse/);
  assert.match(snippet, /requestSubmit/);
  assert.match(snippet, /expectedNote/);
  assert.doesNotThrow(() => new AsyncFunction('page', 'noteContent', 'issueId', snippet));
});

test('one shot has an already-saved branch and no invented navigation helper', () => {
  const snippet = buildOneShotNoteSnippet();
  assert.match(snippet, /alreadySaved/);
  assert.doesNotMatch(snippet, /navigate_page/);
  assert.doesNotThrow(() => new AsyncFunction('page', 'noteContent', 'issueId', snippet));
});

test('attachment helper cannot post a hardcoded issue or sample comment', () => {
  const snippet = buildAttachScreenshotSnippet();
  assert.doesNotMatch(snippet, /31105|h2\. 标题|说明文字/);
  assert.match(snippet, /res\.ok|response\.ok/);
});