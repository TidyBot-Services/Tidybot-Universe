// 11-23 (user): in the run page conversation, the chips 1 2 3 of "name 'isinstance' is not defined ×3" (try 1's scenes, which ended
// before the robot moved, so they have no recording) did nothing. A chip now selects its try like the timeline dot does.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
function pick(){
  const a=source.indexOf('  function pickTryNumber('),b=source.indexOf("  view.addEventListener('click',e=>{",a);
  assert.ok(a>0&&b>a);
  const renders=[];
  const ctx=vm.createContext({currentSnapshot:{run:{run_id:'run'}},render:s=>renders.push(s)});
  // stored() tells a read from a write by its argument count, so it is defined inside the context.
  vm.runInContext('var __s=new Map();function stored(k,v){if(arguments.length===1)return __s.has(k)?__s.get(k):null;if(v==null)__s.delete(k);else __s.set(k,v);}',ctx);
  vm.runInContext(source.slice(a,b)+'\nthis.api={pickTryNumber,pickTry};',ctx);
  return {...ctx.api,get:k=>vm.runInContext(`stored(${JSON.stringify(k)})`,ctx),renders};
}
test('a chip selects its try and opens its card, even for a try with no recording, and never closes it',()=>{
  const v=pick();
  v.pickTryNumber('2',{toggle:false});
  assert.equal(v.get('attention.try:run'),'2');assert.equal(v.get('attention.flow-try:run'),'2');
  assert.equal(v.renders.length,1,'the page redraws so the card shows');
  v.pickTryNumber('2',{toggle:false});
  assert.equal(v.get('attention.try:run'),'2','a second chip click keeps it selected');
});
test('the timeline dot still toggles: a second click on the same dot closes the try',()=>{
  const v=pick(),mark={dataset:{tryNumber:'3'}};
  v.pickTry(mark);assert.equal(v.get('attention.try:run'),'3');
  v.pickTry(mark);assert.equal(v.get('attention.try:run'),null);
  v.pickTry({dataset:{}});assert.equal(v.renders.length,2,'a mark without a number does nothing');
});
test('both chip handlers in the conversation select the try before playing it',()=>{
  assert.match(source,/if\(tryButton\)\{e\.preventDefault\(\);pickTryNumber\(tryButton\.dataset\.c2Try,\{toggle:false\}\);chatMarkTry\(tryButton\.dataset\.c2Try\);playTry\(tryButton\.dataset\.c2Try\);return;\}/);
  assert.match(source,/if\(first\)\{pickTryNumber\(first\.dataset\.c2Try,\{toggle:false\}\);chatMarkTry\(first\.dataset\.c2Try\);playTry\(first\.dataset\.c2Try\);\}/);
});
