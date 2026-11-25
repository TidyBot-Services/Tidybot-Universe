const test=require('node:test');const assert=require('node:assert');const fs=require('node:fs');const path=require('node:path');
const ui=path.join(__dirname,'..','ui');const live=fs.readFileSync(path.join(ui,'live.js'),'utf8');const html=fs.readFileSync(path.join(ui,'index.html'),'utf8');
const vm=require('node:vm');
test('Run configuration is a four-step wizard: Task, Help, Models, Start',()=>{
  assert.match(live,/bindLaunchWizard\(launchDialog,form\);/);
  const steps=[...live.matchAll(/\{key:'(\w+)',label:'(\w+)',note:'[^']*',sections:\[([^\]]*)\]\}/g)].map(m=>[m[1],m[3]]);
  assert.deepStrictEqual(steps,[['task',"'what'"],['help',"'help'"],['models',"'models','reviewer'"],['start',"'name','limits','advanced'"]]);
});
test('Start run shows only on the last step; Enter before it moves to the next step',()=>{
  assert.match(live,/finals\.forEach\(b=>b\.classList\.toggle\('wz-off',step!==last\)\)/);
  assert.match(live,/form\.addEventListener\('submit',event=>\{if\(step<last\)\{event\.preventDefault\(\);event\.stopImmediatePropagation\(\)/);
  assert.match(live,/form\.addEventListener\('invalid'/);
  assert.match(html,/\.ab-launch-dialog \.wz-off,#attentionbench-clear \.ab-launch-dialog \.wz-hide\{display:none!important\}/);
});
test('Step 1 is the picker alone: Session type joins Help, the name suffix joins Start, Robot hides',()=>{
  assert.match(live,/if\(mode&&helpCount\)helpCount\.before\(mode\)/);
  assert.match(live,/field\('robot_model'\)\?\.classList\.add\('wz-hide'\)/);
  assert.match(live,/sec\.dataset\.runConfigSection='name'/);
});

// Run the real wizard and launch listeners with a small DOM stub, as in the other UI tests.
function launchForm(remote=false){
  const node=()=>({classList:{add(){},toggle(){}},dataset:{},style:{},listeners:{},
    addEventListener(type,fn,capture=false){(this.listeners[type]??=[]).push({fn,capture});},
    querySelector(){return null;},querySelectorAll(){return [];},setAttribute(){}});
  const buttons=['data-start-no','data-start-yes'].map(attribute=>Object.assign(node(),{hasAttribute:name=>name===attribute}));
  const body=Object.assign(node(),{children:[]}),actions=Object.assign(node(),{prepend(){},append(){},querySelectorAll:()=>buttons});
  const message=node(),form=node();
  form.elements=Object.assign([],{namedItem:()=>null});form.reportValidity=()=>true;
  form.querySelector=selector=>({'.ab-launch-body':body,'.ab-launch-actions':actions,'[data-start-yes]':buttons[1],'#ab-launch-message':message}[selector]||null);
  form.querySelectorAll=()=>buttons;
  for(const [name,value] of Object.entries({v2_start:'yes',seed:'1',v2_policy:'x',v2_mode:'interactive',help_count:'0',goal_id:'',dev_model:'x',eval_model:'x',advisor_model:'x',name_suffix:'',model_source:'parcc'}))form[name]={value};
  const requests=[],context={form,window:{Lobby:{enabled:remote,snap:{demo:false}}},
    document:{createElement:node},requestAnimationFrame(){},esc:String,
    launchDialog:{querySelector:()=>null},selectedProfile:()=>({enabled:true,task_id:'x',channel:'dev_v2'}),chosenBundle:()=>null,
    frankaMode:false,submitting:false,updatePreview(){},launchStartAnimation:()=>({stop(){}}),budget:{valid:true,limits:{}},requestKey:'test',
    options:{dev_v2:{}},agentLaunchSelection:selection=>selection,fork:null,keys:{selection:()=>null},root:{dataset:{}},
    controlFetch:async(url,options)=>{requests.push({url,...JSON.parse(options.body)});return {ok:false,json:async()=>({})};},
    providerErrorText:()=> 'test response',launchCreationError:String};
  const wizard=live.slice(live.indexOf('  const LAUNCH_WIZARD_STEPS='),live.indexOf('  // 11-11 (user): the read-only limits'));
  vm.runInNewContext(wizard+'\nbindLaunchWizard(launchDialog,form);',context);
  const launch=live.slice(live.indexOf("      for(const button of form.querySelectorAll('[data-start-no],[data-start-yes]'))"),live.indexOf('      launchDialog.showModal();'));
  vm.runInNewContext(launch,context);
  async function dispatch(type,extra={}){
    const event={defaultPrevented:false,stopped:false,preventDefault(){this.defaultPrevented=true;},stopImmediatePropagation(){this.stopped=true;},...extra};
    const listeners=[...(form.listeners[type]||[])].sort((a,b)=>Number(b.capture)-Number(a.capture));
    for(const {fn} of listeners){await fn(event);if(event.stopped)break;}
    return event;
  }
  // Model the browser's default Enter action: click the first submit button, even if CSS hides it.
  async function enter(){
    const event=await dispatch('keydown',{key:'Enter',target:{matches:()=>true}});
    if(!event.defaultPrevented)await click(buttons[0]);
    return event;
  }
  async function click(button){
    for(const {fn} of button.listeners.click||[])fn();
    await dispatch('submit',{submitter:button});
  }
  return {form,buttons,requests,dispatch,enter,click,
    submit:form.listeners.submit.find(listener=>!listener.capture).fn};
}

test('Enter advances earlier steps but never creates a run on the last step, including Remote',async()=>{
  for(const remote of [false,true]){
    const f=launchForm(remote);
    for(const step of ['help','models','start']){
      await f.enter();assert.equal(f.form.dataset.wizardStep,step);assert.equal(f.requests.length,0);
    }
    await f.enter();assert.equal(f.form.dataset.wizardStep,'start');assert.equal(f.requests.length,0);
    // A submission without a button is also blocked on the last step.
    await f.dispatch('submit');assert.equal(f.requests.length,0);
  }
});

test('explicit Start run sends start:true, even after a stale Create only value',async()=>{
  for(const remote of [false,true]){
    const f=launchForm(remote);for(let i=0;i<3;i++)await f.enter();
    f.form.v2_start.value='no';
    await f.click(f.buttons[1]);
    assert.equal(f.requests.length,1);assert.equal(f.requests[0].url,'/api/dev-v2/experiments');
    assert.equal(f.requests[0].start,true);assert.equal(f.form.v2_start.value,'yes');
  }
});

test('explicit Create only sends start:false locally; the hidden Remote action cannot do so',async()=>{
  assert.ok(/\[data-lobby="1"\] \[data-start-no\]\{display:none(?:!important)?\}/.test(html),'Remote hides Create only');
  for(const remote of [false,true]){
    const f=launchForm(remote);for(let i=0;i<3;i++)await f.enter();
    await f.click(f.buttons[0]);
    assert.equal(f.requests.length,1);assert.equal(f.requests[0].start,remote);
    assert.equal(f.form.v2_start.value,remote?'yes':'no');
  }
});

test('the launch handler defaults to start:true without a submitter, regardless of v2_start',async()=>{
  const f=launchForm();f.form.v2_start.value='no';
  await f.submit({preventDefault(){}});
  assert.equal(f.requests.length,1);assert.equal(f.requests[0].start,true);assert.equal(f.form.v2_start.value,'yes');
});
