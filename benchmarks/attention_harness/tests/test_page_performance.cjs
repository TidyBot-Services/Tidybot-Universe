const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const read=n=>fs.readFileSync(path.join(__dirname,'../ui',n),'utf8');
const tick=()=>new Promise(r=>setImmediate(r));

test('camera aborts hidden transfer and resumes immediately after an in-flight abort',async()=>{
  const source=read('live.js'),listeners={},timers=new Map();let id=0,calls=0;
  const block=source.slice(source.indexOf('  function startPreviewFrames('),source.indexOf('  function stored('));
  const frame={naturalWidth:1,isConnected:true,dataset:{previewUrl:'/frame'},hidden:false};
  const station={camera_preview_url:'/frame'},snapshot={station,run:{run_id:'r'}};
  const doc={hidden:false,addEventListener:(name,fn)=>listeners[name]=fn};
  const context=vm.createContext({document:doc,view:{querySelector:()=>frame},currentSnapshot:snapshot,
    previewTransfers:new Map(),previewKey:()=> 'key',previewController:null,previewPolling:false,previewRefreshQueued:false,
    previewReading:null,previewHiddenReadAt:0,renderedPreview:null,cameraStation:()=>station,showPreviewState(){},
    performance,URL,AbortController,location:{href:'http://fixture/'},
    setTimeout:(fn,ms)=>{timers.set(++id,{fn,ms});return id;},clearTimeout:timer=>timers.delete(timer),
    fetch:(url,{signal})=>{calls++;return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted'))));}});
  vm.runInContext(block,context);context.startPreviewFrames(frame,station,'key');assert.equal(calls,1);
  doc.hidden=true;listeners.visibilitychange();doc.hidden=false;listeners.visibilitychange();await tick();
  const scheduled=[...timers.values()];assert.equal(scheduled.length,1);assert.equal(scheduled[0].ms,0);
  timers.clear();scheduled[0].fn();assert.equal(calls,2);
  doc.hidden=true;listeners.visibilitychange();await tick();assert.equal(timers.size,0);
});

test('hidden Remote lobby sends no polls; visibility resumes immediately',async()=>{
  const listeners={},root={dataset:{remote:'1'},insertAdjacentHTML(){}};
  const doc={hidden:true,getElementById:()=>root,documentElement:{dataset:{}},querySelector:()=>null,querySelectorAll:()=>[],addEventListener:(name,fn)=>listeners[name]=fn};
  let calls=0,next;
  const board={robot:{open:[],slots:3},queue:[],recent:[],counts:{},events:[],limits:{help_wait_seconds:120},me:null};
  const win={document:doc,localStorage:{getItem:()=>null},fetch:async()=>{calls++;return {ok:true,json:async()=>board};},setTimeout:fn=>(next=fn,1),clearTimeout(){}};
  win.window=win;
  vm.runInNewContext(read('lobby.js'),{window:win,fetch:win.fetch,queueMicrotask,Event:class{},HumanReply:{}});
  win.Lobby.start({});await tick();assert.equal(calls,0);
  doc.hidden=false;listeners.visibilitychange();await tick();assert.equal(calls,1);
  doc.hidden=true;listeners.visibilitychange();next();await tick();assert.equal(calls,1);
  doc.hidden=false;listeners.visibilitychange();await tick();assert.equal(calls,2);
});

test('home pauses when hidden and prevents overlapping loads',async()=>{
  const source=read('home.js');
  const block=source.slice(source.indexOf('  let loading=false,'),source.indexOf("  document.addEventListener('visibilitychange'"));
  let calls=0,release;const doc={hidden:true};
  const context=vm.createContext({document:doc,fetch:()=>{calls++;return new Promise(r=>release=r);},status:null,render(){},showError(){}});
  vm.runInContext(block,context);
  await context.load(false);assert.equal(calls,0);
  doc.hidden=false;const pending=context.load(false);await context.load(false);assert.equal(calls,1);
  release({ok:true,json:async()=>({})});await pending;
  const again=context.load(false);assert.equal(calls,2);release({ok:true,json:async()=>({})});await again;
});

test('shell and view start while orchestrator and first view are pending',async()=>{
  const source=read('live.js');
  const start=source.lastIndexOf('  async function refresh() {');
  const block=source.slice(source.indexOf('  function isFrankaSession('),source.indexOf('  function newRunProfiles('))+source.slice(source.indexOf('  const RUN_LOAD_MS'),source.indexOf('  async function refresh() {',source.indexOf('  const RUN_LOAD_MS')))+source.slice(start,source.indexOf("  view.innerHTML = '<div class=\"op-skeleton",start));
  let finishOrchestrator,finishView;const events=[];
  const context=vm.createContext({
    frankaMode:false,document:{hidden:false},refreshing:false,refreshQueued:false,launchOptions:{},launchOptionsLoading:false,
    refreshOrchestrator:()=>new Promise(r=>{finishOrchestrator=r;}),
    fetch:async()=>{events.push('list');return {ok:true,json:async()=>({runs:[],dev_sessions:[{session_id:'selected'}]})};},
    root:{dataset:{}},experimentRestored:true,initialExperiment:null,runs:[],devSessions:[],selectedDev:'selected',selectedRun:'selected',
    allNavigationRecords:()=>[],recordIsActive:()=>false,renderSidebar:()=>events.push('rail'),bootDone:()=>events.push('boot'),
    updateDevSnapshot:()=>{events.push('view');return new Promise(r=>finishView=r);},connectionState(){},
    console,queueMicrotask,setTimeout,clearTimeout,view:{querySelector:()=>null},bootError:message=>{throw Error(message);},noticeController:null,
  });
  vm.runInContext(block,context);
  const pending=context.refresh();await tick();assert.deepEqual(events,['list','rail','boot','view']);
  finishView();await pending;
  finishOrchestrator();await tick();assert.equal(events.at(-1),'rail');
  const count=events.length;context.document.hidden=true;await context.refresh();assert.equal(events.length,count);
});


test('cell view and experiment requests start together',async()=>{
  const source=read('live.js');
  const block=source.slice(source.indexOf('  async function updateV2Snapshot('),source.indexOf('  async function updateDevSnapshot('));
  const paths=[];let release;
  const update=vm.runInNewContext(block+'\nupdateV2Snapshot',{
    Date,encodeURIComponent,currentSnapshot:null,selectedDev:'switched-away',
    fetch:async url=>{paths.push(url);return {ok:true,json:async()=>({})};},
    fetchCellView:url=>{paths.push(url);return new Promise(r=>release=r);}
  });
  const pending=update({experiment_id:'e',key:'c',session_id:'s'});
  assert.deepEqual(paths,['/api/dev-v2/experiments/e','/api/dev-v2/experiments/e/cells/c/view']);
  release({});await pending;
});


test('slow orchestrator is single-flight across page polls',async()=>{
  const source=read('live.js');
  const block=source.slice(source.indexOf('  let orchestratorRefresh=null;'),source.indexOf('  async function refresh() {',source.indexOf('  let orchestratorRefresh=null;')));
  let calls=0,release;
  const context=vm.createContext({orchestratorExpectedUnavailable:false,fetch:()=>{calls++;return new Promise(r=>release=r);},orchestratorError:''});
  vm.runInContext(block,context);
  const first=context.refreshOrchestrator(),second=context.refreshOrchestrator();assert.equal(first,second);assert.equal(calls,1);
  release({status:503});await first;await context.refreshOrchestrator();assert.equal(calls,1);
});


test('home visibility resume queues a fresh read after a pending read',async()=>{
  const source=read('home.js');
  const start=source.indexOf('  let loading=false,');
  const block=source.slice(start,source.indexOf('  load(true);',start));
  let calls=0;const releases=[],listeners={};
  const doc={hidden:false,addEventListener:(name,fn)=>listeners[name]=fn};
  const context=vm.createContext({document:doc,fetch:()=>{calls++;return new Promise(r=>releases.push(r));},status:null,render(){},showError(){}});
  vm.runInContext(block,context);
  const first=context.load(false);doc.hidden=true;listeners.visibilitychange();
  doc.hidden=false;listeners.visibilitychange();assert.equal(calls,1);
  releases.shift()({ok:true,json:async()=>({})});await first;await tick();assert.equal(calls,2);
  releases.shift()({ok:true,json:async()=>({})});await tick();
});

test('notices resume with a new request after an in-flight hidden read',async()=>{
  class Element {
    constructor(){this.dataset={};this.classList={add(){},remove(){}};this.badge={};this.list={};}
    setAttribute(){}
    querySelector(name){return name==='b'?this.badge:this.list;}
  }
  const listeners={},releases=[];let calls=0;
  const doc={hidden:false,createElement:()=>new Element(),addEventListener:(n,f)=>listeners[n]=f};
  const context=vm.createContext({document:doc,fetch:()=>{calls++;return new Promise(r=>releases.push(r));},setTimeout:()=>1,clearTimeout(){},Date,encodeURIComponent});
  vm.runInContext(read('notices.js'),context);context.AttentionNotices.createNotices({});
  assert.equal(calls,1);doc.hidden=true;listeners.visibilitychange();doc.hidden=false;listeners.visibilitychange();
  assert.equal(calls,1);releases.shift()({ok:true,json:async()=>({notices:[]})});await tick();assert.equal(calls,2);
  releases.shift()({ok:true,json:async()=>({notices:[]})});await tick();
});

test('gateway availability overlay stops hidden requests and resumes after an in-flight read',async()=>{
  const pages=fs.readFileSync(path.join(__dirname,'../../../remote_gateway/pages.py'),'utf8');
  const script=pages.slice(pages.indexOf('<script>')+8,pages.indexOf('</script>'));
  const listeners={},releases=[];let calls=0,poll;
  const doc={hidden:false,getElementById:()=>({}),addEventListener:(n,f)=>listeners[n]=f};
  vm.runInNewContext(script,{document:doc,fetch:()=>{calls++;return new Promise(r=>releases.push(r));},setInterval:fn=>poll=fn});
  assert.equal(calls,0);poll();assert.equal(calls,1);
  doc.hidden=true;listeners.visibilitychange();poll();assert.equal(calls,1);
  doc.hidden=false;listeners.visibilitychange();releases.shift()({ok:true,json:async()=>({availability:null})});await tick();assert.equal(calls,2);
  releases.shift()({ok:true,json:async()=>({availability:null})});await tick();
});

test('home background: poster in the page, video fetched only after load, none under reduced motion, no scene request',()=>{
  const html=read('home.html'),js=read('home.js'),css=read('home.css');
  assert.match(html,/<video[^>]*preload="none"[^>]*muted|<video[^>]*muted[^>]*preload="none"/);
  assert.match(html,/<video[^>]*\bloop\b[^>]*playsinline|<video[^>]*playsinline[^>]*\bloop\b/);
  assert.ok(!/<video[^>]*\ssrc=/.test(html),'video must not start loading with the page');
  assert.match(html,/<img[^>]*home-bg-poster\.jpg/);
  assert.ok(!js.includes('/api/home/scene'),'home must not request a run scene');
  assert.match(css,/prefers-reduced-motion:reduce\)\{[^}]*\}[^@]*\.bgvid\{display:none\}|\.bgvid\{display:none\}/);
  const run=reduced=>{
    let started=0;const video={dataset:{src:'./media/home-bg.mp4'},classList:{add(){}},addEventListener(){},play(){started++;return Promise.resolve();}};
    const idle=[];const document={readyState:'complete',hidden:false,addEventListener(){},getElementById:id=>id==='bg-video'?video:null};
    const block=js.slice(js.indexOf('  (function background()'),js.indexOf('  function instrument('));
    const ctx=vm.createContext({document,calm:reduced,$:id=>document.getElementById(id),window:{requestIdleCallback:f=>idle.push(f)},addEventListener(){},setTimeout});
    vm.runInContext(block,ctx);
    return {src:video.src,started,idle:idle.length,run:()=>idle.forEach(f=>f())};
  };
  const normal=run(false);assert.equal(normal.src,undefined);assert.equal(normal.idle,1);normal.run();
  const calm=run(true);assert.equal(calm.idle,0);assert.equal(calm.started,0);
});

test('home title lights the first letter of Human, Attention, In and Loop only',()=>{
  const js=read('home.js');
  const block=js.slice(js.indexOf('  (function title()'),js.indexOf('  // Background: the HAIL cover loop'));
  const mk=(cls,text)=>({classList:{contains:c=>c===cls},textContent:text,children:[],append(...n){this.children.push(...n);}});
  const lines=[mk('l1','HAIL'),mk('l2','Human Attention in the Loop')];
  const el=(tag,cls,text)=>{const s=new Set(cls.split(' '));return {text,cls:s,classList:{add:c=>s.add(c)},style:{setProperty(){}}};};
  vm.runInContext(block,vm.createContext({el,document:{querySelectorAll:()=>lines}}));
  const lit=lines[1].children.filter(c=>c.cls.has('cap')).map(c=>c.text).join('');
  assert.equal(lit.toUpperCase(),'HAIL');assert.equal(lines[0].children.filter(c=>c.cls.has('cap')).length,0);
});
