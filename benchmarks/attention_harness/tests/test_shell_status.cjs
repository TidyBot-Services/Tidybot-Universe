// The cover and Memory task rail (shell.js) use the same run status words and attempt counts as the main UI's task list.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const shell = require('../ui/shell.js');

test('run outcomes use the main UI words', () => {
  const cases = [
    [{state: 'completed', solved: true}, ['ok', 'Solved']],
    [{state: 'completed', solved: false}, ['bad', 'Not solved']],
    [{state: 'completed', all_failed: true}, ['bad', 'Failed']],
    [{state: 'needs_review', system: true}, ['bad', 'System problem']],
    [{state: 'needs_review'}, ['', 'Needs review']],
    [{state: 'condition_invalid'}, ['bad', 'Condition invalid']],
    [{state: 'cancelled'}, ['', 'Stopped']],
    [{state: 'running'}, ['run', 'Running']],
  ];
  for (const [row, expected] of cases) assert.deepEqual(shell.outcome(row), expected, JSON.stringify(row));
});

test('submissions count runs out of the limit, like the main UI badge', () => {
  assert.equal(shell.attemptsText({state: 'needs_review', attempts: 0, attempts_limit: 5}), '0/5 submissions');
  assert.equal(shell.attemptsText({state: 'completed', attempts: 1, attempts_limit: 1}), '1/1 submission');
  assert.equal(shell.attemptsText({state: 'running', attempts: 2, attempts_limit: 5}), 'Submission 3/5');
  assert.equal(shell.attemptsText({state: 'completed', attempts: 1}), '1 submission');
});

test('Memory recent run records label r3 only', () => {
  const render=profile=>{const list={},meta={};shell.taskRail({list,meta,status:{today:{runs:1},running:[],recent:[{experiment_id:'e',at:1,task:'Task',policy:'autonomous',execution_profile:profile}]}});return list.innerHTML;};
  assert.match(render('r3-20261025'),/Execution settings r3 · not comparable with earlier runs/);
  assert.doesNotMatch(render(undefined),/Execution settings r3/);
});

// 11-22 (user): an administrator session says so in every shell page's header; other sessions show nothing.
test('shell header shows Administrator only when the gateway marks the body', () => {
  const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
  const source = fs.readFileSync(path.join(__dirname, '../ui/shell.js'), 'utf8');
  const run = admin => {
    let html = '';
    const actions = {querySelector: () => (html ? {} : null), insertAdjacentHTML: (_, value) => { html += value; }};
    const document = {readyState: 'complete', body: {dataset: admin ? {admin: '1'} : {}}, documentElement: {dataset: {}, style: {setProperty() {}}},
      querySelector: s => (s === '.ab-shell-actions' ? actions : null), querySelectorAll: () => [], getElementById: () => null, addEventListener() {}};
    const window = {document, localStorage: {getItem: () => null, setItem() {}}, sessionStorage: {getItem: () => null, setItem() {}}, matchMedia: () => ({matches: false, addEventListener() {}})};
    vm.runInNewContext(source, {window, document, console});
    return html;
  };
  // 11-22 (user, ui-style v1): the existing shell flag pill (DM Sans), not a one-off monospace badge.
  assert.match(run(true), /<span class="ab-shell-flag" data-shell-admin[^>]*>Administrator<\/span>/);
  assert.equal(run(false), '');
  const css = fs.readFileSync(path.join(__dirname, '../ui/shell.css'), 'utf8');
  assert.match(css, /\.ab-shell-top \.ab-shell-flag\{[^}]*var\(--sh-warnbg\)[^}]*var\(--sh-warnink\)[^}]*"DM Sans"/);
  assert.doesNotMatch(css, /\.ab-shell-admin/);
});
