// 11-24 (owner): the run page header showed STACKBOWLSCABINET (the Franka class name, uppercased). Task names read as words everywhere
// the task title is built (header, tab title, run list cards, new-run menu); a display name that already has spaces is kept.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const fn=name=>{const i=live.indexOf(`  function ${name}(`);assert.ok(i>=0,name);return live.slice(i,live.indexOf('\n  }\n',i)+4);};
const taskWords=vm.runInNewContext(`${fn('taskWords')};taskWords`);

test('class names and ids read as words; chosen names stay',()=>{
  assert.equal(taskWords('StackBowlsCabinet'),'Stack bowls cabinet');
  assert.equal(taskWords('PickPlaceSinkToCounter'),'Pick place sink to counter');
  assert.equal(taskWords('CoffeeSetupMug'),'Coffee setup mug');
  assert.equal(taskWords('stack_bowls_cabinet'),'Stack bowls cabinet');
  assert.equal(taskWords('TurnOnTV'),'Turn on TV','an acronym stays whole');
  for(const kept of ['Pick Place: Counter → Sink','Lift the cube','My run','Cube'])assert.equal(taskWords(kept),kept);
});
test('every task title path goes through it',()=>{
  const resolved=fn('resolvedTask');
  assert.match(resolved,/return taskWords\(saved\);/);
  assert.match(resolved,/&&official\)return taskWords\(official\.env_name\);/);
  assert.match(resolved,/\?taskWords\(item\.task_id\):null;/);
  assert.match(live,/function taskName\(value\) \{return taskTitles\[value\]\|\|\(\/\[ \]\/\.test\(String\(value\?\?''\)\)\?String\(value\):taskWords\(value\)\|\|label\(value\)\);\}/);
  assert.match(live,/task_title:taskWords\(task\.env_name\)/);
  assert.match(fn('operatorTitle'),/name = taskTitle\(run\)/,'header');
  assert.match(live,/document\.title=operatorPageTitle\(snapshot,name\);/,'tab title uses the same name');
});
