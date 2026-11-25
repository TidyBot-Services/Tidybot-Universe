// 11-25 (user): on a small screen the side column's one button read "← All runs" on a run and "← Back to run" on the list,
// two back arrows. The list is to the left of the run: "← All runs" at the left edge, "Back to run →" at the right edge.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8'),css=fs.readFileSync(path.join(__dirname,'../ui/shell.css'),'utf8');
test('the list button points left, the way back points right and sits at the right edge',()=>{
  assert.match(live,/up\.textContent=inList\?'Back to run →':'← All runs';up\.dataset\.dir=inList\?'forward':'up';/);
  assert.doesNotMatch(live,/'← Back to run'/);
  assert.match(css,/\.lc-crumb button\[data-dir="forward"\]\{margin-left:auto!important\}/);
});
