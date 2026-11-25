// 11-25 (user): "new run button should have bundle start as well ... as the first option, since that is hopefully where
// most people will land on". Franka New run lists the Easy, Medium and Hard bundles first, starts on the Easy bundle,
// and a bundle starts one run per task: one request each, in the bundle's order, each with its own request key.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const UI=path.join(__dirname,'../ui');
const read=name=>fs.readFileSync(path.join(UI,name),'utf8');
const live=read('live.js');
const options=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/run_options_agent.json'),'utf8'));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const pure=live.slice(live.indexOf('  // Values shared by the visible limits'),live.indexOf('  function bindLaunch()'));
const api=vm.runInNewContext(pure+'\n({TASK_BUNDLES,BUNDLE_NOTE,frankaProfiles,taskPickerCards,taskPickerBundles,taskListGroupsHtml,bundlePreviewHtml,bundleRunRequests,startBundleRuns})',
  {esc,taskName:v=>v,taskWords:vm.runInNewContext(live.match(/function taskWords\(value\)\{[\s\S]*?\n  \}/)[0]+';taskWords'),root:{dataset:{}}});
const plain=v=>JSON.parse(JSON.stringify(v));
const profiles=api.frankaProfiles(options);
const manifest=JSON.parse(read('tasks/franka/manifest.json'));
const cards=api.taskPickerCards(profiles.map(p=>({value:p.task_id,label:p.task_title,family:p.family,family_label:p.family_label})),manifest);
const titles=new Map(cards.map(c=>[c.value,c.title]));

test('TASK_BUNDLES is defined once, with the picker helpers, and the run list uses the same list',()=>{
  assert.equal((live.match(/const TASK_BUNDLES=/g)||[]).length,1);
  assert.ok(live.indexOf('const TASK_BUNDLES=')>live.indexOf('  // Values shared by the visible limits'),'inside the picker helpers');
  assert.match(live,/const html=TASK_BUNDLES\.map\(b=>\{/,'the run list reads it');
  assert.deepEqual(plain(api.TASK_BUNDLES).map(b=>[b.id,b.tasks.length]),[['easy',5],['medium',5],['hard',5]]);
  for(const b of api.TASK_BUNDLES)for(const t of b.tasks)assert.ok(titles.has(t),`${t} is an official Franka task`);
});

test('the bundles come first in the list, each "5 tasks", and the chosen bundle is the only selected row',()=>{
  const bundles=api.taskPickerBundles(cards,'all','');
  assert.deepEqual(plain(bundles).map(b=>b.id),['easy','medium','hard']);
  const html=api.taskListGroupsHtml(cards,'pick_place_counter_to_stove',bundles,'easy');
  assert.ok(html.startsWith('<p class="tp-list-h">Bundles</p>'),'bundles head the list');
  const rows=[...html.matchAll(/data-task-(bundle|card)="([^"]+)"/g)].map(m=>m[2]);
  assert.deepEqual(rows.slice(0,3),['easy','medium','hard']);
  assert.equal(rows.length,3+cards.length);
  assert.equal((html.match(/<span class="tp-item-sub">5 tasks<\/span>/g)||[]).length,3);
  assert.deepEqual([...html.matchAll(/class="tp-item[^"]*is-selected[^"]*"[^>]*data-task-(?:bundle|card)="([^"]+)"/g)].map(m=>m[1]),['easy'],
    'the bundle is chosen, not its first task');
  const single=api.taskListGroupsHtml(cards,'open_drawer',bundles,null);
  assert.deepEqual([...single.matchAll(/class="tp-item[^"]*is-selected[^"]*"[^>]*data-task-(?:bundle|card)="([^"]+)"/g)].map(m=>m[1]),['open_drawer']);
});

test('bundles show on All only, and only when the search matches the bundle or one of its tasks',()=>{
  assert.deepEqual(plain(api.taskPickerBundles(cards,'atomic_seen','')),[]);
  assert.deepEqual(plain(api.taskPickerBundles(cards,'all','hard')).map(b=>b.id),['hard']);
  assert.deepEqual(plain(api.taskPickerBundles(cards,'all','turn off stove')).map(b=>b.id),['easy']);
  assert.deepEqual(plain(api.taskPickerBundles(cards,'all','zzzz')),[]);
  assert.deepEqual(plain(api.taskPickerBundles(cards.filter(c=>c.value!=='open_drawer'),'all','')).map(b=>b.id),['easy','hard'],'a bundle with a missing task is not offered');
});

test('the bundle preview names the bundle, says what it starts and lists its 5 official tasks in a task card\'s shape',()=>{
  const easy=api.TASK_BUNDLES[0];
  const html=api.bundlePreviewHtml(easy,cards,()=>7);
  assert.match(html,/data-task-preview-card="bundle:easy"/);
  assert.match(html,/<b class="tp-title">Easy bundle<\/b>/);
  assert.ok(html.includes('Starts 5 runs, one per task, all with the help mode and model you choose next.'));
  assert.deepEqual([...html.matchAll(/<li>([^<]+)<\/li>/g)].map(m=>m[1]),plain(easy.tasks).map(t=>titles.get(t)));
  assert.match(html,/<span class="tp-pics"><span class="tp-pic tp-bundle-pics">/,'same 16:9 picture area as a task card (no-flicker sizing)');
  assert.match(html,/<span class="tp-body">/,'the steady preview measures .tp-body');
  assert.doesNotMatch(api.BUNDLE_NOTE,/\b(try|tries|attempt)/i);
});

test('a bundle sends 5 requests in task order: distinct valid keys, otherwise the same selection',async()=>{
  const easy=api.TASK_BUNDLES[0],key='3f1c2a9e-7b44-4d1e-9a0f-1c2d3e4f5a6b';
  const base={request_key:key,tasks:['pick_place_counter_to_stove'],seeds:[0],policies:['p'],mode:'interactive',help_mode:'reactive',embodiment:'franka',agent_provider:{dev:'x'},name_suffix:'mine'};
  const sent=[],progress=[],done=new Map();
  await api.startBundleRuns(api.bundleRunRequests(base,easy,key,done),{done,progress:r=>progress.push(r.position),send:async s=>{sent.push(plain(s));return {experiment_id:`e${sent.length}`};}});
  assert.deepEqual(sent.map(s=>s.tasks),plain(easy.tasks).map(t=>[t]));
  assert.deepEqual(progress,[1,2,3,4,5]);
  const keys=sent.map(s=>s.request_key);
  assert.equal(new Set(keys).size,5);
  for(const k of keys)assert.match(k,/^[A-Za-z0-9_.-]{8,100}$/,'valid for the harness and the gateway');
  assert.deepEqual(plain(api.bundleRunRequests(base,easy,key)).map(r=>r.selection.request_key),keys,'the same dialog gives the same keys (a repeat is idempotent)');
  for(const s of sent){const {tasks,request_key,...rest}=s;const {tasks:_t,request_key:_k,...want}=base;assert.deepEqual(rest,want);}
  assert.deepEqual([...done.keys()],plain(easy.tasks));
});

test('a failure stops the bundle; the next press sends only the missing tasks',async()=>{
  const easy=api.TASK_BUNDLES[0],key='dialog-key-0001',done=new Map(),sent=[];
  const failing=async s=>{sent.push(s.tasks[0]);if(sent.length===3)throw new Error('All run slots are taken');return {experiment_id:s.tasks[0]};};
  await assert.rejects(api.startBundleRuns(api.bundleRunRequests({},easy,key,done),{done,send:failing}),/run slots/);
  assert.deepEqual(sent,plain(easy.tasks).slice(0,3),'nothing after the failed run is sent');
  assert.deepEqual([...done.keys()],plain(easy.tasks).slice(0,2));
  const again=[];
  await api.startBundleRuns(api.bundleRunRequests({},easy,key,done),{done,send:async s=>{again.push(s);return {experiment_id:s.tasks[0]};}});
  assert.deepEqual(again.map(s=>s.tasks[0]),plain(easy.tasks).slice(2));
  assert.deepEqual(again.map(s=>s.request_key),plain(easy.tasks).slice(2).map(t=>`${key}-${t}`));
  assert.deepEqual([...done.keys()].sort(),plain(easy.tasks).sort());
});

test('the dialog: Easy bundle preselected on a fresh Franka New run only; Start 5 runs; progress, failure and success words',()=>{
  assert.match(live,/const bundleOffer=frankaMode&&!forkStart&&!repeat&&!linkedConfiguration;/);
  assert.match(live,/if\(bundleOffer\)\{\s*const easy=TASK_BUNDLES\[0\];/);
  assert.match(live,/`Start \$\{left\} runs`/);
  assert.match(live,/run \$\{run\.position\} of \$\{bundle\.tasks\.length\}: \$\{taskName\(run\.task\)\}…/);
  assert.match(live,/Started the \$\{bundle\.name\}: \$\{bundle\.tasks\.length\} runs\. Runs wait in line when all run slots are taken\./);
  assert.match(live,/picker\.bundle=null;picker\.html='';\s*form\.task_id\.value=card\.dataset\.taskCard;/,'a single task clears the bundle');
  assert.match(live,/picker\.bundle=bundle\.id;picker\.html='';\s*if\(form\.task_id\.value!==bundle\.tasks\[0\]\)/,'a bundle sets the form to its first task');
});
