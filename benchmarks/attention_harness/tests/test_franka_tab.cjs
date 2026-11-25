const {test,before,after}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const UI=path.join(__dirname,'../ui');
const read=name=>fs.readFileSync(path.join(UI,name),'utf8');
const live=read('live.js');
const options=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/run_options_agent.json'),'utf8'));
const official=JSON.parse(fs.readFileSync(path.join(__dirname,'../franka365/tasks.json'),'utf8'));
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const pure=live.slice(live.indexOf('  // Values shared by the visible limits'),live.indexOf('  function bindLaunch()'));
const api=vm.runInNewContext(pure+'\n({frankaProfiles,newRunProfiles,fixtureTaskOptions,taskPickerCards,taskPickerFamilies,taskPickerMatches,isFrankaSession,agentLaunchSelection,randomSceneSeed,launchSourceProfile})',{esc,taskName:v=>v,taskWords:vm.runInNewContext(live.match(/function taskWords\(value\)\{[\s\S]*?\n  \}/)[0]+';taskWords'),root:{dataset:{}}});
const plain=v=>JSON.parse(JSON.stringify(v));

test('Franka catalog: the exact official 50 tasks in 18 / 16 / 16 groups, independent of OpenArm pictures',()=>{
  assert.deepEqual(options.dev_v2.franka.tasks,official);
  const profiles=api.frankaProfiles(options);
  assert.equal(api.newRunProfiles(profiles).length,50);
  const html=api.fixtureTaskOptions(profiles);
  assert.equal((html.match(/<option /g)||[]).length,50);
  assert.equal((html.match(/<optgroup /g)||[]).length,3);
  assert.doesNotMatch(html,/fixture rules|R5|seed 10/);
  const cards=api.taskPickerCards(profiles.map(p=>({value:p.task_id,label:p.task_title,family:p.family,family_label:p.family_label})),JSON.parse(read('tasks/manifest.json')));
  assert.deepEqual(plain(api.taskPickerFamilies(cards)).map(g=>[g.id,g.label,g.n]),[
    ['atomic','Atomic',18],['composite','Composite',32]]);  // 11-25 (user): no seen/unseen tabs; Composite lists with demo, then without
  for(const c of cards){assert.equal(c.pictures.size,0);assert.equal(c.badges.length,0);}
  assert.equal(cards.filter(c=>api.taskPickerMatches(c,'composite','')).length,32);
  assert.equal(cards.filter(c=>api.taskPickerMatches(c,'bundles','')).length,0);
  assert.ok(cards.filter(c=>api.taskPickerMatches(c,'bundles','kettle')).length>0);  // a search looks in every tab
  assert.equal(new Set(cards.map(c=>c.family_label)).size,3);
  assert.ok(cards.some(c=>c.family_label==='Composite · without demo'));
  assert.equal(profiles[0].robot,'PandaOmron');assert.equal(profiles[0].execution_arm,'single');
});

test('Franka loader caches separately, retries after failure, and leaves OpenArm manifest requests unchanged',async()=>{
  const requests=[];
  let fail=false;
  const code=live.slice(live.indexOf('  let taskPickerManifestLoad=null;'),live.indexOf('  // 11-10 flicker fix: a task picture'));
  const loaders=vm.runInNewContext(code+'\n({loadTaskPickerManifest,loadFrankaTaskPickerManifest})',{
    fetch:async(url,opts)=>{requests.push([url,opts.cache]);if(fail)throw new Error('offline');return {ok:true,json:async()=>({tasks:[{task_id:url}]})};}
  });
  const a=loaders.loadFrankaTaskPickerManifest(),b=loaders.loadFrankaTaskPickerManifest();
  assert.equal(a,b);await a;
  await loaders.loadTaskPickerManifest();
  assert.deepEqual(requests,[['./tasks/franka/manifest.json','no-cache'],['./tasks/manifest.json','no-cache']]);
  // A fresh page can lack generated Franka assets, or be offline: keep text cards, no rejection.
  const offline=vm.runInNewContext(code+'\n({loadFrankaTaskPickerManifest})',{
    fetch:async()=>{if(fail)throw new Error('offline');return {ok:false,status:404};}
  });
  assert.deepEqual(plain(await offline.loadFrankaTaskPickerManifest()),{tasks:[]});
  fail=true;
  assert.deepEqual(plain(await offline.loadFrankaTaskPickerManifest()),{tasks:[]});
  // Both card entry points select the dedicated loader; the form seed drives Franka previews.
  assert.match(live,/frankaMode\?loadFrankaTaskPickerManifest\(\):loadTaskPickerManifest\(\)/);
  assert.match(live,/if\(frankaMode\)return \[Number\(form\.seed\.value\)\];/);
  assert.match(live,/return taskPickerCards\(opts,picker\.manifest\)/);
});

test('run lists distinguish the retained gateway config and the execution-profile fallback',()=>{
  const sessions=[{}, {locked:{config:{embodiment:'openarm'}}},{locked:{config:{embodiment:'franka'}}},{execution_profile:'franka'}];
  assert.deepEqual(sessions.map(s=>api.isFrankaSession(s)),[false,false,true,true]);
});

// Exercise the actual submit builder, with deterministic versions of the form's values.
function submitted(franka=false, rules=false, fork=null, seed=null) {
  const profile={channel:'dev_v2',task_id:franka?'close_fridge':'pick_place_counter_to_sink',...(rules?{rules_profile:'r5-fixture-20261031'}:{})};
  const field=value=>({value});
  const form={seed:field(seed??(franka?(fork?19:7):102)),v2_policy:field('autonomous'),v2_mode:field(fork?'interactive':'experiment'),help_count:field(5),goal_id:field('test-goal'),
    dev_model:field('gpt-6.1-sol'),eval_model:field('gpt-6.1-sol'),advisor_model:field('gpt-6-astra'),name_suffix:field(''),querySelector:()=>({value:'ai'})};
  const start=live.indexOf('          let selection={request_key:requestKey');
  const end=live.indexOf('          const demo=window.Lobby.enabled',start);
  return vm.runInNewContext(live.slice(start,end)+'\nJSON.stringify({selection,start:true})',{
    frankaMode:franka,profile,form,requestKey:'fixed-client-key',budget:{limits:null},fork,keys:{selection:()=>null},
    options,agentLaunchSelection:api.agentLaunchSelection});
}
test('Franka submit keeps the default seed, Agent mode and no OpenArm-only keys',()=>{
  const {selection}=JSON.parse(submitted(true));
  assert.equal(selection.embodiment,'franka');assert.deepEqual(selection.seeds,[7]);assert.equal(selection.arm_motion,'long');
  assert.equal(selection.dev_mode,'agent');assert.equal(selection.mode,'experiment');
  for(const key of ['rules_profile','fixture','bimanual_collaboration','memory_authority','fork'])assert.equal(key in selection,false,key);
});
test('Franka continuation POST includes embodiment and the source attempt identifiers',()=>{
  const request={experiment_id:'devexp-'+'a'.repeat(24),cell:'b'.repeat(64),version:2,carry:'feedback'};
  const {selection}=JSON.parse(submitted(true,false,{ready:()=>true,request:()=>request}));
  assert.equal(selection.embodiment,'franka');assert.deepEqual(selection.fork,request);
  assert.deepEqual(selection.seeds,[19]);assert.equal(selection.mode,'interactive');
  assert.equal(selection.arm_motion,'long');assert.equal('memory_authority' in selection,false);
});
test('OpenArm submit bytes match the pre-Franka snapshot, including optional fixture rules',()=>{
  const baseline=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/openarm_launch_before_franka.json'),'utf8'));
  assert.equal(submitted(false),baseline.plain);
  assert.equal(submitted(false,true),baseline.fixture);
});
test('Franka events have a safe friendly-name fallback and recorded center-camera frames survive the Agent projection',()=>{
  const code=live.slice(live.indexOf('  function plainAction('),live.indexOf('  function ',live.indexOf('  function plainEvent(')+10));
  const names=vm.runInNewContext(code+'\n({plainAction,plainEvent})',{DEBUG_VIEW:false});
  assert.equal(names.plainAction('arm.move_to_pose'),'Moved arm to a target');
  assert.equal(names.plainEvent({operation:'new_franka_tool'}),'Robot action');
  const start=live.indexOf('  async function agentWorkspaceSnapshot(');
  const fn=live.slice(start,live.indexOf('  // A try that was never submitted',start));
  const frames=[{view:'overview',filename:'frames/overview-000000-sim-0.000000s.jpg',sha256:'frame-sha'}];
  const snapshot={dev_session:{versions:[{version:1,execution_id:'e000001',frames:{uri:'frames.json'}}]},attempts:[],eval:{},traces:{t:{attempt_id:'attempt:k:0',events:[],evidence:[]}},
    task_plan:{},requests:[],station:{},attention_control:{},dev_evidence_gaps:[]};
  const project=vm.runInNewContext(fn+'\nagentWorkspaceSnapshot',{
    devV2WorkspaceSnapshot:async()=>snapshot,devEvidenceCache:new Map(),readDevEvidence:async()=>frames,
    devFile:(_,file)=>'/public/'+file,addAgentTries:async()=>{},addAgentScenes:async()=>{},agentReplayEvents:e=>e,isFrankaSession:api.isFrankaSession});
  return project({locked:{config:{embodiment:'franka'}}},{key:'k',experiment_id:'e',dev_v2_compat:{help_intervals:[]},agent:{executing:'e000002',limits:{formal_versions:10}}},{}).then(result=>{
    assert.equal(result.station.camera_monitor_v2,true);
    assert.equal(result.station.camera_state_url,'/api/dev-v2/experiments/e/cells/k/live');
    assert.equal(result.station.camera_views.left_wrist.name,'Wrist');
    assert.equal(result.traces.t.evidence[0].kind,'recording_frame');
    assert.equal(result.traces.t.evidence[0].mime_type,'image/jpeg');
    assert.match(result.traces.t.evidence[0].media_url,/overview-000000-sim-0.000000s.jpg$/);
  });
});

test('Franka tries and extra scenes replay the center-camera video without an OpenArm camera manifest',async()=>{
  const video={uri:'agent-view/replays/e000001/hash/advisor_replay.mp4',sha256:'video-hash'};
  const raw={views:{},recording:{source_width:320,source_height:240},replays:{'advisor_replay.mp4':video},sdk_events:[]};
  const first=live.indexOf('  const agentTryReplays=new Map()');
  const code=live.slice(first,live.indexOf('  function devV2State(',first));
  const api=vm.runInNewContext(code+'\n({addAgentTries,addAgentScenes})',{
    fetch:async()=>({ok:true,json:async()=>raw}),tryReplayDue:()=>true,tryLabel:()=> 'Try 1',
    devFile:(_,file)=>'/public/'+file,isFrankaSession:apiIsFranka,
    trimUsable:()=>false});
  const session={session_id:'s',locked:{config:{embodiment:'franka'}}};
  const snapshot={agent:{files_base:'/files/'},traces:{}};
  const cell={key:'k',agent:{tries:[{number:1,execution_id:'e000001',ok:true,video:'try.mp4'}],scenes:{v1:[{execution_id:'s1',video:'scene.mp4',passed:false}]}}};
  await api.addAgentTries(snapshot,cell,session);await api.addAgentScenes(snapshot,cell,session);
  assert.equal(snapshot.try_attempts.length,1);assert.equal(snapshot.scene_attempts.length,1);
  for(const trace of Object.values(snapshot.traces)){
    assert.deepEqual(Object.keys(trace.recording.views),['external']);
    assert.equal(trace.evidence[0].kind,'advisor_replay');assert.equal(trace.evidence[0].mime_type,'video/mp4');
    assert.equal(trace.evidence[0].media_url,'/public/'+video.uri);
  }
  // Adding Franka never changes the pre-existing no-manifest OpenArm behavior.
  const openarm={agent:{files_base:'/files/'},traces:{}};
  await api.addAgentTries(openarm,cell,{session_id:'oa',locked:{config:{}}});
  assert.equal(Object.values(openarm.traces)[0].evidence.length,0);
});
const apiIsFranka=api.isFrankaSession;
test('shared Run URLs preserve each tab and OpenArm URL bytes',()=>{
  const shell=vm.runInNewContext(read('shell.js')+'\nAttentionShell');
  const row={key:'key',experiment_id:'experiment'};
  assert.equal(shell.runUrl(row),'/ui/?dev=v2-key#exp=experiment');
  for(const marker of [{embodiment:'franka'},{execution_profile:'franka'},{locked:{config:{embodiment:'franka'}}}])
    assert.equal(shell.runUrl({...row,...marker}),'/ui/franka?dev=v2-key#exp=experiment');
});

// FRANKA_SKIP_BROWSER=1 runs the checks above on hosts where system Chrome cannot start.
let chromium;
try { ({chromium}=require('playwright')); } catch (error) {
  if(error.code!=='MODULE_NOT_FOUND')throw error;
}
const skipBrowser=process.env.FRANKA_SKIP_BROWSER==='1'||!chromium;
const browserTest=skipBrowser?test.skip:test;
let browser;
before(async()=>{if(!skipBrowser)browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'/usr/bin/google-chrome',headless:true,args:['--no-sandbox']});});
after(async()=>{await browser?.close();});
async function open(t,url='/ui/franka',theme='light',width=1280,gateway=false){
  const page=await browser.newPage({viewport:{width,height:900}});t.after(()=>page.close());
  await page.addInitScript(({theme})=>{localStorage.setItem('attention.theme',theme);Object.defineProperty(crypto,'randomUUID',{value:()=> 'fixed-client-key'});},{theme});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  let posted=null;
  await page.route('**/*',route=>{
    const {pathname}=new URL(route.request().url());
    const json=(body,status=200)=>route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)});
    if(['/ui/','/ui/franka'].includes(pathname))return route.fulfill({contentType:'text/html',body:read('index.html').replace('data-mode="live"',`data-mode="live" data-control-token="t"${pathname==='/ui/franka'?' data-embodiment="franka"':''}${gateway?' data-gateway="1" data-remote="1"':''}`)});
    const asset=/^\/ui\/([\w.-]+\.(js|css))$/.exec(pathname);
    if(asset)return route.fulfill({contentType:asset[2]==='js'?'text/javascript':'text/css',body:read(asset[1])});
    if(pathname==='/api/run-options')return json({...options,dev_v2:{...options.dev_v2,goal_key:'test-goal'}});
    if(pathname==='/api/runs')return json({runs:[],dev_sessions:[],launches:[]});
    if(pathname==='/api/notices')return json({notices:[]});
    if(pathname==='/api/provider/credentials')return json({credentials:[]});
    if(pathname==='/ui/tasks/franka/manifest.json')return route.fulfill({contentType:'application/json',body:read('tasks/franka/manifest.json')});
    if(pathname==='/ui/tasks/manifest.json')return route.fulfill({contentType:'application/json',body:read('tasks/manifest.json')});
    if(pathname==='/api/dev-v2/experiments'&&route.request().method()==='POST'){posted=route.request().postData();return json({error:'fixture: selection captured'},409);}
    return json({},503);
  });
  await page.goto('http://attention.test'+url);
  await page.waitForFunction(()=>!document.querySelector('[data-open-launch]')?.disabled);
  await page.locator('[data-open-launch]').first().click();
  await page.locator('dialog[open] [data-task-card]').first().waitFor();
  return {page,errors,posted:()=>posted};
}
for(const gateway of [false,true])browserTest(`Franka tab selected, 50 cards, 3 families, selectable seed (gateway=${gateway})`,async t=>{
  const {page,errors}=await open(t,'/ui/franka','light',1280,gateway);
  assert.equal(await page.locator('.ab-pages [aria-current="page"]').getAttribute('data-page'),'franka');
  assert.equal(await page.locator('.ab-pages [data-page="run"]').getAttribute('href'),'/ui/');
  assert.equal(await page.locator('[data-task-tab="all"]').count(),0);
  assert.equal(await page.locator('[data-task-cards] .tp-item').count(),3);  // opens on Bundles
  for(const [id,n] of [['atomic',18],['composite',32]]){
    await page.locator(`[data-task-tab="${id}"]`).click();
    assert.equal(await page.locator('[data-task-cards] .tp-item').count(),n);
  }
  // 11-23 (user): no scene-seed control for Franka; the server draws a random seed for every new run.
  assert.equal(await page.locator('[name="seed"]').isVisible(),false);
  assert.equal(await page.locator('[data-random-scene-seed]').count(),0);
  assert.equal(await page.locator('[data-task-seed]').count(),0);
  await page.locator('[data-task-preview] img').first().waitFor();
  assert.equal(await page.locator('[data-task-preview]').getByText(/Example scene|Example goal state|seed/i).count(),0);
  assert.doesNotMatch(await page.locator('dialog[open]').innerText(),/fixture rules|R5/);
  assert.deepEqual(errors,[]);
});
for(const franka of [false,true])browserTest(`${franka?'Franka':'OpenArm'} browser POST preserves its selection contract`,async t=>{
  const opened=await open(t,franka?'/ui/franka':'/ui/'),{page}=opened;
  if(!franka){
    assert.equal(await page.locator('.ab-pages [aria-current="page"]').getAttribute('data-page'),'run');
    await page.locator('[name="task_id"]').selectOption('pick_place_counter_to_sink',{force:true});
  }
  // Pin the same values as the pre-change request snapshot.
  await page.locator('#ab-launch-form').evaluate((form,franka)=>{
    for(const [name,value] of Object.entries({v2_mode:'experiment',v2_policy:'autonomous',dev_model:'gpt-6.1-sol',eval_model:'gpt-6.1-sol',advisor_model:'gpt-6-astra'}))form[name].value=value;
    if(franka){form.task_id.value='close_fridge';form.task_id.dispatchEvent(new Event('change',{bubbles:true}));}
  },franka);
  for(let i=0;i<3;i++)await page.locator('[data-wizard-next]').click();
  const request=page.waitForRequest(r=>r.url().endsWith('/api/dev-v2/experiments')&&r.method()==='POST');
  await page.locator('[data-start-yes]').click();
  await request;
  await page.waitForFunction(()=>document.querySelector('#ab-launch-message')?.textContent.includes('fixture'));
  if(franka){const selection=JSON.parse(opened.posted()).selection;assert.equal(selection.embodiment,'franka');assert.deepEqual(selection.seeds,[7]);assert.equal(selection.arm_motion,'long');assert.equal(selection.arm_motion,'long');assert.equal('rules_profile' in selection,false);}
  else assert.equal(opened.posted(),JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/openarm_launch_before_franka.json'),'utf8')).plain);
  assert.deepEqual(opened.errors,[]);
});
for(const theme of ['light','dark'])for(const width of [1280,1000,861,768,390,320])browserTest(`Franka shell and picker fit ${width}px in ${theme}`,async t=>{
  const {page}=await open(t,'/ui/franka',theme,width);
  const seen=await page.evaluate(()=>({width:innerWidth,page:document.documentElement.scrollWidth,dialog:document.querySelector('dialog[open]').getBoundingClientRect().toJSON()}));
  assert.ok(seen.page<=seen.width);assert.ok(seen.dialog.left>=0&&seen.dialog.right<=width);
  assert.equal(await page.locator('html').getAttribute('data-theme'),theme);
  if(process.env.FRANKA_SCREENSHOT_DIR&&width===1280){
    fs.mkdirSync(process.env.FRANKA_SCREENSHOT_DIR,{recursive:true});
    await page.screenshot({path:path.join(process.env.FRANKA_SCREENSHOT_DIR,`franka-${theme}.png`),fullPage:true});
  }
});


test('Franka seed edits survive updates and task changes; continuation keeps source seed',()=>{
  const start=live.indexOf('      function syncSeedOptions()');
  const code=live.slice(start,live.indexOf('      function syncAgentOptions()',start));
  for(const forkStart of [null,{}]){
    const note={},form={seed:{value:'19'},querySelector:()=>note};
    const sync=vm.runInNewContext(code+'\nsyncSeedOptions',{frankaMode:true,forkStart,source:{seed:77},form});
    sync();sync();
    assert.equal(form.seed.value,forkStart?'77':'19');
    assert.equal(form.seed.disabled,!!forkStart);
    assert.equal(note.textContent,undefined,'no seed note or Random button for Franka');
  }
  assert.equal(api.randomSceneSeed(()=>0),1);
  assert.equal(api.randomSceneSeed(()=>0.999999),9999);
  for(const seed of [0,19,9999,4294967295])assert.deepEqual(JSON.parse(submitted(true,false,null,seed)).selection.seeds,[seed]);
  const profile=api.frankaProfiles(options)[0];
  const source={suite:profile.suite,task_id:profile.task_id,seed:19,execution_profile:'franka',robot:{model:'PandaOmron',execution_arm:'single'}};
  assert.equal(api.launchSourceProfile(source,[profile],options).profile.task_id,profile.task_id);
  assert.equal(api.launchSourceProfile({...source,seed:-1},[profile],options).profile,null);
});
