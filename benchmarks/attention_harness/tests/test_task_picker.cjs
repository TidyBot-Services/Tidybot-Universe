// 11-10 task picker (design A2): cards with generated start/done pictures replace the Task dropdown's face.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const UI=path.join(__dirname,'../ui');
const source=fs.readFileSync(path.join(UI,'live.js'),'utf8');
const html=fs.readFileSync(path.join(UI,'index.html'),'utf8');
const manifest=JSON.parse(fs.readFileSync(path.join(UI,'tasks/manifest.json'),'utf8'));
const code=source.slice(source.indexOf('  function fixtureTaskKey('),source.indexOf('  function runConfigSeedOptions('));
const esc=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const api=vm.runInNewContext(code+'\n({taskSteps,taskCrop,taskPickerCards,taskPickerFamilies,taskPickerMatches,taskCardHtml,taskMarksSvg,taskPickerToolbarHtml,taskSeedChipsHtml,seedListText,fixtureTaskOptions})',{esc,taskName:v=>v,root:{dataset:{}}});
const PROFILE='r5-fixture-20261031';
const plain=x=>JSON.parse(JSON.stringify(x));  // arrays from the vm context are another realm's
// 11-10 (user): Remote fixes one seed per task; read the table from live.js so this test follows it.
const REMOTE=vm.runInNewContext('('+source.match(/const REMOTE_SEEDS=(\{[^;]*\});/)[1]+')');
const remoteOptions=[
  {value:'pick_place_counter_to_sink',label:'Counter → Sink',group:'',seeds:[101,102]},
  {value:'turn_on_microwave@'+PROFILE,label:'turn_on_microwave',group:'',seeds:[101,102]},
  {value:'pick_place_counter_to_cabinet@'+PROFILE,label:'pick_place_counter_to_cabinet',group:'',seeds:[101,102]},
];

test('every task Remote offers has exactly one fixed seed with verified pictures',()=>{
  assert.ok(Object.keys(REMOTE).length>=15);
  for(const [task,seeds] of Object.entries(REMOTE)){
    assert.equal(seeds.length,1,task);
    const entry=manifest.tasks.find(t=>t.task_id===task);
    assert.ok(entry,task);
    for(const seed of seeds){
      const row=entry.seeds.find(s=>s.seed===seed);
      assert.ok(row?.pictures,`${task} ${seed}`);
      for(const file of [row.start,row.done]){
        const bytes=fs.readFileSync(path.join(UI,'tasks',file));
        assert.equal(bytes.subarray(0,2).toString('hex'),'ffd8',file);  // a JPEG
        assert.ok(bytes.length<200_000,`${file} is small`);
      }
      assert.ok(row.marks.length>=1&&row.marks.every(m=>m.circle&&m.circle.r>0),'object or button is circled');
      assert.ok(row.alt_start&&row.alt_done&&row.rule&&row.sentence.some(s=>s.mark==='o'));
    }
  }
  // Pick/place: the object is circled and the target outlined with an arrow; the microwave: the button circled.
  const sink=manifest.tasks.find(t=>t.task_id==='pick_place_counter_to_sink').seeds[0].marks[0];
  assert.equal(sink.kind,'move');assert.ok(sink.region.points.length>=3&&sink.arrow.length===4);
  const press=manifest.tasks.find(t=>t.task_id==='turn_on_microwave').seeds[0].marks[0];
  assert.equal(press.kind,'press');assert.match(press.part,/start_button/);
});

test('cards state success rule v2 and the remaining check gaps',()=>{
  const by=id=>manifest.tasks.find(t=>t.task_id===id);
  // Success rule v2 (43ebfe2): either arm presses, so the microwave card names no hand; the three fixed tasks
  // carry no defect; "both hands" wherever release counts.
  assert.equal(/\b(left|right)\b/i.test(by('turn_on_microwave').rule+(by('turn_on_microwave').note||'')),false);
  assert.match(by('pick_place_counter_to_cabinet').note,/loose/);assert.match(by('pick_place_counter_to_cabinet').rule,/both hands/);
  for(const id of ['heat_kebab_sandwich','prepare_coffee','open_stand_mixer_head'])assert.equal(by(id).defect,null,id);
  assert.match(by('prepare_coffee').rule,/started with the mug already upright under the outlet/);
  assert.match(by('heat_kebab_sandwich').rule,/door is shut and the timer was set with the door shut/);
  assert.match(by('open_stand_mixer_head').note,/seed 101/);
  for(const t of manifest.tasks)assert.equal(/left hand|left arm/i.test(t.rule),false,t.task_id);
  // A seed whose goal state is not a native success has no pictures, and says why.
  const mixer101=by('open_stand_mixer_head').seeds.find(s=>s.seed===101);
  assert.equal(mixer101.pictures,false);assert.match(mixer101.reason,/not a native success/);
  // The public manifest never carries host paths.
  assert.equal(JSON.stringify(manifest).includes('/home/'),false);
  for(const t of manifest.tasks)for(const s of t.seeds)if(s.pictures){
    assert.ok(fs.existsSync(path.join(UI,'tasks',s.start))&&fs.existsSync(path.join(UI,'tasks',s.done)),`${t.task_id} ${s.seed}`);
  }
});

test('cards: family tabs, search, selected card with marks, text card without pictures',()=>{
  const cards=api.taskPickerCards(remoteOptions,manifest);
  assert.deepEqual(plain(cards.map(c=>c.task_id)),['pick_place_counter_to_sink','turn_on_microwave','pick_place_counter_to_cabinet']);
  // Only families with offered tasks get a tab; Counter → Sink goes with cabinet/sink.
  assert.deepEqual(plain(api.taskPickerFamilies(cards).map(f=>[f.id,f.n])),[['B',1],['D',2]]);
  const toolbar=api.taskPickerToolbarHtml(cards,'all');
  assert.match(toolbar,/All <i class="tp-n">3<\/i>/);assert.match(toolbar,/Buttons &amp; knobs <i class="tp-n">1<\/i>/);assert.match(toolbar,/Cabinet &amp; sink <i class="tp-n">2<\/i>/);
  assert.equal(toolbar.includes('Open &amp; close'),false);
  assert.deepEqual(plain(cards.filter(c=>api.taskPickerMatches(c,'D','')).map(c=>c.task_id)),['pick_place_counter_to_sink','pick_place_counter_to_cabinet']);
  assert.deepEqual(plain(cards.filter(c=>api.taskPickerMatches(c,'all','microwave')).map(c=>c.task_id)),['turn_on_microwave']);
  const sink=api.taskCardHtml(cards[0],{selected:true,seed:102});
  assert.match(sink,/role="radio" aria-checked="true" data-task-card="pick_place_counter_to_sink"/);
  assert.match(sink,/src="\.\/tasks\/pick_place_counter_to_sink-102-start\.jpg" alt="Start: [^"]+"/);
  assert.match(sink,/src="\.\/tasks\/pick_place_counter_to_sink-102-done\.jpg" alt="Done: [^"]+"/);
  assert.match(sink,/class="tp-mark-object"/);assert.match(sink,/class="tp-mark-target"/);assert.match(sink,/class="tp-mark-region tp-step-only"/);assert.match(sink,/marker-end="url\(#tp-arrow-/);
  assert.match(sink,/<b class="tp-o">[^<]+<\/b>/);assert.match(sink,/<b class="tp-b">sink<\/b>/);
  // 11-10 (user): only the description; no counts/seeds line, no done rule, no known gap under it.
  for(const gone of ['tp-meta','Counts as done','1 object','seeds 101, 102','tp-rule'])assert.equal(sink.includes(gone),false,gone);
  const microwave=api.taskCardHtml(cards[1],{seed:101});
  assert.match(microwave,/aria-checked="false"/);assert.equal(microwave.includes('No object'),false);
  const cabinet=api.taskCardHtml(cards[2],{seed:101});
  assert.equal(cabinet.includes('Known gap'),false);assert.match(cabinet,/class="tp-sentence"/);
  // A seed without pictures (e.g. main's 25 sink seeds) is a text card: no <img>, never a broken picture.
  const text=api.taskCardHtml(cards[0],{seed:117});
  assert.equal(text.includes('<img'),false);assert.match(text,/No picture for seed 117/);
  // Without a manifest every task is still offered, as text.
  const bare=api.taskPickerCards(remoteOptions,null);
  assert.equal(bare.length,3);assert.equal(api.taskCardHtml(bare[1],{seed:101}).includes('<img'),false);
});

test('marks are drawn from numbers only; one group per step, no numbers on the picture (11-10, design C)',()=>{
  const svg=api.taskMarksSvg([{circle:{cx:'10"><script>',cy:20,r:5},n:1},{circle:{cx:50,cy:60,r:9},region:{points:[[1,2],[3,4],[5,6]]},arrow:[50,60,300,200],n:2}],'x');
  assert.equal(svg.includes('<script>'),false);
  assert.match(svg,/data-tp-mark="1"/);assert.match(svg,/data-tp-mark="2"/);assert.equal(/<text/.test(svg),false);
  assert.match(svg,/points="1,2 3,4 5,6"/);assert.match(svg,/class="tp-mark-arrow tp-step-only"/);
  assert.equal(api.seedListText(Array.from({length:25},(_,i)=>101+i)),'seeds 101–125');
  assert.equal(api.seedListText([101]),'seed 101');assert.equal(api.seedListText([102,101,107]),'seeds 101, 102, 107');
  assert.match(api.taskSeedChipsHtml([101,102],'102',false),/data-task-seed="102" aria-pressed="true"/);
  assert.match(api.taskSeedChipsHtml([101],'101',true),/disabled/);
});

test('the form still submits the same task_id and seed; the select stays, cards only set it',()=>{
  assert.match(source,/<label class="ab-launch-field" hidden data-task-select>Task<select name="task_id" aria-label="Task" required><\/select><\/label>/);
  assert.match(source,/form\.task_id\.value=card\.dataset\.taskCard;\s*(?:if\(same\)updatePreview\(\);else )?form\.task_id\.dispatchEvent\(new Event\('change',\{bubbles:true\}\)\);/);
  assert.match(source,/form\.seed\.value=chip\.dataset\.taskSeed;\s*form\.seed\.dispatchEvent\(new Event\('change',\{bubbles:true\}\)\);/);
  assert.match(source,/tasks:\[profile\.task_id\],seeds:\[Number\(form\.seed\.value\)\]/);
  // Errors loading the pictures are shown, and the cards fall back to text.
  assert.match(source,/Task pictures could not load: \$\{error\?\.message\|\|String\(error\)\}/);
  assert.match(source,/Picture could not load/);
});

test('both themes and phone width are styled',()=>{
  assert.match(html,/#attentionbench-clear \.tp-grid\{display:grid;grid-template-columns:minmax\(200px,280px\) minmax\(0,1fr\)/,'H3: list left, preview right');
  assert.match(html,/@media \(max-width:760px\)\{\s*#attentionbench-clear \.tp-grid\{grid-template-columns:1fr\}/);
  const dark=html.slice(html.indexOf('<style id="ab-dark-theme">'));
  assert.match(dark,/\[data-theme="dark"\] button\.tp-card\{/);assert.match(dark,/\[data-theme="dark"\] \.tp-defect\{/);
  assert.match(html,/button\.tp-card:focus-visible\{outline:3px solid var\(--orange\)/);
});

test('H3 (user 11-10): text list on the left, pointed task previewed large with its marks',()=>{
  const live=require('node:fs').readFileSync(require('node:path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/function taskListItemHtml\(card,selected\)/);
  assert.match(live,/function taskPreviewHtml\(card,seed,extra=''\)/);
  assert.match(live,/taskCardHtml\(card,\{selected:false,seed\}\)\.replace/,'the preview reuses the card with its marks');
  assert.match(live,/addEventListener\('pointerover'/);
  assert.match(live,/addEventListener\('pointerleave',\(\)=>\{picker\.preview=null;previewTask\(picker\.rest\|\|form\.task_id\.value\);\}\)/,'leaving returns to the chosen task (or the first listed one while a search hides it)');
  assert.match(live,/querySelectorAll\('\.tp-item\[data-task-card\](?:,\.tp-item\[data-task-bundle\])?'\)/,'arrow keys move along the list (11-25: and the bundles)');
});

test('the task list is as tall as the preview and scrolls inside; families head the list (user 11-10)',()=>{
  assert.match(html,/#attentionbench-clear \.tp-list\{display:flex;flex-direction:column;gap:8px;height:0;min-height:100%;overflow-y:auto/);
  assert.match(html,/\.tp-grid\{display:grid;grid-template-columns:minmax\(200px,280px\) minmax\(0,1fr\);gap:16px;align-items:stretch\}/);
  const live=require('node:fs').readFileSync(require('node:path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/function taskListGroupsHtml\(cards,chosen[,)]/);
});


test('one seed control: the picker hides the old Scene seed dropdown once pictures load (user 11-10)',()=>{
  const live=require('node:fs').readFileSync(require('node:path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/const seedField=form\.seed\.closest\('label'\)[^;]*;\s*if\(seedField\)seedField\.hidden=true;/);
  assert.match(live,/note\.classList\.add\('tp-seed-note'\);box\.append\(note\)/,'the seed note stays visible under the chips');
});

test('seed chips sit inside the chosen task\'s preview card, not in a loose row (user 11-10)',()=>{
  const live=require('node:fs').readFileSync(require('node:path').join(__dirname,'../ui/live.js'),'utf8');
  assert.match(live,/previewed\.value===form\.task_id\.value\?picker\.chips:''/);
  assert.match(live,/box\.querySelector\('\[data-task-seeds\]'\)\.innerHTML='';/);
  assert.match(html,/\.tp-preview-card \.tp-seeds\{/);
});

test('design C: steps come from the description words, the crop keeps every mark clear of the DONE inset',()=>{
  const sentence=[{text:'Put the '},{mark:'o',text:'kebab skewer'},{text:' and '},{mark:'o',text:'baguette'},{text:' in the '},{mark:'b',text:'toaster oven'},{text:'.'}];
  const four=[{n:1},{n:2},{n:3},{n:4}];
  assert.deepEqual([...api.taskSteps('heat_kebab_sandwich',sentence,four)],['Put the kebab skewer in the toaster oven','Put the baguette in the toaster oven','Close the door','Set the timer']);
  assert.equal(api.taskSteps('heat_kebab_sandwich',sentence,four.slice(0,3)),null,'a mark count that does not fit the template shows no list');
  assert.equal(api.taskSteps('turn_on_microwave',sentence,[{n:1}]),null);
  const marks=[{circle:{cx:300,cy:330,r:30}},{circle:{cx:520,cy:270,r:16}},{region:{points:[[460,240],[525,240],[525,320],[460,320]]}}];
  const c=api.taskCrop(marks);
  assert.ok(c&&c.w<900&&Math.abs(c.h-c.w*9/16)<1e-6&&c.x>=0&&c.y>=0&&c.x+c.w<=960.01&&c.y+c.h<=540.01);
  assert.ok(270-56>=c.x-1&&(525+56<=c.x+c.w*.62+1||360+56<=c.y+c.h*.56+1),'all marks inside, ending left of or above the inset');
  assert.equal(api.taskCrop([]),null);
});

test('a family tab lists only its own tasks and moves a filtered-out choice to its first task; a search only filters (user 11-11)',()=>{
  const live=source;
  assert.doesNotMatch(live,/c\.value===form\.task_id\.value\|\|taskPickerMatches/,'the chosen task is no longer forced into every tab');
  assert.match(live,/const visible=cards\.filter\(c=>taskPickerMatches\(c,picker\.tab,picker\.query\)\)/);
  assert.match(live,/const t=tab\.dataset\.taskTab[\s\S]{0,200}picker\.tab=t;[\s\S]{0,500}else \{pickFirstListed\(\);/);  // 11-25: the Bundles tab picks the Easy bundle instead
  assert.match(live,/picker\.query=event\.target\.value;renderTaskPicker\(\)/,'typing never changes the chosen task');
  assert.match(live,/picker\.rest=(?:listedBundle\?`bundle:\$\{listedBundle\.id\}`:)?\(visible\.find\(c=>c\.value===form\.task_id\.value\)\|\|visible\[0\]\)/,'leaving the list shows a listed task');
  assert.match(live,/if\(listed\.length&&!listed\.some\(c=>c\.value===form\.task_id\.value\)\)\{\s*form\.task_id\.value=listed\[0\]\.value;/);
});

test('Franka scene-0 card and preview use a START image with empty marks and no goal image',()=>{
  const instruction='Press the microwave start button.';
  const manifest={schema:'attentionbench.task-picker.franka.v1',seed:7,scene_index:0,tasks:[{
    task_id:'turn_on_microwave',env_name:'TurnOnMicrowave',title:'TurnOnMicrowave',seeds:[{
      seed:7,pictures:true,start:'franka/turn_on_microwave-start.jpg',done:null,
      alt_start:'Scene 1 of 3 · the first scene of every submission for this task · '+instruction,
      alt_done:'',marks:[],sentence:[{text:instruction}]}]}]};
  const opts=[{value:'turn_on_microwave',label:'TurnOnMicrowave',family:'atomic_seen',family_label:'Atomic · seen',seeds:[7]}];
  const card=api.taskPickerCards(opts,manifest)[0];
  assert.equal(card.pictures.has(7),true);
  const html=api.taskCardHtml(card,{seed:7});
  assert.match(html,/<img src="\.\/tasks\/franka\/turn_on_microwave-start.jpg"/);
  assert.match(html,/title="Scene 1 of 3 · the first scene of every submission for this task/);
  assert.match(html,/Goal picture not available/);
  assert.match(html,/<span class="tp-sentence">Press the microwave start button\.<\/span>/);
  assert.equal((html.match(/<img /g)||[]).length,1);
  assert.doesNotMatch(html,/tasks\/(null|undefined)|tp-mark-object|tp-mark-target|tp-step-n|transform:scale/);
  assert.equal(api.taskCrop([]),null);
  assert.equal(api.taskSteps('prepare_coffee',[{text:instruction}],[]),null);
  assert.doesNotThrow(()=>api.taskMarksSvg([],'franka'));
  const preview=vm.runInNewContext(code+'\ntaskPreviewHtml',{esc,taskName:v=>v,root:{dataset:{}}})(card,7);
  assert.match(preview,/data-task-preview-card="turn_on_microwave"/);
  assert.match(preview,/Goal picture not available/);
  const sources=vm.runInNewContext(source.slice(source.indexOf('  function taskPictureSources('),source.indexOf('  // 11-09: a stopped run'))+'\ntaskPictureSources');
  assert.deepEqual([...sources(preview)],['./tasks/franka/turn_on_microwave-start.jpg']);
  for(const missing of [null,{tasks:[]}]){
    const bare=api.taskPickerCards(opts,missing)[0];
    assert.equal(bare.pictures.size,0);
    const text=api.taskCardHtml(bare,{seed:7});
    assert.match(text,/No picture for seed 7/);assert.match(text,/Goal picture not available/);
    assert.doesNotMatch(text,/<img/);
  }
});


test('all 50 Franka cards use curated text and honest seed-7 examples, including optional official goals',()=>{
  const manifest=JSON.parse(fs.readFileSync(path.join(UI,'tasks/franka/manifest.json'),'utf8'));
  const copy=JSON.parse(fs.readFileSync(path.join(UI,'../franka365/task_text.json'),'utf8'));
  const cards=api.taskPickerCards(manifest.tasks.map(t=>({value:t.task_id,label:t.env_name,seeds:[19]})),manifest);
  assert.equal(cards.length,50);
  for(const card of cards){
    assert.equal(card.title,copy[card.task_id].title);
    const html=api.taskCardHtml(card,{seed:19});
    // 11-23 (user): the two "Example …" lines are gone from the card and its preview (visible text; the pictures keep them as alt text).
    const visible=h=>h.replace(/<[^>]*>/g,' ');
    assert.doesNotMatch(visible(html),/Example scene|Example goal state|draws its 3 scenes/);
    assert.doesNotMatch(visible(api.taskCardHtml(card,{seed:19,picturesOnly:true})),/Example scene|Example goal state|draws its 3 scenes/);
    assert.match(html,/class="tp-sentence"/);
    const done=manifest.tasks.find(t=>t.task_id===card.task_id).seeds[0].done;
    if(done){
      assert.ok(html.includes(`./tasks/${done}`));
      assert.doesNotMatch(html,/Goal picture not available/);
      assert.equal((html.match(/<img /g)||[]).length,2);
    }else{
      assert.match(html,/Goal picture not available/);
      assert.equal((html.match(/<img /g)||[]).length,1);
    }
    assert.ok(html.includes(`./tasks/franka/${card.task_id}-start.jpg`));
    const seedRow=manifest.tasks.find(t=>t.task_id===card.task_id).seeds[0];
    // Franka ids overlap OpenArm's step table; a Franka card lists only the steps its own manifest row carries.
    assert.equal((html.match(/data-tp-step=/g)||[]).length,seedRow.step_texts?seedRow.step_texts.length:0);
    assert.equal((html.match(/data-tp-mark=/g)||[]).length,seedRow.marks.length);
    assert.deepEqual(plain(card.sentence),copy[card.task_id].sentence);
  }
  const card=cards[0],shown=card.pictures.get(7);
  shown.done=`franka/${card.task_id}-done.jpg`;
  shown.alt_done='Example from an official demonstration (not this scene).';
  const html=api.taskCardHtml(card,{seed:19,picturesOnly:true});
  assert.match(html,/Example from an official demonstration \(not this scene\)/);
  assert.equal((html.match(/<img /g)||[]).length,2);
  assert.doesNotMatch(html,/<button|tp-title/);
});
