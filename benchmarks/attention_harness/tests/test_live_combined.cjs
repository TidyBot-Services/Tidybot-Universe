// Exercise the production preview loop with a fake DOM and timers; no browser dependencies.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../ui/live.js'),'utf8');
const base='http://example.test/api/dev-v2/experiments/devexp-a/cells/b/live';
const state=(sequence=7,extra={})=>({state:'live',phase:'sdk_running',age_seconds:.2,stale_after_s:5,
  episode_id:'e'.repeat(32),version:2,sequence,frame_sha256:'a'.repeat(64),source_width:1280,source_height:720,...extra});
const flush=()=>new Promise(resolve=>setImmediate(resolve));

function fixture(combined=true,chosenView='external'){
  const calls=[],timers=new Map(),events={},revoked=[],resolution={textContent:''},badge={dataset:{}},warning={};
  let counter=0,objectCounter=0,reply=state(),stateOnly=false,badIdentity=false,failDecode=false,pending=null,networkFault=false;
  const frame=()=>({dataset:{liveStreamKey:'key',previewUrl:base+'/frame'+(chosenView==='external'?'':'?view='+chosenView)},
    naturalWidth:0,naturalHeight:0,isConnected:true,style:{},hidden:true,removeAttribute(){},
    set src(value){this.currentSrc=value;this.naturalWidth=reply.source_width;this.naturalHeight=reply.source_height;}});
  let activeFrame=frame();
  const snapshot={run:{run_id:'run'},station:{camera_monitor_identity:'execution',camera_monitor_v2:true,
    camera_combined:combined,camera_state_url:base,camera_preview_url:base+'/frame',camera_views:{
      external:{preview_url:base+'/frame',state_url:base},side:{preview_url:base+'/frame?view=side',state_url:base+'?view=side'}}}};
  const view={querySelector(selector){return selector.startsWith('#ab-camera-frame')?activeFrame:
    selector==='[data-camera-resolution]'?resolution:selector==='[data-preview-freshness]'?badge:selector==='[data-picture-warning]'?warning:null;}};
  const document={hidden:false,addEventListener(name,fn){events[name]=fn;}};
  const ctx=vm.createContext({view,document,currentSnapshot:snapshot,root:{dataset:{}},DEBUG_VIEW:true,
    stored:()=>null,performance:{now:()=>1000},location:{href:base},AbortController,
    URL:class extends URL {static createObjectURL(){return 'blob:'+ ++objectCounter;}static revokeObjectURL(url){revoked.push(url);}},
    Image:class {async decode(){if(failDecode)throw new Error('decode fault');}},
    knownAge:value=>value,plainError:value=>value,stalePictureCopy:()=> 'Stale',
    setTimeout(fn,ms){const id=++counter;timers.set(id,{fn,ms});return id;},clearTimeout:id=>timers.delete(id),
    async fetch(url){
      calls.push(new URL(url,base));
      if(pending)await pending;
      if(networkFault)throw new Error('network fault');
      if(!String(url).includes('/frame'))return {ok:true,json:async()=>reply};
      const headers=new Headers({'Content-Type':stateOnly?'application/json':'image/jpeg',
        'X-Live-State':encodeURIComponent(JSON.stringify(reply)),'X-Episode-Id':reply.episode_id,
        'X-Frame-Version':String(reply.version),'X-Frame-Sequence':String(reply.sequence),
        'X-Frame-Sha256':badIdentity?'wrong':reply.frame_sha256,'X-Frame-Age':'.2'});
      return {status:200,ok:true,headers,json:async()=>reply,blob:async()=>({type:'image/jpeg',size:100})};
    }});
  vm.runInContext(source.slice(source.indexOf('  const previewTransfers ='),source.indexOf('  function stored(')),ctx);
  vm.runInContext('globalThis.inspect=()=>({previewReading,renderedPreview,transfer:previewTransfers.get(view.querySelector("#ab-camera-frame"))});',ctx);
  return {ctx,calls,timers,events,document,snapshot,badge,resolution,revoked,get frame(){return activeFrame;},
    setReply(value,json=false){reply=value;stateOnly=json;},badIdentity(value){badIdentity=value;},failDecode(value){failDecode=value;},
    networkFault(value){networkFault=value;},
    defer(value){pending=value;},
    async start(){ctx.startPreviewFrames(activeFrame,snapshot.station,ctx.previewKey(snapshot));await flush();},
    async step(){assert.equal(timers.size,1);const [id,timer]=[...timers][0];timers.delete(id);await timer.fn();await flush();return timer.ms;},
    async switchView(viewName){ctx.stopPreviewFrames(activeFrame);activeFrame.isConnected=false;chosenView=viewName;activeFrame=frame();
      vm.runInContext(`cameraChoices.set('page',${JSON.stringify(viewName)});`,ctx);await this.start();}
  };
}

test('combined loop makes one request per frame/state iteration; refresh does not fetch state',async()=>{
  const f=fixture();await f.start();
  assert.equal(f.calls.length,1);assert.equal(f.calls[0].search,'?combined=1');
  assert.equal(f.frame.currentSrc,'blob:1');assert.equal(f.ctx.inspect().previewReading.meta.sequence,7);
  assert.equal(f.resolution.textContent,'Source resolution 1280 × 720 · live JPEG preview');
  await f.ctx.refreshPreview();assert.equal(f.calls.length,1);
  f.setReply(state(),true);assert.equal(await f.step(),200);
  assert.equal(f.calls.length,2);assert.equal(f.calls[1].searchParams.get('after'),'7');
  assert.equal(f.frame.currentSrc,'blob:1');assert.equal(f.ctx.inspect().renderedPreview.sequence,'7');
  f.setReply(state(8));await f.step();
  assert.equal(f.calls.length,3);assert.equal(f.frame.currentSrc,'blob:2');assert.deepEqual(f.revoked,['blob:1']);
  assert.equal(f.ctx.inspect().renderedPreview.sequence,'8');
});

test('old Dev stations keep the state then image protocol and identity constraints',async()=>{
  const f=fixture(false);await f.start();
  assert.equal(f.calls.length,2);assert.equal(f.calls[0].pathname,new URL(base).pathname);
  assert.equal(f.calls[1].searchParams.get('seq'),'7');assert.equal(f.calls[1].searchParams.get('sha'),'a'.repeat(64));
  assert.equal(f.calls[1].searchParams.has('combined'),false);
  await f.step();assert.equal(f.calls.length,4);
});

test('combined metadata/header mismatch is rejected and successful decoding clears the error',async()=>{
  const f=fixture();f.badIdentity(true);await f.start();
  assert.equal(f.frame.currentSrc,undefined);assert.equal(f.ctx.inspect().transfer.sequence,null);
  assert.equal(f.ctx.inspect().renderedPreview.error,'Frame response identity mismatch');
  f.badIdentity(false);f.failDecode(true);await f.step();
  assert.equal(f.ctx.inspect().renderedPreview.error,'decode fault');assert.deepEqual(f.revoked,['blob:1']);
  f.failDecode(false);await f.step();assert.equal(f.ctx.inspect().renderedPreview.error,false);
});

test('waiting, stale, terminal and error states arrive without a second request or a hot loop',async()=>{
  const f=fixture();f.setReply(state(null,{state:'waiting_first_frame'}),true);await f.start();
  assert.equal(f.badge.dataset.state,'waiting_first_frame');assert.equal(f.ctx.inspect().previewReading.waitingAt,1000);
  f.setReply(state(7,{state:'stale'}));assert.equal(await f.step(),200);assert.equal(f.badge.dataset.state,'stale');
  for(const name of ['terminal_saved','error']){
    f.setReply(state(7,{state:name,error:'camera fault'}),true);assert.equal(await f.step(),200);
    assert.equal(f.badge.dataset.state,name);assert.equal(f.frame.currentSrc,'blob:1');
  }
  assert.equal(f.calls.length,4);
});

test('side view starts fresh, keeps view query and reports its own resolution',async()=>{
  const f=fixture();await f.start();
  f.setReply(state(null,{state:'waiting_first_frame',source_width:960,source_height:540}),true);
  await f.switchView('side');
  assert.equal(f.calls.length,2);assert.equal(f.calls[1].searchParams.get('view'),'side');
  assert.equal(f.calls[1].searchParams.get('after'),null);assert.equal(f.badge.dataset.state,'waiting_first_frame');
  f.setReply(state(4,{source_width:960,source_height:540}));await f.step();
  assert.equal(f.resolution.textContent,'Source resolution 960 × 540 · live JPEG preview');
  assert.equal(f.ctx.inspect().renderedPreview.sequence,'4');
});

test('visibility hides stop requests and resuming triggers exactly one combined request',async()=>{
  const f=fixture();await f.start();f.document.hidden=true;f.events.visibilitychange();
  assert.equal(f.timers.size,0);await f.ctx.refreshPreview();assert.equal(f.calls.length,1);
  f.document.hidden=false;f.events.visibilitychange();await flush();
  assert.equal(f.calls.length,2);assert.equal(f.calls[1].searchParams.get('after'),'7');
});

test('a recovered connection can re-decode the last shown sequence and clear its error',async()=>{
  const f=fixture();await f.start();f.networkFault(true);await f.step();
  assert.equal(f.ctx.inspect().renderedPreview.error,'network fault');
  f.networkFault(false);assert.equal(await f.step(),400);
  assert.equal(f.calls.length,3);assert.equal(f.calls[2].searchParams.has('after'),false);
  assert.equal(f.ctx.inspect().renderedPreview.sequence,'7');assert.equal(f.ctx.inspect().renderedPreview.error,false);
  await f.step();assert.equal(f.calls[3].searchParams.get('after'),'7');
});

test('a response from a previous view cannot overwrite the new view or report an error',async()=>{
  const f=fixture();let resolve;f.defer(new Promise(done=>resolve=done));await f.start();
  f.defer(null);f.setReply(state(2,{source_width:960,source_height:540}));await f.switchView('side');
  resolve();await flush();
  assert.equal(f.ctx.inspect().renderedPreview.sequence,'2');assert.equal(f.ctx.inspect().renderedPreview.error,false);
  assert.equal(f.resolution.textContent,'Source resolution 960 × 540 · live JPEG preview');
});

test('image load uses live JPEG resolution text while saved image wording stays unchanged',()=>{
  const start=source.indexOf('    const updateResolution = () => {');
  const code=source.slice(start,source.indexOf('    // Reused stream elements',start));
  for(const live of [false,true]){
    const resolution={},cameraFrame={naturalWidth:1280,naturalHeight:720,style:{},dataset:live?{liveStreamKey:'key'}:{}};
    vm.runInNewContext(code+'updateResolution();',{resolution,cameraFrame});
    assert.equal(resolution.textContent,'Source resolution 1280 × 720 · '+(live?'live JPEG preview':'recorded below 1080p'));
  }
});
