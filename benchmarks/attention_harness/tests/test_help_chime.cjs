// 11-25 (user): play a sound when help is needed — on by default, for any of your runs, once per request.
const test=require('node:test'),assert=require('node:assert');
const src=require('fs').readFileSync(require('path').join(__dirname,'../ui/live.js'),'utf8');
const from=src.indexOf('  let lastHelpChime=0;'),to=src.indexOf('\n  }',src.indexOf('function helpWatch('))+4;
function setup(pref){
  const sounds=[],toasts=[];let clock=1e6;
  const env={recordIsActive:r=>r.active,recordTone:r=>r.tone,displayRun:r=>r.name,alertsOn:()=>pref!=='off',beep:()=>sounds.push(1),toast:m=>toasts.push(m),
    window:{Lobby:{isMine:r=>r.mine}},document:{hidden:false,dispatchEvent(){}},CustomEvent:class{},Date:{now:()=>clock}};
  const f=new Function(...Object.keys(env),src.slice(from,to)+';return helpWatch;')(...Object.values(env));
  return {watch:f,sounds,toasts,tick:s=>{clock+=s*1000;}};
}
const run=(id,tone,mine=true)=>({run_id:id,active:true,tone,mine,name:'Task '+id});
test('alerts are on unless turned off',()=>{assert.match(src,/alertsOn=\(\)=>preference\('attention\.alerts'\)!=='off'/);});
test('a run of yours that starts needing help chimes; ones waiting at page load do not',()=>{
  const h=setup();
  h.watch([run('a','waiting'),run('b','running')]);assert.equal(h.sounds.length,0);
  h.tick(10);h.watch([run('a','waiting'),run('b','waiting')]);assert.equal(h.sounds.length,1);assert.deepEqual(h.toasts,['Task b needs your help']);
  h.tick(10);h.watch([run('a','waiting'),run('b','waiting')]);assert.equal(h.sounds.length,1);
});
test("other people's runs and a turned-off bell stay quiet",()=>{
  const h=setup();h.watch([]);h.tick(10);h.watch([run('c','waiting',false)]);assert.equal(h.sounds.length,0);
  const off=setup('off');off.watch([]);off.tick(10);off.watch([run('d','waiting')]);assert.equal(off.sounds.length,0);
});
test('a run that needs help again later chimes again',()=>{
  const h=setup();h.watch([]);h.tick(10);h.watch([run('a','waiting')]);h.tick(10);h.watch([run('a','running')]);h.tick(10);h.watch([run('a','waiting')]);assert.equal(h.sounds.length,2);
});
