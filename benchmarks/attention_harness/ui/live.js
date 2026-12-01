(function () {
  const root = document.getElementById('attentionbench-clear');
  let launchRequested = location.hash === '#new-run';
  if (!root || root.dataset.mode !== 'live') return;

  const frankaMode = root.dataset.embodiment === 'franka';
  if(frankaMode)document.querySelector('[data-boot-embodiment]')?.replaceChildren(document.createTextNode('FRANKA · ROBOCASA365'));
  const DEBUG_VIEW = new URLSearchParams(location.search).get('debug') === '1';
  const initialSelection = new URL(location.href).searchParams;
  function experimentFromHash(hash) { return /^#exp=(devexp-[a-f0-9]{24})$/.exec(hash || '')?.[1] || null; }
  function restoredExperiment(hash, items) {const id=experimentFromHash(hash);return id && items.some(item=>item.experiment_id===id) ? id : null;}
  const initialExperiment=experimentFromHash(location.hash);
  let experimentRestored=false;
  const view = root.querySelector('.view');
  let currentSnapshot = null;
  root.dataset.operatorView = String(!DEBUG_VIEW);
  const workspace=document.createElement('div');workspace.className='ab-workspace ab-enter';
  view.before(workspace);workspace.append(view);
  const sidebar=document.createElement('aside');sidebar.className='ab-sidebar';sidebar.dataset.sidebar='';sidebar.setAttribute('aria-label','Tasks and Attention policy');workspace.prepend(sidebar);
  const sidebarToggle=document.createElement('button');sidebarToggle.type='button';sidebarToggle.dataset.sidebarToggle='';sidebarToggle.className='ab-sidebar-toggle';sidebarToggle.textContent='☰ Tasks';workspace.before(sidebarToggle);
  if(!DEBUG_VIEW){sidebarToggle.setAttribute('aria-label','Tasks');sidebarToggle.title='Show or hide the task list (T)';sidebarToggle.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10"/></svg><span>Tasks</span><i class="op-count" data-op-count hidden>0</i>';}
  root.querySelector('.ribbon').textContent = DEBUG_VIEW ? 'LIVE OPERATIONS · PERSISTED ATTENTION STORE' : 'TIDYBOT · LIVE OPERATIONS';
  root.querySelector('.demo').innerHTML = `${DEBUG_VIEW ? '● STORE' : ''}`;
  const devTag=document.createElement('span');devTag.className='op-dev-tag';devTag.textContent='Development test · not counted in comparisons';devTag.hidden=true;
  const alertsButton=document.createElement('button');alertsButton.type='button';alertsButton.className='op-alerts ab-shell-pill icon';alertsButton.title='Play a sound and show a notification when the robot needs your help';
  // Light | Dark and Home · Run · Memory come from shell.js, so the cover, this page and Memory share one bar and one theme key.
  // Without shell.js (bare test pages) the page keeps the saved theme and builds no switcher.
  const shell=window.AttentionShell||null;
  const themeButton=shell?shell.themeSwitch():document.createElement('div');
  function applyMainTheme(name){const dark=name==='dark';document.documentElement.dataset.theme=dark?'dark':'light';root.dataset.theme=dark?'dark':'light';}
  if(shell){shell.onTheme(applyMainTheme);applyMainTheme(shell.theme());}else{let saved='light';try{saved=localStorage.getItem('attention.theme')||'light'}catch(_){}applyMainTheme(saved);}
  const pages=shell?shell.pageSwitcher(frankaMode?'franka':'run'):document.createElement('nav');if(!shell)pages.innerHTML='<a href="/ui/memory.html" data-page="memory">Memory<b class="ab-badge" hidden></b></a>';
  const memoryLink=pages.querySelector('a[data-page="memory"]');
  const memoryCounts=new Map();let memoryPulseTimer=null;
  function updateMemoryLink(snapshot){
    if(!memoryLink)return;  // the replay tab set has no Memory tab
    const id=snapshot?.dev_v2?.experiment_id||null;
    memoryLink.href=id?'/ui/memory.html#exp='+encodeURIComponent(id):'/ui/memory.html';
    const ids=new Set((snapshot?.memory?.dev_v2?.retrievals||[]).flatMap(r=>(r.entries||[]).map(e=>e.memory_id)).filter(Boolean));
    const count=ids.size,badge=memoryLink.querySelector('.ab-badge');
    const previous=id?memoryCounts.get(id):undefined;
    if(id){if(previous!=null&&count>previous){memoryLink.classList.remove('pulse');void memoryLink.offsetWidth;memoryLink.classList.add('pulse');clearTimeout(memoryPulseTimer);memoryPulseTimer=setTimeout(()=>memoryLink.classList.remove('pulse'),4000)}memoryCounts.set(id,count)}
    badge.hidden=count===0;badge.textContent=count||'';
  }

  // 11-25 (user: "they should set their wage ... adjustable just on top of the run page and the leaderboard should change
  // accordingly"): a wage box in the top bar. It is the viewer's own (kept in this browser); the run list's places and money,
  // the bundle leaderboards and the score explanations use it at once. Nobody else's view changes.
  const WAGE_KEY='attention.wage';
  function wageControl(){
    let saved=null;try{saved=localStorage.getItem(WAGE_KEY);}catch{}
    if(saved!=null&&saved!=='')LiteModel.setWage(saved);
    const box=document.createElement('label');box.className='op-wage';
    box.title=`What an hour of a person's time is worth when runs are priced: Dev + Eval tokens + time on the run's page × this wage. It changes only your own view of the rankings; the default is $${LiteModel.DEFAULT_WAGE}/h.`;
    // 11-25 (user): the standard wages ($15, $50, $100) are one click; the field takes any other.
    box.innerHTML=`<span class="op-wage-word">Your time</span><span class="op-wage-presets" role="group" aria-label="Standard wages">${LiteModel.STANDARD_WAGES.map(w=>`<button type="button" data-wage-preset="${w}" aria-pressed="false">$${w}</button>`).join('')}<span class="op-wage-field"><b>$</b><input type="number" inputmode="decimal" min="0" max="${LiteModel.MAX_WAGE}" step="5" data-wage aria-label="Your time is worth, in dollars per hour"><span class="op-wage-unit">/h</span></span></span>`;
    const input=box.querySelector('input');input.value=String(LiteModel.WAGE);
    const pressed=()=>box.querySelectorAll('[data-wage-preset]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.wagePreset)===LiteModel.WAGE)));
    const apply=value=>{const w=LiteModel.setWage(value);try{localStorage.setItem(WAGE_KEY,String(w));}catch{}pressed();renderSidebar();};
    pressed();
    let timer=null;
    input.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>{
      if(input.value===''||!(Number(input.value)>=0))return;
      apply(input.value);
    },150);});
    box.addEventListener('click',event=>{const b=event.target.closest?.('[data-wage-preset]');if(!b)return;event.preventDefault();input.value=b.dataset.wagePreset;apply(b.dataset.wagePreset);});
    input.addEventListener('change',()=>{input.value=String(LiteModel.WAGE);});  // an empty or bad entry shows the wage in use
    return box;
  }
  let noticeController=null;
  if (!DEBUG_VIEW && root.querySelector('.top')) {const top=root.querySelector('.top'),actions=document.createElement('div');actions.className='op-top-actions';const noticeHost=document.createElement('div');noticeHost.className='ab-notices-host';top.classList.add('ab-shell-top');sidebarToggle.classList.add('ab-shell-ctx');devTag.classList.add('ab-shell-flag');actions.classList.add('ab-shell-actions');{const wageBox=typeof LiteModel!=='undefined'&&LiteModel.setWage?wageControl():null;if(wageBox)actions.append(wageBox);}actions.append(alertsButton,themeButton);top.prepend(sidebarToggle);const brand=top.querySelector('.brand'),spacer=document.createElement('span');spacer.className='ab-shell-sp';if(brand){brand.after(pages,spacer);const logo=brand.querySelector('b');logo.classList.add('ab-shell-logo');shell?.turnLogo(logo,frankaMode?'franka':'run');const toCover=()=>{location.href='/ui/home.html'};brand.style.cursor='pointer';brand.title='Back to the cover';brand.setAttribute('role','link');brand.tabIndex=0;brand.addEventListener('click',toCover);brand.addEventListener('keydown',e=>{if(e.key==='Enter')toCover();});}else top.append(pages,spacer);top.append(actions);const banner=document.createElement('div');banner.className='ab-run-notice-banner';banner.hidden=true;top.after(banner);noticeController=window.AttentionNotices.createNotices({mount:noticeHost,banner,experiment:()=>currentSnapshot?currentSnapshot.dev_v2?.experiment_id:initialExperiment,run:()=>currentSnapshot?.run?.run_id,canRunAgain:()=>!!currentSnapshot?.dev_v2&&isTerminal(currentSnapshot),onRunAgain:()=>{const button=view.querySelector('[data-open-run-again]');button?.click()}});window.AttentionNotices.installFetchCapture(noticeController);/* 11-25 (user): help sounds are on by default, so their bell sits in the top bar on every page (was only in 02 Progress & help while a run was live) */}
  let runs = [];
  let launches = [];
  let devSessions = [];
  let selectedDev = initialSelection.get("dev");
  let launchOptions = null;
  let launchOptionsLoading = false;
  let selectedRun = initialSelection.get('run');
  let selectedRequest = null;
  let lastRendered = '', lastDrawn = '', lastParts = null;
  let orchestrator = null;
  const gatewayPage = root.dataset.gateway === '1';  // Served by the public gateway: signed in, this person's runs only.
  let orchestratorExpectedUnavailable = root.dataset.remote === '1' || gatewayPage;  // neither the lobby nor the gateway has an orchestrator
  if(gatewayPage){
    const send=window.fetch.bind(window);
    const guest=root.dataset.guest==='1';  // Anyone may watch; an invite code is what lets a person start a run.
    window.fetch=async(...args)=>{const response=await send(...args);if(response.status===401&&!guest)location.assign('/login');return response;};
    const out=document.createElement('button');out.type='button';out.className='ab-button-quiet';out.dataset.signOut='';out.textContent=guest?'Enter invite code':'Sign out';
    out.addEventListener('click',async()=>{if(!guest)await fetch('/api/session',{method:'DELETE',headers:{'X-Attention-Token':root.dataset.controlToken||''}});location.assign('/login');});
    root.querySelector('.op-top-actions')?.append(out);
    if(guest)document.addEventListener('click',event=>{if(event.target.closest?.('[data-open-launch],[data-open-run-again]')){event.preventDefault();event.stopPropagation();location.assign('/login');}},true);
  }
  let orchestratorError = 'Orchestrator not connected';
  let sessionHistory = [];
  let sessions = [];
  let sessionFilter = 'all';
  let runFilter = 'current';
  let selectedSkill = null;
  let activeAttemptDag = null;
  let dagActionMessage = '';
  let historyGraph = null;
  let historyLoadedAt = 0;
  let observedRunPhase = null;
  let newlyLinkedRun = null;
  let refreshing = false;
  let refreshQueued = false;
  const draftCache = new Map();
  const runViewState=new Map(), replayPlayback=new Map(), switchRequests=new Map();
  let historyNotice=null;
  let sidebarQuery='',sidebarMessage='',linkedSource=null,linkedRelation='policy_change',linkedConfiguration=null;
  window.Lobby=window.Lobby||new Proxy({enabled:false,isMine:()=>true,isActive:()=>false,visible:()=>true,groupOf:()=>null,tone:()=>null,statusWord:()=>null,card:()=>null},{get:(t,k)=>k in t?t[k]:()=>''});
  let sidebarFilter='all';
  const preference=(key,value)=>{try {if(value===undefined)return localStorage.getItem(key);localStorage.setItem(key,value);}catch(_){}};
  // 11-18 (user: cramped on a laptop): without a saved choice the run list starts closed below 1500 px of width (Tasks opens it).
  let sidebarOpen=preference('attention.sidebar-open')===null?!matchMedia('(max-width:1499px)').matches:preference('attention.sidebar-open')!=='false';
  let policyControllerElement=null;
  const expandedHistory=new Set();
  const taskGroupChoices=new Map();
  sidebarFilter=['all','running','queued','needs','failed','succeeded'].includes(preference('attention.sidebar-filter'))?preference('attention.sidebar-filter'):'all';
  // 11-10 (user): the run list is flat by default (one card per run) with Task / Who chips; grouping moved under "More".
  let runListMode=preference('attention.sidebar-layout')==='grouped'?'grouped':'flat',sidebarTask=preference('attention.sidebar-task')||'';
  function sidebarLayout(){sidebar.hidden=!sidebarOpen;workspace.dataset.sidebarOpen=String(sidebarOpen);sidebarToggle.setAttribute('aria-expanded',String(sidebarOpen));}
  sidebarToggle.addEventListener('pointerdown',event=>event.preventDefault());
  sidebarToggle.addEventListener('click',()=>{sidebarOpen=!sidebarOpen;preference('attention.sidebar-open',String(sidebarOpen));sidebarLayout();});
  sidebarLayout();
  // Drag the task list's right edge (or press ←/→ on it) to resize; double-click resets. Per-viewer width (10-30).
  const sidebarResizer=document.createElement('div');
  sidebarResizer.className='ab-sidebar-resizer';sidebarResizer.tabIndex=0;sidebarResizer.title='Drag to resize · double-click to reset';
  sidebarResizer.setAttribute('role','separator');sidebarResizer.setAttribute('aria-orientation','vertical');sidebarResizer.setAttribute('aria-label','Resize task list');
  sidebar.after(sidebarResizer);
  function sidebarWidth(px){
    const max=Math.max(280,Math.min(560,innerWidth-600)),width=Math.round(Math.min(max,Math.max(280,px)));  // 11-25 (user): 280 px at least
    workspace.style.setProperty('--ab-sidebar-w',`${width}px`);
    sidebarResizer.setAttribute('aria-valuemin','240');sidebarResizer.setAttribute('aria-valuemax',String(max));sidebarResizer.setAttribute('aria-valuenow',String(width));
    return width;
  }
  function restoreSidebarWidth(){
    const saved=Number(preference('attention.sidebar-width'));
    if(saved)sidebarWidth(saved);else{workspace.style.removeProperty('--ab-sidebar-w');sidebarResizer.removeAttribute('aria-valuenow');}
  }
  restoreSidebarWidth();
  window.addEventListener('resize',restoreSidebarWidth);
  sidebarResizer.addEventListener('pointerdown',event=>{
    if(event.button!==0)return;
    event.preventDefault();
    const start=event.clientX,startWidth=sidebar.getBoundingClientRect().width;
    let width=startWidth;
    sidebarResizer.setPointerCapture(event.pointerId);workspace.dataset.resizing='';
    const move=e=>{width=sidebarWidth(startWidth+e.clientX-start);};
    const end=()=>{sidebarResizer.removeEventListener('pointermove',move);sidebarResizer.removeEventListener('pointerup',end);sidebarResizer.removeEventListener('pointercancel',end);delete workspace.dataset.resizing;preference('attention.sidebar-width',String(width));};
    sidebarResizer.addEventListener('pointermove',move);sidebarResizer.addEventListener('pointerup',end);sidebarResizer.addEventListener('pointercancel',end);
  });
  sidebarResizer.addEventListener('dblclick',()=>{preference('attention.sidebar-width','');restoreSidebarWidth();});
  sidebarResizer.addEventListener('keydown',event=>{
    if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;
    event.preventDefault();
    preference('attention.sidebar-width',String(sidebarWidth(sidebar.getBoundingClientRect().width+(event.key==='ArrowRight'?16:-16))));
  });
  // 11-14 (user): the sticky Running / Stop bar above the workspace is gone; a running run is opened from its rail card, and its own page has Stop and Pause.
  let deferredSelection = null;
  const pendingControls = new Set();
  const submissionReceipts = new Map();
  const previewTransfers = new WeakMap();
  const replaySelections = new Map();
  const cameraChoices = new Map();
  const handReplayCache = new Map();
  // 11-20 (user): the chosen camera stays chosen when another try, attempt or run is opened (one choice for the page;
  // a view that recording lacks falls back to the overview for it without forgetting the choice).
  function cameraContext() { return 'page'; }
  function cameraChoice(snapshot) { return cameraChoices.get(cameraContext(snapshot))||'external'; }
  function cameraStation(snapshot) {
    const chosen=snapshot.station.camera_views?.[cameraChoice(snapshot)];
    return chosen ? {...snapshot.station,camera_url:chosen.preview_url,camera_preview_url:chosen.preview_url,
      camera_state_url:chosen.state_url||chosen.preview_url.replace('/preview-frame?','/preview-state?')} : snapshot.station;
  }
  let previewPolling = false;
  let previewRefreshQueued = false;
  let previewController = null;
  let previewHiddenReadAt = 0;
  let previewReading = null;
  let renderedPreview = null;
  const v2MonitorIdentities = new Map();
  function previewKey(snapshot) {
    return `${snapshot.run.run_id}:${snapshot.station.camera_monitor_identity || snapshot.station.camera_attempt_id}:${snapshot.station.camera_views?cameraChoice(snapshot):''}:${stored(`attention.history:${snapshot.run.run_id}`)||'live'}`;
  }
  function knownAge(value) {
    return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null;
  }
  function showPreviewState() {
    const badge = view.querySelector('[data-preview-freshness]');
    const frame = view.querySelector('#ab-camera-frame[data-live-stream-key]');
    if (!badge || !frame || !currentSnapshot) return;
    const key = previewKey(currentSnapshot);
    const source = previewReading?.key === key ? previewReading : null;
    const rendered = renderedPreview?.key === key ? renderedPreview : null;
    const meta = source?.meta || {state:'connecting',phase:'unknown'};
    const baseAge = knownAge(rendered?.age);
    const age = baseAge != null ? baseAge + (performance.now() - rendered.receivedAt)/1000
      : knownAge(meta.age_seconds) != null ? meta.age_seconds + (performance.now() - source.receivedAt)/1000 : null;
    const terminal = currentSnapshot.station.camera_monitor_terminal || ['ended','terminal_saved'].includes(meta.state);
    const paused = !currentSnapshot.station.camera_monitor_v2 && meta.state === 'waiting' && frame.naturalWidth;
    const state = terminal ? 'terminal_saved' : paused ? 'paused_saved' : rendered?.error ? 'error'
      : meta.state === 'live' && (!frame.naturalWidth || age == null || age > (meta.stale_after_s || 2))
        ? frame.naturalWidth ? 'stale' : 'connecting' : meta.state;
    frame.hidden = !frame.naturalWidth;
    badge.dataset.state = state;
    const seconds = age == null ? 'Frame age unavailable' : `about ${age.toFixed(1)} s ago`;
    const waited = source?.waitingAt == null ? '' : ` · waiting ${((performance.now()-source.waitingAt)/1000).toFixed(0)} s`;
    const phase = DEBUG_VIEW ? meta.phase || 'unknown' : ({env_create:'Getting ready',planner_prepare:'Planning movement',sdk_running:'Moving',execute:'Moving'}[meta.phase] || 'Preparing');
    badge.textContent = state === 'live' ? (DEBUG_VIEW ? `Live preview · frame ${seconds}` : age == null ? 'Live' : `Live · updated ${age.toFixed(1)} s ago`)
      : state === 'stale' ? (DEBUG_VIEW ? `Frame not updated · ${seconds}; phase: ${phase}` : stalePictureCopy(meta.phase, age))
      : state === 'paused_saved' ? 'Camera sampling paused · saved / non-live frame'
      : state === 'terminal_saved' ? frame.naturalWidth ? 'Last frame · saved / non-live' : 'Execution ended · no saved frame in this viewer; open historical recording'
      : ['waiting','waiting_first_frame','initializing','starting','connecting'].includes(state)
        ? (DEBUG_VIEW ? `Waiting for the first real camera frame · phase: ${phase}${waited}` : `${phase==='Preparing'?'Starting the camera':phase}${waited.replace(' · waiting',' ·')}`)  // 11-25: no debug words on the public page
      : state === 'error' ? `Preview error · ${DEBUG_VIEW ? rendered?.error || meta.error || meta.code || 'unknown' : plainError(rendered?.error || meta.error || meta.code)}; retrying`
      : state === 'offline' ? 'Preview disconnected · retrying; last frame is non-live'
      : 'Live preview unavailable · frame freshness unconfirmed';
    const warning = view.querySelector('[data-picture-warning]');
    if (warning && root.dataset.connection !== 'disconnected') {
      warning.hidden = state === 'live'; warning.textContent = warning.hidden ? '' : badge.textContent;
    }
  }
  function stopPreviewFrames(frame) {
    const transfer = previewTransfers.get(frame);
    if (transfer) {
      transfer.stopped = true; transfer.controller?.abort(); clearTimeout(transfer.timer);
      if (transfer.url) URL.revokeObjectURL(transfer.url);
      previewTransfers.delete(frame);
    }
    previewController?.abort();
    frame.onload = frame.onerror = null;
    frame.removeAttribute('src'); frame.hidden = true;
  }
  // The last frame this browser received for each run. Between tries the stage holds it instead of going blank.
  const heldFrames=new Map();
  function holdFrame(runId,blob,transform){
    const old=heldFrames.get(runId);if(old?.url)URL.revokeObjectURL(old.url);
    heldFrames.set(runId,{blob,transform});
  }
  function heldFrame(runId){
    const held=heldFrames.get(runId);if(!held)return null;
    held.url??=URL.createObjectURL(held.blob);
    return held;
  }
  function startPreviewFrames(frame, station, key) {
    if (previewTransfers.has(frame)) return;
    frame.hidden = !frame.naturalWidth;
    const transfer = {stopped:false, sequence:null, url:null, timer:null, controller:null, failures:0, resumeQueued:false};
    previewTransfers.set(frame, transfer);
    const current = () => !transfer.stopped && frame.isConnected && frame === view.querySelector('#ab-camera-frame') && key === previewKey(currentSnapshot);
    async function receive() {
      if (!current() || document.hidden) return;
      const startedAt = performance.now();
      transfer.controller = new AbortController();
      const timeout = setTimeout(() => transfer.controller?.abort(), 5000);
      try {
        // Combined stations receive identity with the JPEG; old stations keep their existing protocol.
        if (station.camera_monitor_v2 && !station.camera_combined) await refreshPreview();
        if (!current()) return;
        let meta = previewReading?.key === key ? previewReading.meta : null;
        if (station.camera_monitor_v2 && !station.camera_combined && (!meta || !['live','stale'].includes(meta.state) || currentSnapshot.station.camera_monitor_terminal)) {
          transfer.failures++; showPreviewState(); return;
        }
        const url = new URL(frame.dataset.previewUrl || station.camera_preview_url, location.href);
        if (station.camera_combined) {
          url.searchParams.set('combined','1');
          // Retry a failed transfer/decode even if the published sequence has not changed.
          if (transfer.sequence != null && !transfer.failures) url.searchParams.set('after',transfer.sequence);
        } else if (station.camera_monitor_v2) {
          for (const [param,field] of [['episode','episode_id'],['version','version'],['seq','sequence'],['sha','frame_sha256']]) {
            if (meta[field] == null) throw new Error('Missing frame identity');
            url.searchParams.set(param,meta[field]);
          }
        } else if (transfer.sequence != null) url.searchParams.set('after',transfer.sequence);
        const response = await fetch(url.href,{cache:'no-store',signal:transfer.controller.signal});
        if (!current()) return;
        if (response.status === 409 || response.status === 404) {
          // Metadata/frame publication or episode transition race. Drop the
          // response and read identity again; never install an unbound frame.
          transfer.failures++; return;
        }
        if (response.status !== 204) {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          if (station.camera_combined) {
            const stateOnly = response.headers.get('Content-Type')?.startsWith('application/json');
            meta = stateOnly ? await response.json() : JSON.parse(decodeURIComponent(response.headers.get('X-Live-State') || ''));
            if (!current()) return;
            readPreviewState(key,meta);
            if (stateOnly) {transfer.failures=0;showPreviewState();return;}
            if (!['live','stale'].includes(meta.state)) throw new Error('Invalid camera frame state');
          }
          if (station.camera_monitor_v2) {
            for (const [header,field] of [['X-Episode-Id','episode_id'],['X-Frame-Version','version'],['X-Frame-Sequence','sequence'],['X-Frame-Sha256','frame_sha256']]) {
              if (meta[field] == null || response.headers.get(header) !== String(meta[field])) throw new Error('Frame response identity mismatch');
            }
          }
          const blob = await response.blob();
          if (!blob.type.startsWith('image/') || !blob.size || blob.size > 8000000) throw new Error('Invalid camera frame');
          if (!current()) return;
          const url = URL.createObjectURL(blob), previousUrl = transfer.url;
          try {
            const candidate = new Image(); candidate.src = url; await candidate.decode();
            if (!current()) {URL.revokeObjectURL(url);return;}
            transfer.url = url; frame.src = url; frame.hidden = false;
            holdFrame(currentSnapshot.run.run_id,blob,frame.style.transform);
          } catch (error) {URL.revokeObjectURL(url);throw error;}
          finally {if(previousUrl && transfer.url === url)URL.revokeObjectURL(previousUrl);}
          if (!current()) return;
          transfer.sequence = response.headers.get('X-Frame-Sequence');
          const headerAge = response.headers.get('X-Frame-Age');
          const age = headerAge == null || headerAge.trim() === '' ? null : knownAge(Number(headerAge));
          renderedPreview = {key,error:false,sequence:transfer.sequence,
            age:age == null ? null : age + (performance.now()-startedAt)/1000,receivedAt:performance.now()};
        } else if (renderedPreview?.key === key) renderedPreview.error = false;
        transfer.failures = 0; showPreviewState();
      } catch (error) {
        if (current()) {
          const previous = renderedPreview?.key === key ? renderedPreview : {};
          renderedPreview = {...previous,key,error:error.message || 'Network/decode failure'};
          transfer.failures++;showPreviewState();
        }
      } finally {
        clearTimeout(timeout);transfer.controller=null;
        const resumed=transfer.resumeQueued;transfer.resumeQueued=false;
        if (current() && !document.hidden) transfer.timer=setTimeout(receive,resumed?0:Math.min(5000,200*Math.pow(2,Math.min(transfer.failures,5))));
      }
    }
    transfer.receive = receive;
    receive();
  }
  function readPreviewState(key,meta) {
    if (!meta || typeof meta.state !== 'string') throw new Error('Invalid camera metadata');
    // 11-29 (owner): the robot call that finished last in the running practice ticks the pinned plan live (throttled redraw of the plan only).
    if(/^e\d{6}$/.test(String(meta.execution_id||''))){const prev=livePlanStep,st=meta.step&&typeof meta.step==='object'?meta.step:null;livePlanStep={execution_id:meta.execution_id,step:st};if(!prev||prev.execution_id!==meta.execution_id||prev.step?.seq!==st?.seq)scheduleLivePlan();}
    const waitingAt=previewReading?.key===key?previewReading.waitingAt:performance.now();
    previewReading={key,meta,receivedAt:performance.now(),waitingAt};
    // Only a successfully decoded frame clears a decode/download error.
    const resolution=view.querySelector('[data-camera-resolution]');
    if(resolution && meta.source_width && meta.source_height)resolution.textContent=`Source resolution ${meta.source_width} × ${meta.source_height} · live JPEG preview`;
    showPreviewState();
  }
  async function refreshPreview() {
    showPreviewState();
    const frame = view.querySelector('#ab-camera-frame[data-live-stream-key]');
    const snapshot = currentSnapshot;
    if (previewPolling || !frame || !cameraStation(snapshot)?.camera_state_url) return;
    if (cameraStation(snapshot).camera_combined) return;
    if(document.hidden)return;
    previewHiddenReadAt=performance.now();
    const key=previewKey(snapshot),controller=new AbortController();previewController=controller;
    const timeout=setTimeout(()=>controller.abort(),3000);previewPolling=true;
    try {
      const response=await fetch(cameraStation(snapshot).camera_state_url,{cache:'no-store',signal:controller.signal});
      const meta=await response.json();
      if (!response.ok && meta.state !== 'error') throw new Error(`HTTP ${response.status}`);
      if (view.querySelector('#ab-camera-frame')!==frame || previewKey(currentSnapshot)!==key) return;
      readPreviewState(key,meta);
    } catch(error) {
      if(view.querySelector('#ab-camera-frame')===frame && previewKey(currentSnapshot)===key) {
        previewReading={key,meta:{state:'error',error:error.message,phase:'unknown'},receivedAt:performance.now(),waitingAt:previewReading?.key===key?previewReading.waitingAt:performance.now()};showPreviewState();
      }
    } finally {clearTimeout(timeout);previewPolling=false;if(previewController===controller)previewController=null;if(previewRefreshQueued&&!document.hidden){previewRefreshQueued=false;refreshPreview();}}
  }
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden){
      previewRefreshQueued=false;
      previewController?.abort();
      const frame=view.querySelector('#ab-camera-frame[data-live-stream-key]'),transfer=frame&&previewTransfers.get(frame);
      if(transfer){transfer.resumeQueued=false;clearTimeout(transfer.timer);transfer.controller?.abort();}
    }else{
      previewHiddenReadAt=0;
      const frame=view.querySelector('#ab-camera-frame[data-live-stream-key]'),transfer=frame&&previewTransfers.get(frame);
      if(previewPolling)previewRefreshQueued=true;else refreshPreview();
      if(transfer){if(transfer.controller)transfer.resumeQueued=true;else{clearTimeout(transfer.timer);transfer.receive();}}
    }
  });
  function stored(key, value) {
    try {
      if (arguments.length === 1) return sessionStorage.getItem(key);
      if (value == null) sessionStorage.removeItem(key);
      else sessionStorage.setItem(key, value);
    } catch (_) { /* In-memory drafts still work when storage is disabled. */ }
  }
  let pendingLaunch = stored('attention.pending-launch');
  function selectRun(runId) {
    rememberRunView();
    if(selectedRun!==runId)sidebarMessage='';
    dismissRequestAlert();
    if(attemptDagDialog.open)closeAttemptDag();
    if(flowDetailDialog.open)closeFlowDetail();
    if(moreDialog.open)closeMore();
    selectedRun = runId;
    selectedRequest = null;
    const url = new URL(location.href);
    url.searchParams.delete('dev');
    if (runId) url.searchParams.set('run', runId);
    else url.searchParams.delete('run');
    url.hash='';
    history.replaceState(null, '', url);
  }
  function rememberRunView(){
    if(!currentSnapshot)return;
    const input=view.querySelector('#ab-hint-content');
    runViewState.set(currentSnapshot.run.run_id,{request:selectedRequest,hint:input?{key:input.dataset.draftKey,value:input.value,range:[input.selectionStart,input.selectionEnd,input.selectionDirection],focused:document.activeElement===input}:null});
    saveReplayPositions();
    view.querySelectorAll('video[data-history-replay]').forEach(v=>replayPlayback.set(v.dataset.replayKey,{paused:v.paused,rate:v.playbackRate}));
  }
  // Task navigation projection. Keep ledger identities out of visible names.
  const taskTitles = {cube_lift:'Lift the cube',cube_stack:'Stack the cubes',counter_to_sink:'Move to the sink',counter_to_cab:'Move into the cabinet',pick_place_counter_to_sink:'Pick Place: Counter → Sink',pick_place_counter_to_cabinet:'Pick Place: Counter → Cabinet',turn_on_microwave:'Turn on the microwave',open_cabinet:'Open the cabinet'};
  // 11-24 (owner): a task shown as its class name ("StackBowlsCabinet", uppercased to STACKBOWLSCABINET in the header) or its id
  // (stack_bowls_cabinet) reads as words: "Stack bowls cabinet". A name that already has spaces is a chosen display name and is kept.
  function taskWords(value){
    const t=String(value??'').trim();
    const camel=/^[A-Z][A-Za-z0-9]*$/.test(t)&&/[a-z0-9][A-Z]/.test(t), snake=/^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+$/.test(t);
    if(!camel&&!snake)return t;
    const parts=snake?t.split('_'):t.match(/[A-Z]{2,}(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+/g);
    const text=parts.map(w=>/^[A-Z]{2,}$/.test(w)?w:w.toLowerCase()).join(' ');
    return text[0].toUpperCase()+text.slice(1);
  }
  function resolvedTask(item){
    if(!item.task_id || !item.suite || /^(unknown|undefined|null)$/i.test(item.task_id))return null;
    const saved=item.task_name||item.task_display_name;
    if(typeof saved==='string'&&saved.trim()&&!/^unknown\b/i.test(saved))return taskWords(saved);
    const official=launchOptions?.dev_v2?.franka?.tasks?.find(t=>t.id===item.task_id);
    if((item.execution_profile==='franka'||root.dataset.embodiment==='franka')&&official)return taskWords(official.env_name);
    if(Object.hasOwn(taskTitles,item.task_id))return taskTitles[item.task_id];
    // 11-11 (user): Remote lists its tasks only under dev_v2; without it every newer task fell into "Archived · unlinked".
    const profiles=[...(launchOptions?.profiles||[]),...(launchOptions?.dev_loop?.profiles||[]),...(launchOptions?.dev_v2?.profiles||[])];
    return profiles.some(p=>p.suite===item.suite&&(p.task_id||p.task)===item.task_id)?taskWords(item.task_id):null;
  }
  // Operator headline, 01 Task and tab title show the task alone; the launch name suffix stays in the run list (10-30).
  function taskTitle(item){return resolvedTask(item)||(item.task_id?taskName(item.task_id):'Unknown task');}
  function taskDisplayName(item){return `${taskTitle(item)}${item.name_suffix?` -- ${item.name_suffix}`:''}`;}
  function customRunName(item){
    const fallback=item.name_suffix?taskDisplayName(item):'';
    const name=item.display_name?.trim();
    if(!name)return fallback;
    // The previous server generated robot / arm / base / ISO time / ID / digest.
    if(/^.+ · .+ · .+ · \d{4}-\d\d-\d\dT[^ ]+Z · [^ ]+(?: · [a-f0-9]{6})?$/.test(name))return fallback;
    if([taskName(item.task_id),label(item.task_id)].some(t=>name===`${t} · ${item.run_id?.slice(-8)}`))return fallback;
    return name;
  }
  function recordTime(item){
    const value=item.created_at??item.started_at;
    if(value==null)return 'Time not recorded';
    const date=typeof value==='number'?new Date(value*1000):new Date(value);
    return Number.isNaN(date.getTime())?'Time not recorded':date.toLocaleString('en-US',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
  }
  function shortRecordTime(item){
    const value=item.created_at??item.started_at;
    const date=value==null?null:typeof value==='number'?new Date(value*1000):new Date(value);
    if(!date||Number.isNaN(date.getTime()))return 'Time not recorded';
    return `${date.toLocaleDateString('en-US',{month:'short',day:'numeric'})} · ${date.toLocaleTimeString('en-US',{hour:'2-digit',minute:'2-digit',hour12:false})}`;
  }
  function runOwnName(item){
    // Only an explicit rename; the launch name suffix ("line B agent sol") stays off the cards (10-30).
    const name=item.display_name?.trim();
    return name&&customRunName(item)===name?name:'';
  }
  function displayRun(item){return customRunName(item)||`${taskTitle(item)} · ${recordTime(item)}`;}
  // 11-12 (user: the Running now card "keeps jumping"): the run list (agent_resources.used) and the open run's own
  // view (agent.counts) report the versions count at different moments, and the two refreshes overwrote each other,
  // so the card flipped 1/10 -> 2/10 -> 1/10 every few seconds. The count never goes down, so show the highest seen.
  const versionsSeen=new Map();
  function devNavigationRecord(session){
    const cfg=session.locked?.config||{};
    const agent=session.dev_mode==='agent'||!!session.agent;
    const versions=session.versions||[];
    const counts=session.agent?.counts||session.agent_resources?.used;
    return {agent,franka:cfg.embodiment==='franka'||session.execution_profile==='franka',run_id:session.session_id,session_id:session.session_id,suite:cfg.suite,task_id:cfg.task_id,task_name:cfg.task_name,
      dev_sdk_description:cfg.dev_sdk_description||'base stationary',dev_sdk_sha256:cfg.dev_sdk_sha256,
      created_at:session.created_at,seed:cfg.seed,model:session.model||cfg.model||'',name_suffix:session.name_suffix,history_deleted_at:session.history_deleted_at,lobby:session.lobby,robot:{model:cfg.robot,execution_arm:cfg.execution_arm},
      status:devV2State(session.state,session.experiment_state),reason:session.reason,end_summary:devEndSummary(session),development:true,fork:session.fork,lifecycle:session.lifecycle,versions:session.versions||[],jobs:session.jobs||[],
      policy_ids:session.policy_segments?.length?session.policy_segments:session.policy_id?[session.policy_id]:(session.attention_control?.segments||[]).map(s=>s.policy_id),
      attempts_used:agent?(()=>{const value=Number(counts?.formal_versions??versions.length)||0,high=Math.max(value,versionsSeen.get(session.session_id)||0);versionsSeen.set(session.session_id,high);return high;})():session.used?.executions,attempts_limit:agent?(session.agent?.limits?.formal_versions??session.agent_resources?.limits?.formal_versions??session.agent_versions_limit??10):session.budget?.executions,
      first_success:session.first_success||null,best_scene:session.best_scene||null,
      // 11-25 (user): the money score the run list ranks by; 11-29 (owner, paper eq. 1): its parts, J(w) = (C_DE + w·T_adv) / S
      cost:typeof LiteModel!=='undefined'&&LiteModel.runScore?LiteModel.runScore(session):null,
      scenes_v3:versions.some(v=>v.scenes_total===3),
      pending_seed_drawn:!!session.pending_seed_drawn,tiers_unknown:!!session.tiers_unknown,
      agent_solved:agent&&(versions.some(v=>v.scenes_total===3)?!!session.first_success:(versions.some(v=>v.native_success===true)||session.reason==='native_success')),
      // Ran to the boundary with every execution failed: "completed" alone says nothing about the task outcome.
      // 11-20: a run that succeeded (reason native_success, or a recorded first success) is not "all attempts failed" even when the listed jobs say failed.
      all_attempts_failed:session.state==='completed'&&session.reason!=='native_success'&&!session.first_success&&(()=>{const e=(session.jobs||[]).filter(j=>j.kind==='execute');return e.length>0&&e.every(j=>j.receipt?.execution_status==='failed');})()};
  }
  function allNavigationRecords(){
    const nativeIds=new Set(devSessions.map(s=>`run:attention-${s.session_id}`));
    return [...runs.filter(r=>!nativeIds.has(r.run_id)),...devSessions.map(devNavigationRecord)];
  }
  function navigationRecords(){return allNavigationRecords().filter(r=>!r.history_deleted_at||recordIsActive(r));}
  function deletedNavigationRecords(){return allNavigationRecords().filter(r=>r.history_deleted_at&&!recordIsActive(r));}
  function recordIsActive(item){if(item.lobby)return window.Lobby.isActive(item);if(['completed','failed','cancelled','condition_invalid','needs_review','stopped','budget_exhausted','timed_out','not_started'].includes(item.status))return false;if(item.lifecycle)return ['model','advisor','approval','sdk','preparing','robot_wait'].includes(item.lifecycle.phase);return item.development?['ready','running','stopping'].includes(item.status):item.status==='running';}
  // 11-20 (user): the run counts as solved from its first native success on its own scene; the word says how many scenes it reached.
  function solvedWord(item){
    const tierNote=item.pending_seed_drawn?' · drew a pending seed':item.tiers_unknown?' · seed tier unknown':'';
    if(item.scenes_v3&&!item.first_success&&item.best_scene)return `Not solved · best ${item.best_scene.passed_of}/3 scenes`+tierNote;
    if(!item.first_success)return null;
    const b=item.best_scene;
    const label=b&&b.passed_of<b.total?`Solved · best ${b.passed_of}/${b.total} scenes`:'Solved';
    return label+tierNote;
  }
  function recordStatus(item){
    if(item.lobby)return window.Lobby.statusWord(item);
    const first=solvedWord(item);if(first)return first;
    if(item.agent&&!recordIsActive(item))return item.agent_solved?'Solved':'Not solved';
    if(!DEBUG_VIEW&&item.all_attempts_failed)return 'Failed';
    if(!DEBUG_VIEW&&item.development&&/infrastructure|dispatch unknown|outcome_unknown/i.test(String(item.reason||'')))return 'System problem';
    if(item.development&&['condition_invalid','needs_review','cancelled','failed','not_started'].includes(item.status))
      return ({condition_invalid:'Condition invalid',needs_review:'Needs review',cancelled:'Stopped',failed:'Failed',not_started:'Not started'})[item.status];
    if(item.development&&item.lifecycle)return ({prepared:'Prepared / Not started',queued:'Queued / Next round',model:'Model working',advisor:'Waiting for Advisor',approval:'Needs human approval',sdk:'SDK running',robot_wait:'Waiting for the robot',preparing:'Preparing public work',review:'Needs review',terminal:'Ended'})[item.lifecycle.phase] || 'Unconfirmed';
    if(!DEBUG_VIEW&&item.development&&item.status==='running')return 'Running';
    // Same words as the cover's task rail (shell.js outcome): a completed run says whether it solved the task.
    if(!DEBUG_VIEW&&item.development&&item.status==='completed')return ['eval_passed','native_success'].includes(item.reason)?'Solved':'Not solved';
    if(item.development&&item.status==='budget_exhausted'&&item.end_summary)return item.end_summary.short;
    if(item.development)return {ready:'Ready',running:'Developing',stopping:'Stopping',stopped:'Stopped',budget_exhausted:'Budget reached',needs_review:'Needs review',failed:'Failed',paused:'Paused'}[item.status]||label(item.status||'Not recorded');
    return {running:'Running',completed:'Finished',succeeded:'Succeeded',failed:'Failed',cancelled:'Stopped',timed_out:'Timed out'}[item.status]||label(item.status||'Not recorded');
  }
  // Colour of a status word, the same as the cover's task rail (shell.js outcome): ok, bad, run, or '' (amber).
  function outcomeKind(word){return String(word).startsWith('Solved')?'ok':String(word).startsWith('Not solved')||['Failed','System problem','Condition invalid'].includes(word)?'bad':['Running','Waiting'].includes(word)?'run':'';}
  // End task navigation projection.
  function policyTitle(id){return ({shared_help:'You or the agent, anytime',agent_initiated_help:'Agent asks when stuck',demo_first:'Demo first',autonomous:'Zero shot',reactive_help:'Help after every failed submission',trace_aware_hint_only:'Trace aware Hint',full_trace_aware_attention_planner:'Full trace aware planner',retry_k_then_ask:'Help after 2 failed submissions'})[id]||label(id);}
  function devEndSummary(s){
    const reason=String(s.reason||'');
    if(reason==='eval_native_disagreement')return {title:'Ended · Eval passed twice but the task check did not confirm · Review required',short:'Eval disagreed',key:'eval_native_disagreement',review:true,
      explanation:'Eval judged two versions in a row as passed, but the task\'s own completion check did not confirm them. The run stopped so versions are not spent on a misleading verdict.'};
    // Remote time-share: the run stopped itself. Not a person pressing Stop, so it never reads as one.
    if(reason==='no_progress')return {title:'Ended · Stopped automatically · No new practice, submission or help request for 2 hours',short:'No progress for 2 h',key:'no_progress',
      explanation:'This run had no new execution, version or help request for 2 hours of active time (time spent waiting for the robot is not counted), so it stopped itself. Nobody cancelled it.'};
    // 11-25 (owner): a run stuck on rejected requests stops itself; the detail carries the last rejection, already screened.
    const detail=String(s.agent?.stop_detail||s.stop_detail||'');
    if(reason==='repeated_rejection')return {title:'Ended · 提交连续被拒，已停止',short:'提交连续被拒，已停止',key:'repeated_rejection',
      explanation:(detail||'The same rejection came back on 5 requests in a row, so the run stopped itself.')+' Nobody cancelled it.'};
    if(reason==='no_progress_turns')return {title:'Ended · 连续 10 轮没有执行也没有新版本，已停止',short:'连续 10 轮没有执行也没有新版本，已停止',key:'no_progress_turns',
      explanation:(detail||'10 model turns in a row ran no execution and produced no new version, so the run stopped itself.')+' Nobody cancelled it.'};
    // 11-25 (owner): per-run token caps, for every provider (they replace the 5-points-per-10-versions Codex cap).
    // Before the first accepted version the allowance is 100M; after each later version, 50M until the next one.
    if(reason==='tokens_before_first_version')return {title:'Ended · 100M tokens before the first version · 第一个版本前用满 1 亿 tokens，已停止',short:'100M tokens before the first version',key:'tokens_before_first_version',
      explanation:(detail||'This run used 100M tokens without producing its first accepted version, so it stopped itself.')+' Nobody cancelled it.'};
    if(reason==='tokens_without_version')return {title:'Ended · 50M tokens without a new version · 5000 万 tokens 没有新版本，已停止',short:'50M tokens without a new version',key:'tokens_without_version',
      explanation:(detail||'This run used 50M tokens since its last new accepted version, so it stopped itself.')+' Nobody cancelled it.'};
    if(reason==='token_total_cap')return {title:'Ended · 200M tokens used (run limit) · 整个 run 用满 2 亿 tokens，已停止',short:'200M tokens used (run limit)',key:'token_total_cap',
      explanation:(detail||'This run used its 200M-token limit, so it stopped itself.')+' Nobody cancelled it.'};
    if(reason==='dollar_cap'){const cap=/\$[0-9.]+/.exec(String(detail||''))?.[0]||'$35';return {title:`Ended · ${cap} run limit reached · 达到每个 run ${cap} 的费用上限，已停止`,short:`${cap} run limit reached`,key:'dollar_cap',
      explanation:(detail||`This run's Dev agent tokens reached its ${cap} limit at OpenRouter list prices, so it stopped itself.`)+' Nobody cancelled it.'};}
    const approval=/^motion approval (rejected|timed_out|cancelled|invalidated|authorization_exhausted)(; unresolved work retained)?$/.exec(reason);
    if(approval){
      const exhausted=approval[1]==='authorization_exhausted',review=!!approval[2]||s.state==='needs_review';
      const text=({rejected:'declined',timed_out:'timed out',cancelled:'cancelled',invalidated:'invalidated by a version change'})[approval[1]];
      const explanation=({rejected:'the human declined the action permission',timed_out:'the action approval deadline expired',cancelled:'the action approval was cancelled',invalidated:'the action permission no longer matched the current code or configuration',authorization_exhausted:'the original authorization or budget was exhausted'})[approval[1]];
      return {title:(exhausted?'Ended · Action permission closed · Original authorization or budget exhausted · This action was not executed':`Ended · Action approval ${text}`)+(review?' · Review required for unresolved work':''),short:exhausted?'Action permission closed':`Approval ${text}`,key:'action_approval',explanation,review,authorization_exhausted:exhausted};
    }
    const keys=[['model_calls','Model call','Model limit'],['dev_calls','Model call','Model limit'],['executions','Execution','Execution limit'],['tokens','Token','Token limit'],['dev_tokens','Model token','Token limit'],['provider_tokens','Provider token','Token limit'],['sdk_calls','SDK call','SDK limit'],['execution_seconds','Execution time','Time limit']];
    const limited=s.state==='budget_exhausted'||/budget|quota|limit.*(?:reached|exhausted)/i.test(reason);
    if(limited){
      const scopes=[{used:s.used||{},budget:s.budget||{},prefix:''},{used:s.ledger?.goal?.used||{},budget:s.ledger?.goal?.limits||{},prefix:'Experiment '}];
      for(const scope of scopes)for(const [key,name,short] of keys){
        const limit=Number(scope.budget[key]),used=Number(scope.used[key]||0);
        if(limit>0&&used>=limit)return {title:`Ended · ${scope.prefix}${name} limit reached (${used}/${limit})`,short:`${short} reached`,key};
      }
      if(/wall|deadline|time budget/i.test(reason))return {title:'Ended · Session time limit reached',short:'Time limit reached',key:'wall_seconds'};
      return {title:'Ended · Resource budget exhausted',short:'Budget exhausted'};
    }
    if(s.state==='stopped'||s.state==='cancelled')return {title:'Stopped · Session closed',short:'Stopped'};
    if(s.state==='needs_review')return {title:'Review required · Execution outcome is unresolved',short:'Needs review'};
    if(s.state==='failed')return {title:'Ended · Execution or service failure',short:'Failed'};
    return {title:'Ended · Session completed',short:'Finished'};
  }
  function mountPolicyController(){
    if(!policyControllerElement)return;
    if(!currentSnapshot?.run){policyControllerElement.remove();return;}
    if (!DEBUG_VIEW) {
      const host=view.querySelector('[data-policy-host]');
      // Only swap in the fresh selector when something visible changed, so a click is never lost to a background refresh.
      if (!host) policyControllerElement.remove();
      else if (host.firstElementChild === policyControllerElement) { /* already mounted */ }
      else if (host.firstElementChild?.outerHTML === policyControllerElement.outerHTML) policyControllerElement.remove();
      else host.replaceChildren(policyControllerElement);
      return;
    }
    const status=view.querySelector('[data-core-region="status"]');if(!status)return;
    let host=view.querySelector('[data-policy-host]');
    if(!host){host=document.createElement('div');host.dataset.policyHost='';host.className='ab-runtime-policy';status.after(host);}
    if(host.firstElementChild!==policyControllerElement)host.replaceChildren(policyControllerElement);
  }
  function compactHistory(group,rows){
    const expanded=expandedHistory.has(group)||Boolean(sidebarQuery);
    const visible=expanded?rows:rows.filter((r,i)=>i<5||r.run_id===(selectedDev||selectedRun)||recordIsActive(r));
    return visible.map(r=>sidebarRunCard(r,true)).join('')+(rows.length>5?`<button type="button" class="ab-history-more" data-history-more="${esc(group)}" aria-expanded="${expanded}">${expanded?(DEBUG_VIEW?'Show fewer records':'Show fewer runs'):DEBUG_VIEW?`Show ${rows.length-visible.length} more records`:`${rows.length-visible.length} more runs`}</button>`:'');
  }
  function devPolicyDescription(id){
    if(currentSnapshot?.dev_v2)return ({autonomous:'Continue without requesting help.',demo_first:'Watches one human demonstration of this task before starting, then works without help.',reactive_help:'Ask the Advisor after a public execution failure.',retry_k_then_ask:'Ask the Advisor after 2 consecutive public failures.',budget_matched_random_escalation:'Use preregistered random failure slots within the help budget.',trace_aware_hint_only:'Use the public action trace to choose repair hints.',full_trace_aware_attention_planner:'Uses saved notes, requests human approval for motion and prepares public work while waiting.'})[id]||'';
    return ({
    autonomous:'Continue automatically without asking for human guidance.',
    reactive_help:'Ask for your guidance after each failed iteration.',
    trace_aware_hint_only:'Use the action trace to decide when human guidance is needed.',
    retry_k_then_ask:'Ask for your guidance after 2 consecutive failed iterations.'
  })[id]||'';}
  function devPolicyUnavailable(c,s){
    if(c?.binding||!s)return '';
    const ended=!['ready','running','stopping'].includes(s.state);
    return `<div class="ab-dev-policy-unavailable" data-dev-policy-unavailable><strong>${ended?esc(devEndSummary(s).title):'Policy control unavailable for this session'}</strong><p>No Attention policy was recorded for this session. History is read-only.</p></div>`;
  }
  function devPolicySummary(c,s,readOnly,history,pending){
    if(!c?.binding||!s)return '';
    if(currentSnapshot?.dev_v2)return `<div class="ab-dev-policy-live"><span class="ab-context-label">Recorded strategy</span><strong>${esc(policyTitle(c.active_policy))}</strong><p>Advisor help is automatic and uses public execution feedback. Saved notes start empty; this Dev session grants no formal approvals.</p>${currentSnapshot.dev_v2.pending_policy?`<p>Pending: ${esc(policyTitle(currentSnapshot.dev_v2.pending_policy))} · applies before the next model version.</p>`:''}</div>`;
    const attempt=history?currentSnapshot.attempts.find(a=>a.attempt_id===stored(`attention.history:${s.session_id}`)):null;
    const policy=history?attempt?.attention_policy:c.active_policy;
    const waiting=!readOnly&&c.hint?.state==='pending';
    const job=s.jobs.find(j=>j.state==='claimed');
    const status=readOnly?(history?'Viewing a past execution. Return to Current to change the running session policy.':'This session is read-only.'):
      waiting?`Waiting for your reply before v${c.hint.version}.`:
      job?`${job.kind==='execute'?'Executing':'Generating'} v${job.version}. You can select another policy while this step runs.`:
      'The next iteration follows this policy. Human guidance is requested according to its rules.';
    return `<div class="ab-dev-policy-live" data-dev-policy-live data-waiting="${waiting}" role="status"><span class="ab-context-label">${readOnly?'Recorded policy':'Currently in effect'}</span><strong data-dev-effective-policy>${esc(policy?policyTitle(policy):'Not recorded')}</strong><p>${esc(status)}</p>${pending&&!readOnly?'<p data-dev-switch-timing>The current policy stays in effect until the executor confirms the switch. Any in-flight step finishes first.</p>':''}${waiting?'<button type="button" data-dev-open-guidance>Reply to request →</button>':''}</div>`;
  }
  function updateReplayPolicy(snapshot,video){
    updateReplayArms(snapshot,video);
    if(!snapshot?.attention_control||!video)return;
    if (!DEBUG_VIEW && !workspace.querySelector('[data-policy-controller]')) return;
    const id=stored(`attention.history:${snapshot.run.run_id}`),attempt=snapshot.attempts.find(a=>a.attempt_id===id);
    if(!attempt)return;
    if(snapshot.dev_session){
      const active=attempt.attention_policy;
      workspace.querySelectorAll('[data-attention-policy]').forEach(b=>{b.disabled=true;b.dataset.state=b.dataset.attentionPolicy===active?'Active':'Historical';b.setAttribute('aria-pressed',String(b.dataset.attentionPolicy===active));b.querySelector('small').textContent=b.dataset.attentionPolicy===active?'Active at execution':'Historical';});
      return;
    }
    const trace=Object.values(snapshot.traces).find(t=>t.attempt_id===id),timing=trace?.recording?.replay_timing;
    let traceSeconds=video.currentTime;
    if(timing){const n=timing.frame_video_seconds.findLastIndex(t=>t<=video.currentTime);traceSeconds=timing.frame_trace_seconds[Math.max(0,n)];}
    const segments=snapshot.attention_control.segments;
    let active=segments.filter(s=>!s.attempt_id&&s.effective_at<=attempt.started_at).at(-1)?.policy_id||segments[0]?.policy_id;
    for(const s of segments){if(s.attempt_id===id&&s.trace_seconds!=null&&s.trace_seconds<=traceSeconds)active=s.policy_id;}
    workspace.querySelectorAll('[data-attention-policy]').forEach(b=>{b.disabled=true;b.dataset.state=b.dataset.attentionPolicy===active?'Active':'Historical';b.setAttribute('aria-pressed',String(b.dataset.attentionPolicy===active));b.querySelector('small').textContent=b.dataset.attentionPolicy===active?'Active at replay':'Historical';});
    let state=workspace.querySelector('[data-policy-request]');if(!state){state=document.createElement('p');state.dataset.policyRequest='';workspace.querySelector('[data-policy-controller]').append(state);}state.textContent=`Read-only replay · ${policyTitle(active)} at ${replayTime(traceSeconds)}`;
  }
  function policyPath(item){
    const c=item.attention_control|| (item.run_id===currentSnapshot?.run.run_id?currentSnapshot.attention_control:null);
    const segments=c?.segments||[{policy_id:item.initial_policy||item.policy_id||currentSnapshot?.run.policy_id}];
    const path=segments.map(s=>policyTitle(s.policy_id));
    return `<details data-run-path="${esc(item.run_id)}"><summary>${esc(path.length>2?`${path[0]} → ${path.at(-1)} · ${path.length-1} switches`:path.join(' → '))}</summary><ol>${segments.map(s=>`<li>${esc(policyTitle(s.policy_id))}<small>${s.effective_at?esc(dateTime(s.effective_at)):'Start time not recorded'}</small></li>`).join('')}</ol></details>`;
  }
  function sidebarTaskSummary(rows,run){
    const executing=rows.filter(recordIsActive).length;
    const suite=rows.groupTitle?'':({robocasa365:'RoboCasa365',robocasa:'RoboCasa',robosuite:'Robosuite'}[rows[0].suite]||rows[0].suite);
    const demo=window.Lobby.snap?.demo&&(rows.some(r=>r.lobby)),recent=rows.slice(0,10).reverse(),count=`${rows.length} ${DEBUG_VIEW?(rows.length===1?'record':'records'):(rows.length===1?'run':'runs')}`;
    if(!DEBUG_VIEW){
      // Task card header (10-30): title and run count, an outcome bar over all runs, then the suite.
      const tones=[['success','solved'],['failed','failed'],['waiting','need you'],['running','running'],['idle','other']];
      const tally=Object.fromEntries(tones.map(([tone])=>[tone,rows.filter(r=>recordTone(r)===tone).length]));
      const parts=tones.filter(([tone])=>tally[tone]).map(([tone,word])=>`${tally[tone]} ${word}`).join(' · ');
      const bar=tones.filter(([tone])=>tally[tone]).map(([tone])=>`<i class="${tone}" style="width:${(100*tally[tone]/rows.length).toFixed(1)}%"></i>`).join('');
      return `<summary class="ab-task-summary" data-outcome-summary><strong class="ab-task-title" title="${esc(rows.groupTitle||taskTitle(rows[0]))}">${window.Lobby.groupAvatar(rows)}${esc(rows.groupTitle||taskTitle(rows[0]))}</strong><span class="ab-task-count" title="${esc(count)}" aria-label="${esc(count)}">${rows.length}</span><span class="ab-task-chevron" aria-hidden="true">›</span><span class="ab-task-outcome" title="${esc(demo?'Simulated demo runs: no success rate':parts)}">${demo?'':`<span class="ab-outcome-bar">${bar}</span>`}<span class="ab-outcome-text">${demo?`<b>DEMO</b> · ${rows.length} simulated`:`<b>${tally.success}</b> / ${rows.length} solved`}</span></span><span class="ab-task-meta"><span class="ab-task-suite">${esc(suite)}</span>${executing?`<span class="ab-task-executing">${executing} active</span>`:''}</span></summary>`;
    }
    return `<summary class="ab-task-summary"><span class="ab-task-copy"><strong title="${esc(rows.groupTitle||taskTitle(rows[0]))}">${esc(rows.groupTitle||taskTitle(rows[0]))}</strong><span class="ab-task-meta"><span class="ab-task-suite">${esc(suite)}</span>${DEBUG_VIEW?'':`<span class="op-dots" title="Latest ${recent.length} runs, newest on the right">${recent.map(r=>`<i class="op-dot ${recordTone(r)}" title="${esc(recordStatus(r))}"></i>`).join('')}</span>`}${executing?`<span class="ab-task-executing">${executing} active</span>`:''}</span></span><span class="ab-task-count" title="${esc(count)}" aria-label="${esc(count)}">${rows.length}</span><span class="ab-task-chevron" aria-hidden="true">›</span></summary>`;
  }
  // Read-only strategy and attempt badges; formal runs carry no attempt count in /api/runs yet.
  // 11-24 (user): badge names follow the New run slider's plain names.
  function policyShort(id){return ({autonomous:'Zero shot',reactive_help:'Help each fail',trace_aware_hint_only:'Hints',agent_initiated_help:'Agent asks',full_trace_aware_attention_planner:'Planner',retry_k_then_ask:'Help after 2',demo_first:'Demo first',shared_help:'Anytime',budget_matched_random_escalation:'Random'})[id]||policyTitle(id);}
  function sidebarRunBadges(r,extra='',rail=false){
    const ids=(r.development?r.policy_ids||[]:r.attention_control?.segments?.length?r.attention_control.segments.map(s=>s.policy_id):[r.initial_policy]).filter(Boolean).filter((id,i,a)=>id!==a[i-1]);
    const icon=d=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
    const badges=[];let strategy=null,progress=null;
    if(r.fork)badges.push('<span class="ab-run-badge" data-run-badge="continued">Continued</span>');
    if(ids.length){
      const text=ids.length===1?policyShort(ids[0]):ids.length===2?`${policyShort(ids[0],true)} → ${policyShort(ids[1],true)}`:`${policyShort(ids[0],true)} → … → ${policyShort(ids.at(-1),true)}`;
      const full=`Help strategy: ${ids.map(policyTitle).join(' → ')}${ids.length>1?` · ${ids.length-1} switch${ids.length>2?'es':''}`:''}`;
      strategy=`<span class="ab-run-badge" data-run-badge="strategy" data-policy="${esc(ids.at(-1))}" title="${esc(full)}" aria-label="${esc(full)}">${icon('M5 17a2 2 0 1 0 0 .01M19 7a2 2 0 1 0 0-.01M7 17h7a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h7')}${esc(text)}</span>`;
      badges.push(strategy);
    }
    const used=Number(r.attempts_used),limit=Number(r.attempts_limit);
    if(r.attempts_limit!=null&&Number.isFinite(used)&&limit>0){
      const live=recordIsActive(r)&&used<limit,n=live?used+1:used;
      const text=r.agent?`${used}/${limit} versions`:live?`Submission ${n}/${limit}`:`${used}/${limit} submission${limit===1?'':'s'}`;
      const full=r.agent?`${used} of ${limit} formal versions used`:live?`Submission ${n} of ${limit} in progress`:`${used} of ${limit} allowed submissions used`;
      progress={used,limit,full};
      badges.push(`<span class="ab-run-badge" data-run-badge="attempts" data-live="${live}" title="${esc(full)}" aria-label="${esc(full)}">${icon('M20 11A8 8 0 0 0 4.6 8M4 4v4h4M4 13a8 8 0 0 0 15.4 3M20 20v-4h-4')}${esc(text)}</span>`);
    }
    if(rail){
      // Rail cards (task groups, 10-30): version bar + count, the coloured strategy chip, then `extra` (the status).
      const bar=progress?`<span class="ab-run-bar" title="${esc(progress.full)}"><i style="width:${Math.round(100*Math.min(1,progress.used/progress.limit))}%"></i></span><span class="ab-run-rail-text">${progress.used}/${progress.limit}</span>`:'';
      return `<div class="ab-run-rail-meta">${bar}${strategy||''}${r.fork?'<span class="ab-run-badge" data-run-badge="continued">Continued</span>':''}${extra}</div>`;
    }
    return badges.length||extra?`<div class="ab-run-badges">${badges.join('')}${extra}</div>`:'';
  }
  const TASK_CHIP={pick_place_counter_to_sink:'Sink',turn_on_microwave:'Microwave',pick_place_counter_to_cabinet:'Cabinet'};
  const taskChip=r=>TASK_CHIP[r.task_id]||taskTitle(r);
  function flatControlsHtml(records){
    const tasks=new Map();
    for(const r of records){const k=r.task_id||'';if(!tasks.has(k))tasks.set(k,{label:taskChip(r),n:0});tasks.get(k).n++;}
    const chip=(attr,value,name,n,on)=>`<button type="button" class="ab-chip" ${attr}="${esc(value)}" aria-pressed="${on}">${esc(name)}${n==null?'':` <i>${n}</i>`}</button>`;
    const taskRow=[chip('data-sidebar-task','','All',records.length,!sidebarTask),...[...tasks].sort((a,b)=>b[1].n-a[1].n).map(([k,t])=>chip('data-sidebar-task',k,t.label,t.n,sidebarTask===k))].join('');
    const lobby=window.Lobby?.enabled,mine=window.Lobby?.mode==='mine';
    const who=lobby?`<span class="ab-chip-label">Who</span><div class="ab-chips">${chip('data-lb-mode','all','Everyone',null,!mine)}${chip('data-lb-mode','mine','Mine',records.filter(r=>r.lobby?.mine).length,mine)}</div>`:'';
    return `<div class="ab-flat-controls" data-flat-controls><span class="ab-chip-label">Task</span><div class="ab-chips">${taskRow}</div>${who}</div>`;
  }
  // 11-10 (user): the flat list's own card, as in the mockup: white rounded card, name and status on top,
  // "task · seed · time" below, then one progress bar with "used/limit · strategy". Yours is orange, a running one blue.
  function flatCard(r){
    const viewing=r.development?r.session_id===selectedDev:!selectedDev&&r.run_id===selectedRun;
    const target=r.development?`data-dev-session="${esc(r.session_id)}"`:`data-view-run="${esc(r.run_id)}"`;
    const c=r.lobby,active=recordIsActive(r),tone=recordTone(r);
    const name=c?`${c.nickname}${c.mine?' (you)':''}`:customRunName(r)||taskTitle(r);
    const robot=c?.robot?.state==='executing'?'Executing':c?.state==='waiting_human'?(c.mine?'Needs you':'Needs a person'):'Running';
    const status=active?`<span class="ab-fcard-status live">● ${esc(robot)}</span>`:`<span class="ab-fcard-status" data-outcome="${outcomeKind(recordStatus(r))}">${esc(recordStatus(r))}</span>`;
    const when=r.lobby?Lobby.simAgo(relativeTime(r.created_at??r.started_at,shortRecordTime(r))):relativeTime(r.created_at??r.started_at,shortRecordTime(r));
    const sub=[(c||customRunName(r))&&!sidebarTask?taskTitle(r).replace(/^Pick Place:\s*/,''):'',r.seed!=null?`seed ${r.seed}`:'',active?'':when].filter(Boolean).join(' · ');
    const ids=(r.development?r.policy_ids||[]:[r.initial_policy]).filter(Boolean);
    const used=Number(r.attempts_used)||0,limit=Number(r.attempts_limit)||0;
    const bar=limit?`<span class="ab-fcard-bar"><i><b style="width:${Math.round(100*Math.min(1,used/limit))}%"></b></i><span>${used}/${limit}${ids.length?` · ${esc(policyShort(ids.at(-1)))}`:''}</span></span>`:'';
    return `<article class="ab-fcard" data-fcard data-run-entry="${esc(r.run_id)}" data-tone="${tone}" data-mine="${Boolean(c?.mine)}" data-active="${active}" data-viewing="${viewing}"><button type="button" class="ab-fcard-main" ${target} aria-current="${viewing?'page':'false'}" title="${esc(`${displayRun(r)}\nStarted ${dateTime(r.created_at??r.started_at)}`)}"><span class="ab-fcard-top">${c?window.Lobby.avatar(c):''}<b>${esc(name)}</b>${status}</span><span class="ab-fcard-sub" data-run-sub>${esc(sub)}</span>${bar}</button></article>`;
  }
  function flatNavHtml(rows){
    const active=rows.filter(recordIsActive),mine=rows.filter(r=>!recordIsActive(r)&&r.lobby?.mine),rest=rows.filter(r=>!recordIsActive(r)&&!r.lobby?.mine);
    const section=(key,title,list)=>list.length?`<p class="ab-flat-h" data-flat-section="${key}">${esc(title)}</p>${list.map(flatCard).join('')}`:'';
    const sim=window.Lobby?.snap?.robot,simWord=sim?.sim_slots?`${sim.sim_in_use??(sim.executing||[]).length}/${sim.sim_slots} simulators · ${sim.open?.length||0}/${sim.slots||1} runs open`:`One robot · ${sim?.open?.length||0} of ${sim?.slots||1} runs open`;
    const robot=window.Lobby?.enabled&&sim?`<p class="ab-flat-robot" data-flat-robot>${esc(simWord)}</p>`:'';
    const solved=rows.filter(r=>recordTone(r)==='success').length;
    const head=sidebarTask&&rows.length?`<p class="ab-flat-h ab-flat-task" data-flat-section="task"><span>${esc(taskTitle(rows[0]))} · ${rows.length} run${rows.length===1?'':'s'}</span>${solved?`<b>${solved} solved</b>`:''}</p>`:'';
    return robot+head+section('running','Running now',active)+section('mine','My runs',mine)+section('earlier','Earlier · newest first',rest);
  }
  // 11-18 ui改动 (user): the run list is a tree. Task first (with a solved/total line per help policy that
  // filters the task), then on Remote each person, then that person's runs. A run row says only policy, model,
  // time and outcome: seed, robot and attention cost live on the Run page.
  const treeOpen=new Map(Object.entries((()=>{try{return JSON.parse(preference('attention.sidebar-tree')||'{}');}catch(_){return {};}})()));
  const treePolicy=new Map();
  const treeSave=()=>preference('attention.sidebar-tree',JSON.stringify(Object.fromEntries(treeOpen)));
  const POLICY_TONE={autonomous:'auto',demo_first:'demo',reactive_help:'reactive',agent_initiated_help:'self',full_trace_aware_attention_planner:'planner',trace_aware_hint_only:'hints',retry_k_then_ask:'retry',shared_help:'shared'};
  const runPolicy=r=>{const ids=(r.development?r.policy_ids||[]:r.attention_control?.segments?.length?r.attention_control.segments.map(s=>s.policy_id):[r.initial_policy]).filter(Boolean).filter((id,i,a)=>id!==a[i-1]);return ids;};
  const modelShort=m=>{m=String(m||'');if(!m)return '';const t=m.split('/').pop();return /sol$/i.test(t)?'sol':/astra$/i.test(t)?'astra':/^glm/i.test(t)?'GLM':/^qwen/i.test(t)?'Qwen':t.replace(/^gpt-/,'').replace(/-flash$/,'');};
  const recentOf=rows=>Math.max(...rows.map(r=>Number(recordIsActive(r))*1e12+Number(r.created_at||r.started_at||0)));
  // Short end reasons for a run row (the run page's own words are longer: devEndSummary).
  function treeEndWhy(r){
    const reason=String(r.reason||''),cap=/\$[0-9]+(?:\.[0-9]+)?/.exec(String(r.stop_detail||''))?.[0];
    if(reason==='dollar_cap')return `${cap||'$35'} limit`;  // in red = not solved; the hover says the rest
    if(/^tokens?_|token_total_cap/.test(reason))return 'Token limit';
    if(reason==='no_progress'||reason==='no_progress_turns')return 'No progress';
    if(reason==='repeated_rejection')return 'Kept rejected';
    if(/wall|deadline|time budget|timed?_?out/i.test(reason))return 'Out of time';
    if(/formal_versions|version limit|submissions?/i.test(reason))return 'No submissions left';
    if(/infrastructure|dispatch unknown|outcome_unknown/i.test(reason))return 'System problem';
    if(reason==='eval_native_disagreement')return 'Eval disagreed';
    return '';
  }
  function treeOutcome(r){
    const tone=recordTone(r),c=r.lobby;
    if(tone==='waiting'&&recordIsActive(r))return `<span class="ab-tr-out" data-o="wait">${c&&!c.mine?'Needs a person':'Needs you'}</span>`;
    if(recordIsActive(r))return `<span class="ab-tr-out" data-o="live">● Running</span>`;
    if(r.reason==='operator_paused'&&tone!=='success')return `<span class="ab-tr-out" data-o="idle">Paused</span>`;
    if(tone==='success'){const v=(r.versions||[]).findIndex(v=>r.scenes_v3?v.scenes_passed===3:v.native_success===true);return `<span class="ab-tr-out" data-o="ok">Solved${v>=0&&r.attempts_limit?` ${v+1}/${r.attempts_limit}`:''}</span>`;}
    const first=solvedWord(r);if(first)return `<span class="ab-tr-out" data-o="ok">${esc(first.replace(/ · best (\d+\/\d+) scenes/,' · $1 scenes'))}</span>`;
    const word=recordStatus(r);
    // 11-27 (user: "the right of the run should say the fail reason, not just failed"): a run that stopped itself says why.
    const why=treeEndWhy(r);
    if(tone==='failed'&&why)return `<span class="ab-tr-out" data-o="no" title="${esc(devEndSummary({reason:r.reason,state:r.state||r.status,stop_detail:r.stop_detail}).title)}">${esc(why)}</span>`;
    return `<span class="ab-tr-out" data-o="${tone==='failed'?'no':'idle'}">${esc(/^paused/i.test(word)?'Paused':tone==='failed'?'Not solved':tone==='waiting'?'Stopped':/^(planned|not_started|ready)$/i.test(word)?'Not started':word)}</span>`;
  }
  // inBundle (11-25, user): inside a bundle entry every run has the same person, help mode and model, so the row names only
  // its task, when, money and result; no place within the task.
  function treeRow(r,rank=null,inBundle=null){
    const viewing=r.development?r.session_id===selectedDev:!selectedDev&&r.run_id===selectedRun;
    const target=r.development?`data-dev-session="${esc(r.session_id)}"`:`data-view-run="${esc(r.run_id)}"`;
    const ids=runPolicy(r),last=ids.at(-1);
    const tag=last?`<span class="ab-tr-pol" data-pol="${esc(POLICY_TONE[last]||'other')}" title="${esc('Help policy: '+ids.map(policyTitle).join(' → '))}">${esc(ids.length>1?`${policyShort(ids[0],true)} → ${policyShort(last,true)}`:policyShort(last))}</span>`:'';
    // 11-25 (user: "53 min" read like the run's length): the card says when the run started, "53 min ago".
    const when=recordIsActive(r)?'now':relativeTime(r.created_at??r.started_at,shortRecordTime(r)).split(' · ')[0];
    const meta=inBundle?[inBundle.name,when].join(' · '):[String(r.session_id||'').startsWith('sample-')?'SAMPLE':'',runOwnName(r),modelShort(r.model),when].filter(Boolean).join(' · ');
    return `<article class="ab-tr-run" data-run-entry="${esc(r.run_id)}" data-viewing="${viewing}" data-tone="${recordTone(r)}"><button type="button" class="ab-tr-main" ${target} aria-current="${viewing?'page':'false'}" title="${esc(`${displayRun(r)}\nStarted ${dateTime(r.created_at??r.started_at)}${r.seed!=null?` · seed ${r.seed}`:''}`)}">${rank&&!inBundle?treeRank(r,rank):''}${inBundle?'':tag}<span class="ab-tr-meta"${inBundle?.more?` title="${esc(`Best of ${inBundle.more+1} runs of this task with this setup`)}"`:''}>${esc(meta)}</span>${rank?treeScore(rank):''}${treeOutcome(r)}</button></article>`;
  }
  // 11-25 (user): "in each task, it should be ranked by who did the best ... put a user logo on left of every run ... a score
  // (simply money ... lowest get ranked first)". The place, the owner's avatar and the money score (lite_model.js runScore).
  function treeRank(r,rank){
    const c=personOfRun(r);
    return `<span class="ab-tr-rank" title="Place ${rank.place} in this task">${rank.place}</span>${c?window.Lobby.avatar(c,'sm'):''}`;
  }
  // 11-29 (owner, paper eq. 1): the score is the cost per solve J(w) = (C_DE + w·T_adv) / S. A run that solved nothing
  // has no J; it shows its total in grey and is listed after the solved runs.
  function treeScore(rank){
    const L=LiteModel,mins=Math.round(rank.helpSeconds/60);
    const parts=`Dev + Eval tokens ${L.money(rank.tokens)} + your active time ${mins} min (${L.money(rank.help)} at $${L.WAGE}/h) = ${L.money(rank.total)}`;
    const adv=rank.advisorStatus==='ok'||rank.advisorStatus==='none'?` The AI Advisor's tokens (${L.money(rank.advisor)}) are counted apart.`:rank.advisorStatus==='unpriced'?' The AI Advisor\'s model has no list price.':' This run has no separate record of the AI Advisor\'s tokens.';
    const why=!rank.priced?(rank.tokens===0?'This run has not used any tokens yet, so it has no score; it is listed after the scored runs.':'Token use not recorded for this run (or its model has no list price), so it has no score; it is listed after the scored runs.')
      :rank.score==null?`${parts}. Not solved, so there is no cost per solve; listed after the solved runs, by scenes passed, then lower total.${adv}`
      :`Cost per solve: ${parts} ÷ ${rank.solved} solved = ${L.money(rank.score)}. Ranked by cost per solve, lowest first.${adv}`;
    return `<span class="ab-tr-score" data-scored="${rank.score!=null}" title="${esc(why)}">${esc(L.money(rank.score!=null?rank.score:rank.total))}</span>`;
  }
  // 11-25 (user): "a toggle to show just your run and your place for the task". Remembered in this browser.
  let treeMine=(()=>{try{return localStorage.getItem('attention.runs.mine')==='1';}catch(_){return false;}})();
  const treeCanMine=()=>Boolean(window.Lobby?.enabled)&&root.dataset.guest!=='1';
  function treeWhoHtml(){
    if(!treeCanMine())return '';
    return `<div class="ab-tr-who" role="group" aria-label="Whose runs"><button type="button" data-tree-mine="0" aria-pressed="${!treeMine}">All runs</button><button type="button" data-tree-mine="1" aria-pressed="${treeMine}">Mine</button></div>`;
  }
  function treeRuns(key,rows,ranks=null){
    if(ranks){
      const all=expandedHistory.has(key)||Boolean(sidebarQuery),shown=all?rows:rows.slice(0,5);
      return shown.map(r=>treeRow(r,ranks.get(r))).join('')+(rows.length>5&&!sidebarQuery?`<button type="button" class="ab-tr-more" data-history-more="${esc(key)}">${all?'Show fewer':`Show ${rows.length-5} more`}</button>`:'');
    }
    const sorted=[...rows].sort((a,b)=>Number(recordIsActive(b))-Number(recordIsActive(a))||Number(b.created_at||b.started_at||0)-Number(a.created_at||a.started_at||0));
    const all=expandedHistory.has(key)||Boolean(sidebarQuery),shown=all?sorted:sorted.slice(0,5);
    return shown.map(treeRow).join('')+(sorted.length>5&&!sidebarQuery?`<button type="button" class="ab-tr-more" data-history-more="${esc(key)}">${all?'Show fewer':`Show ${sorted.length-5} more`}</button>`:'');
  }
  // Preview only (?demo=people): fake owners on local runs so the Remote person layer can be seen off qifei.
  const DEMO_PEOPLE=new URLSearchParams(location.search).get('demo')==='people';
  const personOfRun=r=>r.lobby||(DEMO_PEOPLE?(()=>{const n=[...String(r.run_id)].reduce((h,ch)=>(h*31+ch.charCodeAt(0))%997,0)%3;return [{mine:true,nickname:'Zhuohan',person:'Zhuohan'},{mine:false,nickname:'yishao',person:'yishao'},{mine:false,nickname:'qifei',person:'qifei'}][n];})():null);
  // 11-25 (user): "the all runs page basically is like a leaderboard, but now potentially 50 of them, too noisy. easy bundle,
  // medium bundle and hard bundle to appear in order and first. then after those are the individual tasks. on those bundles,
  // when you click on a place on the leaderboard it should open another list of the 5 tasks, so a live user can interact
  // with each run." The 15 tasks are the notes' plans/task-bundle-15.md. An entry is one person's setup (person, help mode,
  // model) and counts that setup's best run on each task: most scenes solved first (of 15), then least money.
  // TASK_BUNDLES is with the task picker helpers (New run starts a bundle too).
  function bundleTaskName(id,row){
    if(row)return taskTitle(row);
    const official=launchOptions?.dev_v2?.franka?.tasks?.find(t=>t.id===id);
    return official?taskWords(official.env_name):String(id).replace(/_/g,' ');
  }
  // The person, not the run: a nickname reads "HAIL admin · run 37", one entry is all of HAIL admin's runs with that setup.
  const bundlePerson=c=>String(c.person||String(c.nickname||'').split(' · ')[0]||'').trim();
  function bundleEntries(bundle,rows){
    const byKey=new Map();
    for(const r of rows){
      if(!bundle.tasks.includes(r.task_id))continue;
      const c=personOfRun(r);if(!c)continue;
      const policy=runPolicy(r).at(-1)||'',key=[bundlePerson(c),policy,r.model||''].join('|');
      if(!byKey.has(key))byKey.set(key,{key,person:c,policy,model:r.model||'',all:[],best:new Map()});
      byKey.get(key).all.push(r);
    }
    const entries=[...byKey.values()].map(e=>{
      for(const t of bundle.tasks){const list=e.all.filter(r=>r.task_id===t);if(list.length)e.best.set(t,LiteModel.rankRuns(list)[0]);}
      const best=[...e.best.values()],priced=best.filter(x=>x.priced);
      const money=priced.reduce((a,x)=>a+(x.total||0),0),solved=priced.reduce((a,x)=>a+(x.solved||0),0);
      return Object.assign(e,{scenes:best.reduce((a,x)=>a+(x.scenes||0),0),tasks:best.length,priced:priced.length,unpriced:best.length-priced.length,
        money,solved,j:solved?money/solved:null,mine:e.all.some(r=>window.Lobby?.isMine?.(r)),live:e.all.some(recordIsActive),
        // 11-30 (owner: "不知道哪个在跑"): how many of this group's runs run now / wait in line.
        running:e.all.filter(recordIsActive).length,queued:e.all.filter(r=>r.lobby?.state==='queued').length});
    });
    // 11-29 (owner, paper eq. 1): by J(w) = the entry's total over its solved tasks (the best run of each task), lowest
    // first; entries with no solve after, by more scenes solved, more tasks tried, then less money (no priced run last).
    entries.sort((a,b)=>(a.j==null)-(b.j==null)||(a.j!=null?a.j-b.j:0)||b.scenes-a.scenes||b.tasks-a.tasks||(a.priced?a.money:Infinity)-(b.priced?b.money:Infinity));
    entries.forEach((e,i)=>{e.place=i+1;});
    return entries;
  }
  // 11-25 (user: "top level should just say how many out of 5, fractional for scene"): tasks solved, each scene a third.
  const bundleTasksSolved=scenes=>{const whole=Math.floor(scenes/3),rest=scenes%3;return rest?`${whole||''}${rest===1?'⅓':'⅔'}`:String(whole);};
  function bundleEntryHtml(bundle,e,ranksByTask){
    const key=`bundle:${bundle.id}:${e.key}`,open=treeOpen.has(key)?treeOpen.get(key):false,max=bundle.tasks.length*3;
    const money=e.priced?LiteModel.money(e.j!=null?e.j:e.money)+(e.unpriced?'*':''):'—';
    const who=`${bundlePerson(e.person)}${e.mine?' (you)':''}`;
    const sample=e.all.some(r=>String(r.session_id||'').startsWith('sample-'));
    const label=[sample?'SAMPLE':'',who,e.policy?policyShort(e.policy):'',modelShort(e.model)].filter(Boolean).join(' · ');
    const why=`${bundleTasksSolved(e.scenes)} of ${bundle.tasks.length} tasks solved (${e.scenes} of ${max} scenes; each scene is a third of a task), ${e.tasks} of ${bundle.tasks.length} tasks tried · ${e.j!=null?`${money} per solved task: Dev + Eval tokens + active time at $${LiteModel.WAGE}/h of each task's best run (${LiteModel.money(e.money)}) ÷ ${e.solved} solved`:`${money}: no task solved yet, so this is the total (Dev + Eval tokens + active time) of each task's best run`}${e.unpriced?' (* some runs have no price)':''}`;
    const tasks=bundle.tasks.map(t=>{
      const x=e.best.get(t),name=bundleTaskName(t,x?.row);
      if(!x)return `<div class="ab-tr-btask" data-bundle-task="${esc(t)}"><span>${esc(name)}</span><span class="ab-tr-out" data-o="idle">Not run yet</span></div>`;
      const more=e.all.filter(r=>r.task_id===t).length-1;
      return treeRow(x.row,x,{name,more});
    }).join('');
    return `<details class="ab-tr-entry" data-tree-node="${esc(key)}" data-live="${e.live}" ${open?'open':''}><summary title="${esc(why)}"><span class="ab-tr-rank" title="Place ${e.place} in the ${esc(bundle.name.toLowerCase())}">${e.place}</span>${window.Lobby?.avatar?window.Lobby.avatar(e.person,'sm'):''}<span class="ab-tr-elabel">${esc(label)}</span>${e.running?`<span class="ab-tr-flag" data-o="live" title="${e.running} of this group's runs are running now">${e.running} running</span>`:''}${e.queued?`<span class="ab-tr-flag" data-o="queued" title="${e.queued} of this group's runs wait for a free slot">${e.queued} queued</span>`:''}<span class="ab-tr-escore"><b>${bundleTasksSolved(e.scenes)}/${bundle.tasks.length}</b> ${esc(money)}</span></summary><div class="ab-tr-ebody">${tasks}</div></details>`;
  }
  function bundlesHtml(rows){
    if(!frankaMode)return '';
    const mineOnly=treeMine&&treeCanMine();
    // Places inside each task, so a run in a bundle shows the same place as in its own task's list.
    const ranksByTask=new Map();
    for(const t of TASK_BUNDLES.flatMap(b=>b.tasks)){const list=rows.filter(r=>r.task_id===t);if(list.length)ranksByTask.set(t,new Map(LiteModel.rankRuns(list).map(x=>[x.row,x])));}
    const html=TASK_BUNDLES.map(b=>{
      const entries=bundleEntries(b,rows),key=`bundle:${b.id}`,open=sidebarQuery?true:treeOpen.has(key)?treeOpen.get(key):b.id==='easy';
      const shown=entries.filter(e=>!mineOnly||e.mine),mine=mineOnly?entries.find(e=>e.mine):null;
      // 11-30: count runs, not groups (3 groups could hold 6 running runs).
      const live=entries.reduce((a,e)=>a+e.running,0),queued=entries.reduce((a,e)=>a+e.queued,0);
      const place=mine?`<p class="ab-tr-place" data-tree-place>Your place: <b>#${mine.place}</b> of ${entries.length}</p>`:'';
      const body=shown.length?shown.map(e=>bundleEntryHtml(b,e,ranksByTask)).join(''):`<p class="ab-sidebar-empty">${mineOnly?'You have no runs on these tasks yet.':'No runs on these tasks yet.'}</p>`;
      return `<details class="ab-tr-task ab-tr-bundle" data-tree-node="${esc(key)}" data-bundle="${esc(b.id)}" ${open?'open':''}><summary><span class="ab-tr-chev" aria-hidden="true">›</span><b>${esc(b.name)}</b>${live?`<span class="ab-tr-flag" data-o="live" title="Runs running now in this bundle">${live} running</span>`:''}${queued?`<span class="ab-tr-flag" data-o="queued" title="Runs waiting for a free slot">${queued} queued</span>`:''}<small>${entries.length}</small></summary><div class="ab-tr-body">${place}${body}</div></details>`;
    }).join('');
    return `<p class="ab-tr-section">Bundles · 5 tasks each</p>${html}<p class="ab-tr-section">Single tasks</p>`;
  }
  function treeNavHtml(rows){
    if(!rows.length)return '';
    return (sidebarQuery?'':bundlesHtml(rows))+treeTasksHtml(rows);
  }
  function treeTasksHtml(rows){
    const current=selectedDev||selectedRun,lobby=window.Lobby?.enabled||DEMO_PEOPLE;
    const tasks=new Map();for(const r of rows){const k=r.task_id||taskTitle(r);if(!tasks.has(k))tasks.set(k,[]);tasks.get(k).push(r);}
    return [...tasks].sort((a,b)=>recentOf(b[1])-recentOf(a[1])).map(([task,list])=>{
      const tkey=`task:${task}`,has=list.some(r=>r.run_id===current||r.session_id===current);
      const open=sidebarQuery?true:treeOpen.has(tkey)?treeOpen.get(tkey):has;
      const live=list.filter(recordIsActive).length,wait=list.filter(r=>recordTone(r)==='waiting'&&recordIsActive(r)).length;
      const flag=wait?`<span class="ab-tr-flag" data-o="wait">${wait} need${wait===1?'s':''} help</span>`:live?`<span class="ab-tr-flag" data-o="live">${live} running</span>`:'';
      const byPol=new Map();for(const r of list){const p=runPolicy(r).at(-1)||'';if(!byPol.has(p))byPol.set(p,{n:0,ok:0});const e=byPol.get(p);e.n++;if(recordTone(r)==='success')e.ok++;}
      let pick=treePolicy.get(task)||'';if(pick&&!byPol.has(pick)){pick='';treePolicy.delete(task);}
      const chips=byPol.size>1||pick?`<div class="ab-tr-pols" role="group" aria-label="Filter by help policy"><button type="button" data-tree-policy="" data-tree-task="${esc(task)}" aria-pressed="${!pick}">All</button>${[...byPol].filter(([p])=>p).sort((a,b)=>b[1].n-a[1].n).map(([p,e])=>`<button type="button" data-tree-policy="${esc(p)}" data-tree-task="${esc(task)}" data-pol="${esc(POLICY_TONE[p]||'other')}" aria-pressed="${pick===p}" title="${esc(`${policyTitle(p)}: ${e.ok} solved of ${e.n} runs`)}">${esc(policyShort(p))} <i>${e.ok}/${e.n}</i></button>`).join('')}</div>`:'';
      // 11-25 (user): one list per task, best first by the money score; no grouping by person. Places count every run of the task.
      const ranked=LiteModel.rankRuns(list),ranks=new Map(ranked.map(x=>[x.row,x]));
      const mineOnly=treeMine&&treeCanMine();
      const shown=(pick?list.filter(r=>(runPolicy(r).at(-1)||'')===pick):list).filter(r=>!mineOnly||window.Lobby.isMine(r)).sort((a,b)=>ranks.get(a).place-ranks.get(b).place);
      if(mineOnly&&!shown.length)return '';
      const best=mineOnly?ranked.find(x=>window.Lobby.isMine(x.row)):null;
      const place=best?`<p class="ab-tr-place" data-tree-place>Your place: <b>#${best.place}</b> of ${list.length}${best.score==null?' · your runs have no score yet':''}</p>`:'';
      const body=place+treeRuns(tkey,shown,ranks);
      return `<details class="ab-tr-task" data-tree-node="${esc(tkey)}" data-viewing="${has}" ${open?'open':''}><summary><span class="ab-tr-chev" aria-hidden="true">›</span><b title="${esc(taskTitle(list[0]))}">${esc(taskTitle(list[0]))}</b>${flag}<small>${list.length}</small></summary>${chips}<div class="ab-tr-body">${body||'<p class="ab-sidebar-empty">No runs with this policy.</p>'}</div></details>`;
    }).join('');
  }
  function sidebarRunCard(r,grouped=false){
    const flat=grouped==='flat';
    const viewing=r.development?r.session_id===selectedDev:!selectedDev&&r.run_id===selectedRun;
    const kind=r.development?'dev':'run';
    const target=r.development?`data-dev-session="${esc(r.session_id)}"`:`data-view-run="${esc(r.run_id)}"`;
    const arm={both:'Both arms',left:'Left arm',right:'Right arm',single:'Single arm'}[r.robot?.execution_arm];
    const meta=[r.robot?.model,arm].filter(Boolean).join(' · ')||(DEBUG_VIEW?'Robot details unavailable':'');
    // Inside a task group the group header already names the task. Those cards use the outcome rail (10-30):
    // robot and compact time on top; version bar, strategy and status below; the rail colour is the outcome.
    const lead=flat||grouped&&!DEBUG_VIEW&&Boolean(meta),ownName=lead&&!flat?runOwnName(r):'';
    const lobbyTitle=r.lobby?`${r.lobby.nickname}${r.lobby.mine?' (you)':''}`:'';
    const title=flat?(lobbyTitle||customRunName(r)||taskTitle(r)):lobbyTitle||(lead?meta:customRunName(r)||(DEBUG_VIEW?recordTime(r):relativeTime(r.created_at??r.started_at,recordTime(r))));
    // Flat cards name the task under the person (dropped when a task chip already names it) and the scene seed.
    const flatSub=flat?[(r.lobby||customRunName(r))&&!sidebarTask?taskTitle(r):'',r.seed!=null&&!(r.franka&&Number(r.seed)===0)?`Seed ${r.seed}`:''].filter(Boolean).join(' · '):'';
    const status=`<span class="ab-run-status" data-active="${recordIsActive(r)}" data-outcome="${outcomeKind(recordStatus(r))}" data-status="${esc(r.all_attempts_failed?'failed':r.status||'unknown')}"${r.all_attempts_failed?` title="${esc(`Ran all ${r.attempts_limit??''} submissions; none succeeded`.replace('  ',' '))}"`:''}>${esc(recordStatus(r))}</span>`;
    return `<article data-run-entry="${esc(r.run_id)}" data-viewing="${viewing}" data-development="${Boolean(r.development)}" data-tone="${recordTone(r)}"${lead?' data-card="rail"':''}><div class="ab-sidebar-run-head"><button type="button" ${target} aria-current="${viewing?'page':'false'}" title="${esc(displayRun(r))}"${lead?` aria-label="${esc(`${meta} · ${recordStatus(r)} · ${recordTime(r)}`)}"`:''}><strong data-run-name title="${esc(recordTime(r))}">${r.lobby?window.Lobby.avatar(r.lobby,'sm'):''}${esc(title)}</strong>${lead?`<small class="ab-record-time">${esc(r.lobby?Lobby.simAgo(relativeTime(r.created_at??r.started_at,shortRecordTime(r))):shortRecordTime(r))}</small>`:status}</button>${r.session_id?.startsWith('v2-')?`${DEBUG_VIEW ? '<span title="Immutable experiment evidence">Retained</span>' : ''}`:r.history_deleted_at?`<button type="button" class="ab-record-restore" data-restore-record="${esc(r.run_id)}" data-record-kind="${kind}">Restore</button>`:`<button type="button" class="ab-record-delete" data-delete-record="${esc(r.run_id)}" data-record-kind="${kind}" aria-label="Delete ${esc(displayRun(r))}" title="${recordIsActive(r)?'Stop this record before deleting it':'Delete record · recoverable'}" ${recordIsActive(r)?'disabled':''}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg></button>`}<details class="ab-record-more" data-record-more="${esc(r.run_id)}"><summary aria-label="More options for ${esc(displayRun(r))}">⋯</summary><div class="ab-record-menu">${!r.development?`<div class="ab-run-actions"><button type="button" data-copy-run="${esc(r.run_id)}">Copy configuration</button><button type="button" data-retry-run="${esc(r.run_id)}">Retry run</button></div><details data-run-name-editor="${esc(r.run_id)}"><summary>Edit name</summary><form data-run-rename="${esc(r.run_id)}"><input name="display_name" aria-label="Run display name" value="${esc(customRunName(r)||'')}" placeholder="Give this execution a name" maxlength="160" required><button>Save name</button></form></details>${policyPath(r)}`:`<small>${r.versions.length} policy versions · ${r.jobs.filter(j=>j.kind==='execute').length} executions</small>`}<small>Started ${esc(dateTime(r.created_at??r.started_at))} · Seed ${esc(r.seed??'Not recorded')}</small>${DEBUG_VIEW ? `<code>${esc(r.run_id)}</code><button type="button" data-copy-record-id="${esc(r.run_id)}">Copy full ID</button>` : ''}</div></details></div>${flatSub?`<small class="ab-run-sub" data-run-sub>${esc(flatSub)}</small>`:''}${ownName?`<small class="ab-run-label" title="${esc(ownName)}">${esc(ownName)}</small>`:''}${lead?sidebarRunBadges(r,status,true):sidebarRunBadges(r)}${!lead&&meta?`<small class="ab-run-metadata">${esc(meta)}</small>`:''}${r.development?'<span class="ab-development-tag">Development</span>':''}${!lead&&customRunName(r)?`<small class="ab-record-time">${esc(recordTime(r))}</small>`:''}</article>`;
  }
  function sidebarControlIcon(name){
    const paths={
      controller:'<path d="M4 7h7m4 0h5M4 17h3m4 0h9"/><circle cx="13" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
      autonomous:'<circle cx="12" cy="12" r="9"/><path d="m16 8-2 6-6 2 2-6z"/>',
      reactive_help:'<path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H5l-3 3V11.5A7.5 7.5 0 0 1 9.5 4H16"/><path d="M18 2v6m-3-3h6M7 10h7m-7 4h5"/>',
      trace_aware_hint_only:'<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M8 13h8m-8 4h5"/>',
      full_trace_aware_attention_planner:'<rect x="9" y="2" width="6" height="5" rx="1"/><rect x="2" y="17" width="6" height="5" rx="1"/><rect x="16" y="17" width="6" height="5" rx="1"/><path d="M12 7v5M5 17v-5h14v5"/>',
      retry_k_then_ask:'<path d="M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l3 2"/>',
      lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
      activity:'<path d="M3 12h4l3-8 4 16 3-8h4"/>',
      link:'<path d="m10 14 4-4m-6 6-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 2 1-1a4 4 0 0 1 6 6l-4 4a4 4 0 0 1-6 0"/>',
      idle:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>'
    };
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||paths.controller}</svg>`;
  }
  // Press guard: refresh rebuilds the sidebar every few seconds. A rebuild between pressing and
  // releasing on a card makes the browser drop the click, so a rebuild waits until the press ends.
  function sidebarPressHeld(render){const s=sidebarPressHeld;if(!s.pressed)return false;s.held=render;return true;}
  function bindSidebarPress(area,win,later){
    const s=sidebarPressHeld;
    area.addEventListener('pointerdown',e=>{if(e.button===0)s.pressed=true;},true);
    const release=()=>{if(!s.pressed)return;s.pressed=false;const run=s.held;s.held=null;if(run)later(()=>{if(!s.pressed)run();});};
    for(const type of ['pointerup','pointercancel'])win.addEventListener(type,release,true);
    win.addEventListener('blur',release);
  }
  // End press guard.
  bindSidebarPress(sidebar,window,f=>setTimeout(f,0));
  function renderSidebar(){
    if(sidebarPressHeld(renderSidebar))return;
    const c=currentSnapshot?.attention_control;
    const run=currentSnapshot?.run;
    const history=run&&stored(`attention.history:${run.run_id}`)&&stored(`attention.history:${run.run_id}`)!=='live';
    const readOnly=!c||c.read_only||history;
    const attentionEndpoint=selectedDev?`/api/dev/sessions/${encodeURIComponent(selectedDev)}`:`/api/runs/${encodeURIComponent(run?.run_id||'')}`;
    const searchFocus=document.activeElement?.hasAttribute('data-run-search');
    const searchRange=searchFocus?[document.activeElement.selectionStart,document.activeElement.selectionEnd]:null;
    const navScroll=sidebar.querySelector('nav')?.scrollTop||0;
    const renameDrafts=new Map([...sidebar.querySelectorAll('[data-run-name-editor][open] input')].map(e=>[e.closest('[data-run-rename]').dataset.runRename,{value:e.value,range:[e.selectionStart,e.selectionEnd,e.selectionDirection],focused:document.activeElement===e}]));
    const opened=[...sidebar.querySelectorAll('details[open]')].map(d=>d.dataset.taskGroup||d.dataset.runPath||d.dataset.runNameEditor||d.dataset.recordMore||(d.hasAttribute('data-deleted-history')?'trash':d.classList.contains('ab-record-jump')?'jump':null));
    const records=navigationRecords();
    helpWatch(records);
    // 11-11 (user): no "Archived · unlinked records" fold; a run whose task has no known title stays in the list under its task id.
    const linked=records;
    const deleted=deletedNavigationRecords();
    const candidates=linked.filter(r=>`${displayRun(r)} ${r.suite} ${r.task_id} ${r.model||''} ${runPolicy(r).map(p=>policyShort(p)+' '+policyTitle(p)).join(' ')} ${r.lobby?window.Lobby.personOf(r.lobby):''}`.toLowerCase().includes(sidebarQuery.toLowerCase())).filter(sidebarMatches).filter(r=>runListMode==='flat'&&!DEBUG_VIEW||Lobby.visible(r)).sort((a,b)=>Number(recordIsActive(b))-Number(recordIsActive(a))||Number(b.created_at||b.started_at||0)-Number(a.created_at||a.started_at||0)||a.run_id.localeCompare(b.run_id));
    const flatView=!DEBUG_VIEW&&runListMode==='flat';  // 11-11 (user): the flat list no longer has the status-filter/grouping fold
    const chipRecords=linked.filter(r=>`${displayRun(r)} ${r.suite} ${r.task_id} ${r.seed} ${r.robot?.model||''} ${r.robot?.execution_arm||''} ${r.lobby?.nickname||''}`.toLowerCase().includes(sidebarQuery.toLowerCase())).filter(sidebarMatches);
    if(sidebarTask&&!chipRecords.some(r=>r.task_id===sidebarTask))sidebarTask='';
    const flatRows=candidates.filter(r=>!sidebarTask||r.task_id===sidebarTask);
    const groups=new Map();for(const r of candidates){const custom=Lobby.groupOf(r),k=custom?`lobby:${custom[1]}`:`${r.suite}:${r.task_id}`;if(!groups.has(k))groups.set(k,[]);if(custom)groups.get(k).groupTitle=custom[0];groups.get(k).push(r);}
    const request=c?.request;
    if(request&&['Pending','Active','Cancelled','Rejected'].includes(sidebarMessage))sidebarMessage=request.state;
    if(request&&run&&switchRequests.get(run.run_id)?.request_id===request.request_id)switchRequests.delete(run.run_id);
    const pendingV2=run&&switchRequests.get(run.run_id);
    if(pendingV2?.v2&&(c?.active_policy===pendingV2.policy_id||Date.now()-pendingV2.at>20*60*1000||readOnly))switchRequests.delete(run.run_id);
    const local=run&&switchRequests.get(run.run_id);
    const pending=request?.state==='Pending'||local?.state==='Requested';
    const executing=navigationRecords().filter(r=>recordIsActive(r)&&window.Lobby.isMine(r));
    sidebar.innerHTML=`<div class="ab-sidebar-pin" data-sidebar-pin><header class="ab-sidebar-header"><span class="ab-sidebar-eyebrow">WORKSPACE</span><h2>${flatView?"All runs":"Tasks"}</h2><small>Choose a task to browse its history</small></header><div class="ab-sidebar-controls"><label class="ab-sidebar-search">Search tasks & history<span class="ab-search-field"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg><input data-run-search type="search" value="${esc(sidebarQuery)}" placeholder="Task, policy, model or person"></span></label>
      ${DEBUG_VIEW||flatView?'':`${Lobby.controlsHtml()}${sidebarFilters(linked)}<div class="ab-chips" role="group" aria-label="List layout"><button type="button" class="ab-chip" data-sidebar-layout="flat" aria-pressed="false">Back to one list</button></div>`}</div>${DEBUG_VIEW||flatView?'':Lobby.pinnedHtml()}
      ${historyNotice?`<p class="ab-history-notice" data-history-notice role="status">${esc(historyNotice.message)}${historyNotice.kind?` <button type="button" data-history-undo>Undo</button>`:''}</p>`:''}
      ${DEBUG_VIEW ? `<details class="ab-record-jump"><summary>Jump to a record</summary><label class="live-run-picker">Viewing record<select id="ab-live-run" aria-label="Viewing record">${linked.map(r=>`<option value="${esc(r.run_id)}" ${r.run_id===(selectedDev||selectedRun)?'selected':''}>${esc(displayRun(r))}</option>`).join('')}</select></label></details>` : ''}
      ${DEBUG_VIEW||sidebarQuery?`<div class="ab-task-library-label"><span>Task history</span><span>${sidebarQuery?`${candidates.length} matching records`:'Most recent first'}</span></div>`:''}${DEBUG_VIEW?'':window.Lobby?.simPanelHtml?.()||''}${flatView&&!DEBUG_VIEW?treeWhoHtml():''}</div><nav aria-label="Tasks">${flatView?(treeNavHtml(candidates)||'<p class="ab-sidebar-empty">No matching runs.<small>Pick another task, person or search.</small></p>'):[...groups].sort((a,b)=>Lobby.grouped?String(a[0]).localeCompare(String(b[0])):0).map(([group,rows],i,list)=>`${window.Lobby.groupDivider(group,i,list)}<details data-task-group="${esc(group)}" data-viewing="${rows.some(r=>r.run_id===(selectedDev||selectedRun))}" ${(sidebarQuery||(taskGroupChoices.get(`${selectedDev||selectedRun}:${group}`)??rows.some(r=>r.run_id===(selectedDev||selectedRun))))?'open':''}>${sidebarTaskSummary(rows,run)}<div class="ab-task-runs">${compactHistory(group,rows)}</div></details>`).join('')||'<p class="ab-sidebar-empty">No matching records.<small>Pick another task, name or robot.</small></p>'}</nav>
      ${deleted.length?(flatView?`<details class="ab-deleted-history ab-tr-deleted" data-deleted-history><summary><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg><b>Deleted</b><small>${deleted.length}</small></summary><div class="ab-tr-body">${deleted.map(r=>`<div class="ab-tr-delrow"><span title="${esc(displayRun(r))}"><b>${esc(taskTitle(r))}</b><small>${esc(relativeTime(r.created_at??r.started_at,shortRecordTime(r)))}</small></span><button type="button" class="ab-record-restore" data-restore-record="${esc(r.run_id)}" data-record-kind="${r.development?'dev':'run'}">Restore</button></div>`).join('')}</div></details>`:`<details class="ab-deleted-history" data-deleted-history><summary>Deleted records · ${deleted.length}</summary><small>Restore a record to return it to task history.</small>${deleted.map(r=>sidebarRunCard(r)).join('')}</details>`):''}
      ${DEBUG_VIEW ? `<section class="ab-policy-controller" data-policy-controller aria-label="Policy controller"><header class="ab-control-header"><span class="ab-control-icon">${sidebarControlIcon('controller')}</span><div><h2>Policy controller</h2><h3>Choose how this run requests help</h3></div><span class="ab-control-mode" data-read-only="${Boolean(readOnly)}">${readOnly?sidebarControlIcon('lock'):''}${readOnly?'Read-only':'Live'}</span></header><div class="ab-policy-context" title="${esc(run?displayRun(run):'No run selected')}"><span class="ab-context-label">${selectedDev?(readOnly?'Viewing Dev history':'Controlling Dev session'):'Viewing run'}</span><div><strong>${esc(run?taskDisplayName(run):'No run selected')}</strong>${run?`<span>${esc(recordTime(run))}</span>`:''}</div></div>${DEBUG_VIEW ? `<small class="ab-policy-note">${esc(selectedDev?(c?.binding?c.reason||'':''):readOnly?'Read-only history or frozen binding.':'Changes apply after executor confirmation at a safe action boundary.')}</small>` : ''}
      ${DEBUG_VIEW && selectedDev?devPolicySummary(c,currentSnapshot?.dev_session,readOnly,history,pending)+devPolicyUnavailable(c,currentSnapshot?.dev_session):''}
      <div class="ab-policy-cards">${(c?.binding?.allowed_policies||(selectedDev?[]:['autonomous','reactive_help','trace_aware_hint_only','full_trace_aware_attention_planner','retry_k_then_ask'])).map(id=>`<button type="button" data-attention-policy="${esc(id)}" aria-pressed="${c?.active_policy===id}" data-state="${c?.active_policy===id?'Active':request?.policy_id===id?request.state:local?.policy_id===id?local.state:'Available'}" ${readOnly||pending||c?.active_policy===id?'disabled':''}><span class="ab-policy-icon">${sidebarControlIcon(id)}</span><strong>${esc(policyTitle(id))}${selectedDev?`<span class="ab-policy-description">${esc(devPolicyDescription(id))}</span>`:''}</strong><small class="ab-policy-state">${c?.active_policy===id?'Active':request?.policy_id===id?esc(request.state):local?.policy_id===id?esc(local.state):'Select'}</small></button>`).join('')}</div>
      ${DEBUG_VIEW&&selectedDev&&c?.binding&&!currentSnapshot?.dev_v2?'<p class="minor" data-dev-policy-limit>Full trace-aware planner is unavailable in Dev: Saved notes and approval workflows are not connected.</p>':''}
      ${request?`<p data-policy-request>${esc(request.state)} · ${esc(policyTitle(request.policy_id))}<br>${esc(selectedDev&&request.state==='Pending'?`${policyTitle(c.active_policy)} → ${policyTitle(request.policy_id)} · awaiting executor confirmation`:request.reason||'Awaiting safe boundary')}</p>`:''}${request?.state==='Pending'?'<button type="button" data-cancel-policy>Cancel pending switch</button>':''}
      ${readOnly&&run&&!selectedDev?`<button type="button" class="ab-linked-policy-run" data-linked-policy-run>${sidebarControlIcon('link')}<span>Create associated engineering run</span><span aria-hidden="true">↗</span></button>`:''}<p class="minor ab-policy-footnote">${selectedDev?(c?.binding?'Policy selection controls when this run requests help.':'This historical policy cannot be changed.'):'The model, action policy and DAG keep their own bindings.'}</p><p role="status" data-sidebar-message>${esc(sidebarMessage)}</p></section>` : operatorPolicyPanel({c,run,readOnly,pending,request,local,selectedDev})}
      <section class="ab-executing-runs" aria-label="Executing runs"><header class="ab-control-header"><span class="ab-control-icon">${sidebarControlIcon('activity')}</span><h3>Executing runs</h3><span class="ab-executing-count" data-active="${executing.length>0}">${executing.length}</span></header>${executing.map(r=>`<div class="ab-executing-card"><div class="ab-executing-identity"><span class="ab-executing-dot" aria-hidden="true"></span><strong title="${esc(displayRun(r))}">${esc(displayRun(r))}</strong></div><button type="button" class="danger" ${r.development?'data-stop-dev':'data-stop-executing'}="${esc(r.run_id)}" title="Stop target: ${esc(displayRun(r))} (${esc(r.run_id)})">${r.development?'Stop development':'Emergency stop'}</button></div>`).join('')||`<div class="ab-executing-empty">${sidebarControlIcon('idle')}<div><strong>No active runs</strong><small>No run is executing.</small></div></div>`}</section>`;
    sidebar.querySelectorAll('button').forEach(b=>b.addEventListener('pointerdown',e=>{if(document.activeElement?.id==='ab-hint-content')e.preventDefault();}));
    Lobby.bindSidebar(sidebar,renderSidebar);
    sidebar.querySelectorAll('[data-run-path],[data-run-name-editor],[data-record-more],[data-deleted-history],.ab-record-jump').forEach(d=>{d.open=opened.includes(d.dataset.runPath||d.dataset.runNameEditor||d.dataset.recordMore||(d.hasAttribute('data-deleted-history')?'trash':'jump'));});
    sidebar.querySelector('nav').scrollTop=navScroll;
    for(const [id,draft] of renameDrafts){const input=[...sidebar.querySelectorAll('[data-run-rename]')].find(f=>f.dataset.runRename===id)?.querySelector('input');if(input){input.value=draft.value;input.setSelectionRange(...draft.range);if(draft.focused)input.focus({preventScroll:true});}}
    sidebar.querySelectorAll('[data-task-group]').forEach(d=>d.querySelector(':scope > summary').addEventListener('click',()=>taskGroupChoices.set(`${selectedDev||selectedRun}:${d.dataset.taskGroup}`,!d.open)));
    sidebar.querySelectorAll('[data-history-more]').forEach(b=>b.addEventListener('click',()=>{const key=b.dataset.historyMore;expandedHistory.has(key)?expandedHistory.delete(key):expandedHistory.add(key);renderSidebar();}));
    const search=sidebar.querySelector('[data-run-search]');search.addEventListener('input',()=>{sidebarQuery=search.value;renderSidebar();});
    sidebar.querySelectorAll('details[data-tree-node]').forEach(d=>d.addEventListener('toggle',()=>{if(sidebarQuery)return;treeOpen.set(d.dataset.treeNode,d.open);treeSave();}));
    sidebar.querySelectorAll('[data-tree-mine]').forEach(b=>b.addEventListener('click',()=>{treeMine=b.dataset.treeMine==='1';try{localStorage.setItem('attention.runs.mine',treeMine?'1':'0');}catch(_){}renderSidebar();}));
    sidebar.querySelectorAll('[data-tree-policy]').forEach(b=>b.addEventListener('click',()=>{const t=b.dataset.treeTask;b.dataset.treePolicy?treePolicy.set(t,b.dataset.treePolicy):treePolicy.delete(t);renderSidebar();}));
    sidebar.querySelectorAll('[data-sidebar-task]').forEach(b=>b.addEventListener('click',()=>{sidebarTask=b.dataset.sidebarTask;preference('attention.sidebar-task',sidebarTask);renderSidebar();}));
    sidebar.querySelectorAll('[data-sidebar-layout]').forEach(b=>b.addEventListener('click',()=>{runListMode=b.dataset.sidebarLayout;preference('attention.sidebar-layout',runListMode);renderSidebar();}));
    sidebar.querySelectorAll('[data-op-filter]').forEach(b=>b.addEventListener('click',()=>{sidebarFilter=b.dataset.opFilter;preference('attention.sidebar-filter',sidebarFilter);renderSidebar();}));
    const runningCount=records.filter(recordIsActive).length,badge=sidebarToggle.querySelector('[data-op-count]');
    if(badge){badge.hidden=!runningCount;badge.textContent=String(runningCount);badge.title=`${runningCount} running`;}
    if(searchFocus){search.focus({preventScroll:true});search.setSelectionRange(...searchRange);}
    sidebar.querySelector('#ab-live-run')?.addEventListener('change',e=>navigateRecord(e.target.value));
    sidebar.querySelectorAll('[data-copy-record-id]').forEach(b=>b.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(b.dataset.copyRecordId);sidebarMessage='Full ID copied';}catch(_){sidebarMessage='Copy unavailable; select the full ID in the menu.';}renderSidebar();}));
    sidebar.querySelectorAll('[data-view-run]').forEach(b=>{b.addEventListener('pointerdown',e=>e.preventDefault());b.addEventListener('click',()=>navigateRun(b.dataset.viewRun));});
    sidebar.querySelectorAll('details[data-record-more]').forEach(d=>d.addEventListener('toggle',()=>{if(d.open)sidebar.querySelectorAll('details[data-record-more][open]').forEach(o=>{if(o!==d)o.open=false;});}));
    if(!sidebar.dataset.recordMoreBound){sidebar.dataset.recordMoreBound='1';const closeMenus=t=>sidebar.querySelectorAll('details[data-record-more][open]').forEach(d=>{if(!t||!d.contains(t))d.open=false;});globalThis.document?.addEventListener('pointerdown',e=>closeMenus(e.target),true);globalThis.document?.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenus(null);});}
    sidebar.querySelectorAll('[data-run-rename]').forEach(f=>f.addEventListener('submit',async e=>{e.preventDefault();await sidebarWrite(`/api/runs/${encodeURIComponent(f.dataset.runRename)}/display-name`,{display_name:f.elements.namedItem('display_name').value});}));
    sidebar.querySelectorAll('[data-attention-policy]').forEach(b=>b.addEventListener('click',async()=>{
      if(currentSnapshot?.dev_v2){
        const wanted=b.dataset.attentionPolicy;
        if(!DEBUG_VIEW){switchRequests.set(run.run_id,{policy_id:wanted,state:'Requested',v2:true,at:Date.now()});renderSidebar();mountPolicyController();toast(`Change requested: ${operatorPolicyChoice(wanted)[0]} · applies from the next submission`,'info');}
        await sidebarWrite(`/api/dev-v2/experiments/${currentSnapshot.dev_v2.experiment_id}/switch`,{cell:currentSnapshot.dev_v2.key,policy:wanted});return;}
      const old=switchRequests.get(run.run_id);const requestId=old?.state==='Unconfirmed'&&old.policy_id===b.dataset.attentionPolicy?old.request_id:(globalThis.crypto?.randomUUID?.()||`switch-${Date.now()}-${Math.random().toString(16).slice(2)}`);switchRequests.set(run.run_id,{request_id:requestId,policy_id:b.dataset.attentionPolicy,state:'Requested',expected_generation:old?.state==='Unconfirmed'?old.expected_generation:c.generation});renderSidebar();
      await sidebarWrite(`${attentionEndpoint}/attention-policy`,{request_id:requestId,policy_id:b.dataset.attentionPolicy,expected_generation:switchRequests.get(run.run_id).expected_generation},run.run_id);
    }));
    sidebar.querySelector('[data-dev-open-guidance]')?.addEventListener('click',()=>{
      const input=view.querySelector('[data-dev-guidance] textarea');
      if(!input)return;
      if(matchMedia('(max-width:760px)').matches){sidebarOpen=false;sidebarLayout();}
      input.scrollIntoView({block:'center'});input.focus({preventScroll:true});
    });
    sidebar.querySelector('[data-cancel-policy]')?.addEventListener('click',()=>sidebarWrite(`${attentionEndpoint}/attention-policy/cancel`,{request_id:request.request_id},run.run_id));
    sidebar.querySelector('[data-linked-policy-run]')?.addEventListener('click',()=>{openLinkedRun(run.run_id,'policy_change');});
    sidebar.querySelectorAll('[data-copy-run],[data-retry-run]').forEach(b=>b.addEventListener('click',()=>{openLinkedRun(b.dataset.copyRun||b.dataset.retryRun,b.dataset.copyRun?'copy':'retry');}));
    sidebar.querySelectorAll('[data-stop-dev]').forEach(b=>b.addEventListener('click',()=>{const session=devSessions.find(s=>s.session_id===b.dataset.stopDev);return sidebarWrite(session?.channel==='dev_v2'?`/api/dev-v2/experiments/${session.experiment_id}/cancel`:`/api/dev/sessions/${encodeURIComponent(b.dataset.stopDev)}/stop`,{});}));
    sidebar.querySelectorAll('[data-stop-executing]').forEach(b=>b.addEventListener('click',()=>sidebarWrite(`/api/runs/${encodeURIComponent(b.dataset.stopExecuting)}/interrupt`,{})));
    sidebar.querySelectorAll('[data-delete-record]').forEach(b=>b.addEventListener('click',()=>changeHistory(b.dataset.recordKind,b.dataset.deleteRecord,true)));
    sidebar.querySelectorAll('[data-restore-record]').forEach(b=>b.addEventListener('click',()=>changeHistory(b.dataset.recordKind,b.dataset.restoreRecord,false)));
    sidebar.querySelector('[data-history-undo]')?.addEventListener('click',()=>changeHistory(historyNotice.kind,historyNotice.id,false));
    sidebar.querySelectorAll('[data-dev-session]').forEach(b=>b.addEventListener('click',()=>navigateRecord(b.dataset.devSession)));
    // Keep active execution and its stop control above the scrollable history.
    sidebar.querySelector('nav').before(sidebar.querySelector('.ab-executing-runs'));
    policyControllerElement=sidebar.querySelector('[data-policy-controller]');
    if(!DEBUG_VIEW)mountPolicyController();
    mountPolicyController();
    updateReplayPolicy(currentSnapshot,view.querySelector('video[data-history-replay]'));
  }
  async function openLinkedRun(id,relation){
    try{
      const response=await fetch(`/api/runs/${encodeURIComponent(id)}`,{cache:'no-store'});
      if(!response.ok)throw new Error(`Source run HTTP ${response.status}`);
      linkedConfiguration=await response.json();linkedSource=id;linkedRelation=relation;
      view.querySelector('[data-open-launch]')?.click();
    }catch(e){sidebarMessage=e.message;renderSidebar();}
  }
  // Sample runs for ?demo=ranking: copies of a real run's row with made-up owners, results, tokens and time on the page.
  // They live only in this page (nothing is stored or sent) and open nothing.
  function sampleRankingRuns(list){
    const base=list.find(d=>d.lobby);if(!base)return [];
    const people=['Alice','Bruno','Chen','Dana'],now=Date.now()/1000,out=[];
    const setups=[['Alice','reactive_help'],['Bruno','autonomous'],['Chen','reactive_help'],['Dana','retry_k_then_ask']];
    // per bundle tier, per setup: scenes solved on each of the 5 tasks (-1 = not run), and how heavy the run was
    const plan={easy:[[3,3,3,2,3],[3,3,2,-1,3],[3,1,3,3,0],[2,2,-1,-1,3]],medium:[[3,1,2,0,1],[2,0,1,-1,0],[3,3,0,1,-1],[1,-1,-1,-1,0]],
      hard:[[1,0,3,0,0],[0,0,0,-1,-1],[0,-1,0,0,0],[-1,-1,-1,-1,-1]]};
    TASK_BUNDLES.forEach((bundle,bi)=>plan[bundle.id].forEach((row,si)=>row.forEach((k,ti)=>{
      if(k<0)return;
      const [who,policy]=setups[si],task=bundle.tasks[ti],id=`sample-${bundle.id}-${si}-${ti}`,exp=`devexp-sample-${bi}${si}${ti}`;
      const solved=k===3,running=bundle.id==='hard'&&si===0&&ti===1,ended=!running,heavy=1+((si*7+ti*3+bi)%5);
      const cfg={...(base.locked?.config||{}),task_id:task,task_name:bundleTaskName(task),policy_id:policy};
      out.push({...base,session_id:id,experiment_id:exp,key:id,task_id:task,state:running?'running':solved?'completed':'failed',reason:running?null:solved?'native_success':'budget_exhausted',
        created_at:now-3600*(2+si+ti+bi*5),updated_at:now-600,model:'parcc/GLM',policy_id:policy,policy_ids:[policy],policy_segments:[policy],
        locked:{...(base.locked||{}),config:cfg},versions:[{version:1,scenes_total:3,scenes_passed:Math.max(0,k),native_success:solved}],jobs:[],history_deleted_at:null,
        best_scene:{passed_of:k,total:3,version_id:'v0001'},first_success:solved?{version:1}:null,scenes_v3:true,
        token_usage:{dev:{input:heavy*2.5e6,cached_input:heavy*1.5e6,output:heavy*40e3,unsplit:0},calls:0},owner_active_seconds:heavy*120,
        lobby:{...base.lobby,run_id:exp,experiment_id:exp,nickname:`SAMPLE · ${who}`,person:who,task_key:task,task_title:task,state:ended?'finished':'running',
          result:solved?'solved':ended?'unsolved':null,mine:who===people[2],real:false,manage:false,started_at:now-3600*(2+si+ti+bi*5),ended_at:ended?now-600:null,robot:null}});
    })));
    return out;
  }
  function navigateRecord(id){
    if(String(id).startsWith('sample-')){toast('This is a sample run (?demo=ranking): it has no page.');return;}
    if(!devSessions.some(d=>d.session_id===id)){navigateRun(id);return;}
    if(runSwitch?.id===id&&!runSwitch.hidden&&!runSwitch.failed)return;  // 11-11: a second press on the run that is already opening does nothing
    const switching=id!==selectedDev||!currentSnapshot;
    // 11-24 (owner: clicking into a run from inside the page left its conversation empty and the page unresponsive; a reload of the same URL
    // worked): leaving one run for another reloads the page on the new run's URL, so every piece of per-run state starts exactly as on a fresh load.
    const leavingRun=Boolean(currentSnapshot)&&Boolean(selectedDev)&&id!==selectedDev;
    rememberRunView();selectedDev=id;selectedRequest=null;lastRendered='';
    const url=new URL(location.href);url.searchParams.delete('run');url.searchParams.set('dev',id);
    url.hash=devSessions.find(d=>d.session_id===id)?.experiment_id ? `exp=${devSessions.find(d=>d.session_id===id).experiment_id}` : '';
    history.replaceState(null,'',url);
    if(leavingRun){const rec=devSessions.find(d=>d.session_id===id),r=rec?devNavigationRecord(rec):null;stored('attention.switching',JSON.stringify({id,at:Date.now(),name:r?resolvedTask(r)||r.title||'':''}));location.reload();return;}
    if(matchMedia('(max-width:760px)').matches){sidebarOpen=false;sidebarLayout();}
    if(!switching){refresh();return;}
    renderSidebar();  // the pressed card is highlighted at once, before any data arrives
    openRunFast(id);
  }
  // 11-11 (user): switching runs showed nothing for ~2 s (the whole run list reloaded first, and a press waited
  // behind any refresh already going), so people pressed again. Now the card highlights at once, an "Opening run"
  // layer covers the old run, and only the chosen run's own data loads; the run list refreshes afterwards.
  let runSwitch=null;
  function runSwitchLayer(){return document.querySelector('[data-run-switch]');}
  function showRunSwitch(id){
    const dev=devSessions.find(d=>d.session_id===id),rec=dev?devNavigationRecord(dev):null;
    const name=rec?resolvedTask(rec)||rec.title||'':'';
    clearInterval(runSwitch?.timer);
    runSwitch={id,started:Date.now(),timer:null};
    runSwitchLayer()?.remove();
    const layer=document.createElement('div');layer.className='ab-run-switch';layer.dataset.runSwitch=id;
    layer.setAttribute('role','status');layer.setAttribute('aria-live','polite');
    layer.innerHTML=`<div class="ab-boot-scan" aria-hidden="true"></div><i class="ab-boot-corner tl" aria-hidden="true"></i><i class="ab-boot-corner tr" aria-hidden="true"></i><i class="ab-boot-corner bl" aria-hidden="true"></i><i class="ab-boot-corner br" aria-hidden="true"></i><div class="ab-boot-top"><span class="ab-boot-rec"><i aria-hidden="true"></i><span>OPENING RUN</span></span><span data-run-switch-time>0 s</span></div><div class="ab-boot-mid"><span class="ab-run-switch-who"></span><span class="ab-boot-word ab-run-switch-name"></span><span class="ab-boot-sub ab-run-switch-info">Loading run</span><span class="ab-boot-bar" aria-hidden="true"><i></i></span><div class="ab-run-switch-actions"><button type="button" data-run-switch-retry hidden>Retry</button><button type="button" data-run-switch-cancel>Keep browsing · Esc</button></div></div><div class="ab-boot-foot"><div class="ab-boot-lines"><span data-boot-state="ok"><b>ok</b>run selected</span><span data-boot-state="wait" data-run-switch-line><b>..</b>loading submissions, help and replay</span></div></div>`;
    layer.querySelector('.ab-run-switch-name').textContent=name;
    // 11-11 (user): the same facts as the run's card on the left: who ran it, its status, scene and progress.
    const card=sidebar.querySelector(`[data-dev-session="${CSS.escape(id)}"]`)?.closest('article');
    if(rec){  // same fields as the run card (sidebarFlatCard): who, status, seed, when, versions used/limit, policy
      const c=rec.lobby,active=recordIsActive(rec);
      const who=c?`${c.nickname}${c.mine?' (you)':''}`:customRunName(rec)||'';
      const status=active?(c?.robot?.state==='executing'?'Executing':c?.state==='waiting_human'?(c.mine?'Needs you':'Needs a person'):'Running'):recordStatus(rec);
      layer.querySelector('.ab-run-switch-who').textContent=[who,status].filter(Boolean).join(' · ');
      const ids=(rec.development?rec.policy_ids||[]:[rec.initial_policy]).filter(Boolean);
      const used=Number(rec.attempts_used)||0,limit=Number(rec.attempts_limit)||0;
      const when=relativeTime(rec.created_at??rec.started_at,shortRecordTime(rec));
      layer.querySelector('.ab-run-switch-info').textContent=[rec.seed!=null&&!(rec.franka&&Number(rec.seed)===0)?`Seed ${rec.seed}`:'',active?'':when,limit?`${used}/${limit} versions`:'',ids.length?policyShort(ids.at(-1)):''].filter(Boolean).join(' · ');
    }
    document.body.append(layer);
    layer.querySelector('[data-run-switch-retry]').addEventListener('click',()=>{runSwitch=null;openRunFast(id,true);});
    // The layer covers the screen, so it can always be put away: the run keeps loading and appears when it is ready.
    const putAway=()=>{if(runSwitch?.id===id){clearInterval(runSwitch.timer);runSwitch={...runSwitch,timer:null,hidden:true};}layer.dataset.state='leaving';setTimeout(()=>layer.remove(),300);document.removeEventListener('keydown',onKey);};
    const onKey=event=>{if(event.key==='Escape'&&layer.isConnected)putAway();};
    layer.querySelector('[data-run-switch-cancel]').addEventListener('click',putAway);
    document.addEventListener('keydown',onKey);
    runSwitch.timer=setInterval(()=>{
      const l=runSwitchLayer();if(!l||runSwitch?.id!==id){clearInterval(runSwitch?.timer);return;}
      const sec=Math.round((Date.now()-runSwitch.started)/1000);l.querySelector('[data-run-switch-time]').textContent=`${sec} s`;
      if(sec>=15&&!l.dataset.slow){l.dataset.slow='1';const line=l.querySelector('[data-run-switch-line]');line.lastChild.textContent='still loading after 15 s · the host may be busy';l.querySelector('[data-run-switch-retry]').hidden=false;}
    },1000);
  }
  function endRunSwitch(id,error){
    if(runSwitch?.id!==id)return;
    const layer=runSwitchLayer();
    if(error){
      clearInterval(runSwitch.timer);runSwitch={...runSwitch,timer:null,failed:true};
      if(!layer)return;
      const line=layer.querySelector('[data-run-switch-line]');line.dataset.bootState='error';line.querySelector('b').textContent='!!';
      line.lastChild.textContent=`could not open this run: ${error.message||String(error)}`;
      layer.querySelector('[data-run-switch-retry]').hidden=false;
      return;
    }
    clearInterval(runSwitch.timer);runSwitch=null;if(layer){layer.dataset.state='leaving';setTimeout(()=>layer.remove(),300);}
  }
  async function openRunFast(id,retry=false){
    if(!retry||!runSwitchLayer())showRunSwitch(id);
    else{runSwitch={id,started:Date.now(),timer:null};showRunSwitch(id);}
    const dev=devSessions.find(d=>d.session_id===id&&!d.history_deleted_at);
    try{
      if(!dev)throw new Error('this run is no longer listed');
      await updateDevSnapshot(dev);
      if(selectedDev===id){connectionState(true);endRunSwitch(id);}
    }catch(error){if(selectedDev===id)endRunSwitch(id,error);}
    refresh();  // the run list catches up afterwards
  }
  function navigateRun(id){selectedDev=null;selectRun(id);lastRendered='';if(matchMedia('(max-width:760px)').matches){sidebarOpen=false;sidebarLayout();}refresh();}
  async function changeHistory(kind,id,deleted){
    try{
      const response=await controlFetch(`/api/history/${deleted?'delete':'restore'}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind,record_id:id})});
      const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
      const items=kind==='dev'?devSessions:runs;const record=items.find(r=>(r.session_id||r.run_id)===id);if(record)record.history_deleted_at=result.history_deleted_at;
      historyNotice=deleted?{message:'Record deleted.',kind,id}:{message:'Record restored.'};
      if(deleted&&(selectedDev||selectedRun)===id){rememberRunView();selectedDev=null;selectRun(null);currentSnapshot=null;}
      lastRendered='';renderSidebar();await refresh();
    }catch(error){historyNotice={message:`Could not update history: ${DEBUG_VIEW ? error.message : plainError(error.message)}`};renderSidebar();}
  }
  async function sidebarWrite(url,payload,runId){
    try{const response=await controlFetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);if(runId)switchRequests.set(runId,result);sidebarMessage=result.state||'Saved';}
    catch(e){if(runId&&switchRequests.has(runId))switchRequests.set(runId,{...switchRequests.get(runId),state:'Unconfirmed'});if(switchRequests.get(currentSnapshot?.run?.run_id)?.v2)switchRequests.delete(currentSnapshot.run.run_id);sidebarMessage=`Request outcome unconfirmed: ${DEBUG_VIEW ? e.message : plainError(e.message)}. Refreshing persisted state.`;}
    lastRendered='';renderSidebar();await refresh();
  }
  async function controlFetch(url, options) {
    const send = () => fetch(url, {...options, headers: {...options.headers,
      'X-Attention-Token': root.dataset.controlToken || ''}});
    let response = await send();
    // Only a definite authentication rejection permits retry. Never retry an
    // ambiguous network failure or a business error (which may have committed).
    // Most routes answer {error:'control token required'}; /api/provider/* answers {error:{code:'control_token_required'}}.
    if (response.status !== 403) return response;
    const rejected = (await response.clone().json().catch(() => null))?.error;
    if (rejected !== 'control token required' && rejected?.code !== 'control_token_required') return response;
    const page = await fetch('/ui/', {cache: 'no-store', credentials: 'same-origin'});
    if (!page.ok || new URL(page.url).origin !== location.origin) return response;
    const token = new DOMParser().parseFromString(await page.text(), 'text/html')
      .querySelector('#attentionbench-clear[data-mode="live"]')?.dataset.controlToken;
    if (!token || token.length > 256 || token === root.dataset.controlToken) return response;
    root.dataset.controlToken = token;
    return send();
  }
  function connectionState(connected) {
    if (connected) bootDone();
    const wasDisconnected = root.dataset.connection === 'disconnected';
    root.dataset.connection = connected ? 'connected' : 'disconnected';
    if (!connected) {
      stopGuidancePreview();
      const status = view.querySelector('[data-guidance-preview]');
      if (status) status.textContent = 'Format check unavailable · Disconnected.';
    } else if (wasDisconnected) activeGuidancePreview?.schedule();
    if (connected) syncRequestAlert(currentSnapshot);
    else dismissRequestAlert();
    const badge = root.querySelector('.demo');
    badge.textContent = connected ? '● STORE' : '● STORE DISCONNECTED';
    badge.style.color = connected ? '' : 'var(--red, #c43b32)';
    let banner = root.querySelector('#ab-stale-warning');
    if (!connected && !banner) {
      banner = document.createElement('p'); banner.id = 'ab-stale-warning';
      banner.setAttribute('role', 'alert');
      (view.querySelector('[data-core-region="status"]') || view).prepend(banner);
    }
    if (connected) {
      banner?.remove();
      const message = view.querySelector('#ab-live-message');
      if (message?.dataset.readError) {
        if (message.textContent.startsWith('Could not read AttentionStore: ')) message.textContent = 'Connection restored.';
        delete message.dataset.readError;
      }
    }
    else if (banner) banner.textContent = 'Disconnected: showing an older snapshot. Status and camera frames are stale.';
    const action = view.querySelector('[data-action-needed]');
    if (action) {
      action.dataset.needed = connected ? action.dataset.connectedNeeded : 'unknown';
      action.textContent = connected ? action.dataset.connectedText : '⚠ Disconnected · action required is unknown';
    }
    const picture = view.querySelector('[data-picture-warning]');
    if (picture) {
      picture.hidden = connected;
      picture.textContent = connected ? '' : 'Stale frame · showing an older snapshot';
      if (connected) showPreviewState();
    }
    view.querySelector('[data-task-flow]')?.setAttribute('data-stale', String(!connected));
    for(const dialog of [flowDetailDialog,moreDialog]) {dialog.dataset.stale=String(!connected);const warning=dialog.querySelector('[data-detail-stale-warning]');if(warning)warning.hidden=connected;}
    attemptDagDialog.dataset.stale=String(!connected);
    const dagWarning=attemptDagDialog.querySelector('[data-dag-stale-warning]');
    if(dagWarning)dagWarning.hidden=connected;
    const camera = view.querySelector('.ab-station-camera');
    camera?.setAttribute('data-stale', String(!connected));
    const cameraLabel = camera?.querySelector('span');
    if (cameraLabel) {
      cameraLabel.dataset.liveLabel ||= cameraLabel.textContent;
      cameraLabel.textContent = connected ? cameraLabel.dataset.liveLabel : `Stale frame · ${cameraLabel.dataset.liveLabel}`;
    }
  }
  // Boot screen (11-09, user picked style B): status lines while the first picture loads, then it fades out.
  const bootEl = document.getElementById('ab-boot');
  function bootLine(key, state, text) {
    const line = bootEl?.querySelector(`[data-boot-line="${key}"]`);
    if (!line) return;
    line.dataset.bootState = state;
    line.innerHTML = `<b>${state === 'ok' ? 'ok' : state === 'error' ? '!!' : '..'}</b>${esc(text)}`;
    const done = [...bootEl.querySelectorAll('[data-boot-line]')].filter(n => n.dataset.bootState === 'ok').length;
    const step = bootEl.querySelector('[data-boot-step]');
    if (step) step.textContent = `step ${Math.min(3, done + 1)} of 3`;
  }
  function bootFromLobby() {
    const snap = window.Lobby.snap;
    if (!bootEl || !snap) return;
    bootLine('session', 'ok', snap.me?.nickname ? `session · ${snap.me.nickname}` : 'session · watching as a guest');
    const open = snap.robot?.open?.length || 0, slots = snap.robot?.slots || 1;
    const sims = snap.robot?.sim_slots;
    bootLine('robot', 'ok', sims ? `simulators · ${snap.robot.sim_in_use ?? (snap.robot.executing || []).length} of ${sims} in use · ${open} of ${slots} runs open`
      : `robot · ${snap.robot?.running ? 'busy' : 'free'} · ${open} of ${slots} runs open`);
  }
  let bootStarted = Date.now();
  // Surface a slow start instead of a silent screen.
  setTimeout(() => { if (bootEl?.dataset.state === 'loading' && bootEl.querySelector('[data-boot-line="runs"]')?.dataset.bootState === 'wait') bootLine('runs', 'error', 'still waiting for run data · check your connection'); }, 15000);
  function bootDone() {
    if (!bootEl || bootEl.dataset.state !== 'loading') return;
    if (root.dataset.remote !== '1') { bootLine('session', 'ok', gatewayPage ? 'session · signed in' : 'session · this computer'); bootLine('robot', 'ok', frankaMode?'robot · Franka Panda · Omron base simulator':'robot · OpenArm365 simulator'); }
    else bootFromLobby();
    bootLine('runs', 'ok', 'runs and tasks loaded');
    const head = bootEl.querySelector('[data-boot-headline]');
    if (head) head.textContent = 'READY';
    // Shown at least 0.7 s so it does not flash, then faded out and removed. A run switch (11-25) leaves at once.
    const quick = bootEl.dataset.quick === '1'; stored('attention.switching', null);
    if (!root.classList.contains('c2-left')) restoreRunsScroll();  // the wide layout shows the run list all the time
    setTimeout(() => { bootEl.dataset.state = 'leaving'; setTimeout(() => bootEl.remove(), quick ? 200 : 500); }, quick ? 0 : Math.max(0, 700 - (Date.now() - bootStarted)));
  }
  function bootError(message) {
    if (!bootEl || bootEl.dataset.state !== 'loading') return;
    bootLine('runs', 'error', message);
    const head = bootEl.querySelector('[data-boot-headline]');
    if (head) head.textContent = 'RETRYING';
  }
  function traceTime(event, index) {
    if (event.timestamp_basis === 'epoch') return dateTime(event.timestamp);
    if (event.timestamp_basis === 'relative' && Number.isFinite(event.timestamp)) return `+${event.timestamp} s (relative to execution)`;
    return `Time not recorded · sequence ${event.sequence ?? index}`;
  }
  function replayTime(seconds) {
    return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${(seconds % 60).toFixed(2).padStart(5, '0')}`;
  }
  function replayTarget(event, recording, hasVideo) {
    if (!hasVideo) return {seconds:null, reason:'No replay video for this submission'};
    if (event.timestamp_basis !== 'relative' || !Number.isFinite(event.timestamp) || event.timestamp < 0)
      return {seconds:null, reason:'No relative timestamp available for synchronization'};
    const timing = recording?.replay_timing;
    if (timing == null) return {seconds:event.timestamp, mode:'approximate'};
    const traces = timing.frame_trace_seconds, videos = timing.frame_video_seconds;
    if (timing.basis !== 'relative' || !Array.isArray(traces) || !Array.isArray(videos) ||
        !traces.length || traces.length !== videos.length ||
        traces.some((t, i) => !Number.isFinite(t) || (i && t <= traces[i - 1])) ||
        videos.some((t, i) => !Number.isFinite(t) || t < 0 || (i && t <= videos[i - 1])))
      return {seconds:null, reason:'Recording time mapping unavailable'};
    if (event.timestamp < traces[0] || event.timestamp > traces.at(-1))
      return {seconds:null, reason:'This event is outside the recorded sample range'};
    const index = traces.findLastIndex(t => t <= event.timestamp);
    return {seconds:videos[index], mode:'sample'};
  }
  // Trimmed replay. A verified sidecar (bundle.recording.trim) holds shorter videos with their own frame times;
  // the trace's recording/evidence follow the Trimmed|Original choice, so every seek, marker and policy lookup
  // below keeps using the one replay_timing it is given. The original files are never replaced.
  const trimMode=()=>preference('attention.replay-trim')==='original'?'original':'trimmed';
  const trimView=key=>key==='external'?'overview':key;
  function trimUsable(trim,viewRows) {
    const timing=trim?.replay_timing,traces=timing?.frame_trace_seconds,videos=timing?.frame_video_seconds,origs=timing?.frame_orig_video_seconds;
    return trim?.schema==='attentionbench.replay-trim.v1' && Array.isArray(traces) && traces.length>0 && traces.length===videos?.length
      && traces.length===origs?.length && Array.isArray(trim.breaks) && Number.isFinite(trim.trimmed_duration_seconds)
      && traces.every((t,i)=>Number.isFinite(t) && Number.isFinite(videos[i]) && videos[i]>=0 && (!i || t>traces[i-1] && videos[i]>videos[i-1]))
      && Object.keys(viewRows||{external:1}).every(key=>trim.videos?.[trimView(key)]?.uri);
  }
  // A try's result is public before its trim is built (up to 5 min later), so a replay
  // read without a trim is asked for again until the trim arrives or the build must be over.
  const TRY_TRIM_WAIT_MS=360000,TRY_TRIM_POLL_MS=9000;
  function tryReplayDue(raw,fetched,now) {
    if(!raw)return true;
    if(raw.recording?.trim||!raw.recording?.video_saved)return false;
    return now-fetched.first<TRY_TRIM_WAIT_MS&&now-fetched.last>=TRY_TRIM_POLL_MS;
  }
  function attachTrim(trace,trim,session) {
    const original=trace.recording;
    const timing={basis:'relative',event_clock:'sdk_completion',frame_trace_seconds:trim.replay_timing.frame_trace_seconds,frame_video_seconds:trim.replay_timing.frame_video_seconds};
    const trimmed={...original,replay_timing:timing,duration_seconds:trim.trimmed_duration_seconds};
    let shown=original;
    Object.defineProperty(trace,'recording',{enumerable:true,configurable:true,get:()=>trimMode()==='trimmed'?trimmed:shown,set:value=>{shown=value;}});
    Object.defineProperty(trace,'originalRecording',{enumerable:false,configurable:true,get:()=>shown});  // its frames carry the control steps (3D sync)
    trace.trim=trim;
    for(const media of trace.evidence) {
      const view=media.kind==='advisor_replay'?'overview':media.kind?.startsWith('advisor_replay_')?media.kind.slice('advisor_replay_'.length):null;
      const url=view&&trim.videos[view]?devFile(session,trim.videos[view].uri):null;
      if(!url)continue;
      let source=media.media_url,id=media.evidence_id;
      Object.defineProperties(media,{
        media_url:{enumerable:true,configurable:true,get:()=>trimMode()==='trimmed'?url:source,set:value=>{source=value;}},
        evidence_id:{enumerable:true,configurable:true,get:()=>trimMode()==='trimmed'?`${id}:trim`:id,set:value=>{id=value;}}});
    }
  }
  const skipText=seconds=>seconds<120?`${Math.round(seconds)} s`:`${Math.floor(seconds/60)} min ${String(Math.round(seconds%60)).padStart(2,'0')} s`;
  function operatorSkipRow(b) {
    // 11-18 ui改动 (user): no Show/Hide button. A skipped wait is a gap in the step timeline: a dotted stretch in
    // the icon column and one muted line saying how long was cut; click jumps to that moment.
    return `<div class="op-skip op-skip-gap" role="button" tabindex="0" data-trim-break data-trim-at="${b.trim_at}" title="${esc(`Cut from the video: real time ${operatorTime(b.orig_start)} → ${operatorTime(b.orig_end)}. Click to jump here.`)}"><time></time><i aria-hidden="true"></i><span>${skipText(b.skipped_seconds)} ${b.kind==='still'?'without change':'of waiting'} · cut</span></div>`;
  }
  function operatorTrimBar(trim) {
    const mode=trimMode();
    // 11-20 (user): hovering either side says what it shows, with both lengths.
    const mmss=v=>Number.isFinite(v)?`${Math.floor(v/60)}:${String(Math.floor(v%60)).padStart(2,'0')}`:'';
    const cutLen=mmss(trim?.trimmed_duration_seconds),realLen=mmss(trim?.original_duration_seconds);
    const tips={trimmed:`Trimmed${cutLen?` · ${cutLen}`:''} — waiting is cut out (planning, settling, pauses between steps). Only the robot's motion is left, so it is quicker to watch.`,
      original:`Original${realLen?` · ${realLen}`:''} — the full recording in real time, waiting included. Shows how long the submission really took.`};
    const side=k=>`<button type="button" data-trim-mode="${k}" aria-pressed="${mode===k}" aria-describedby="op-trim-tip-${k}">${k==='trimmed'?'Trimmed':'Original'}<span class="op-trim-tip" id="op-trim-tip-${k}" role="tooltip">${esc(tips[k])}</span></button>`;
    return `<div class="op-trim-bar" data-trim-bar><div class="op-trim-toggle" role="group" aria-label="Replay length">${side('trimmed')}${side('original')}</div></div>`;
  }
  function operatorReplayTarget(events, index, recording, hasVideo) {
    const exact=replayTarget(events[index],recording,hasVideo);
    if(exact.seconds!=null || !hasVideo)return exact;
    const event=events[index];
    // A failed SDK call can finish after the last saved frame. Its clock is real,
    // but it has no exact video position; use the recorded end for that final step.
    const outsideEnd=event.timestamp_basis==='relative' && Number.isFinite(event.timestamp)
      && event.timestamp>recording?.replay_timing?.frame_trace_seconds?.at(-1);
    const finalFailure=(event.status==='failed'||event.status==='blocked')
      && !events.slice(index+1).some(e=>e.status==='failed'||e.status==='blocked');
    if(event.timestamp_basis==='relative' && event.timestamp!=null && !(outsideEnd&&finalFailure))return exact;
    const timing=recording?.replay_timing;
    const lastTrace=timing?.frame_trace_seconds?.at(-1);
    const lastSample=Number.isFinite(lastTrace)?replayTarget({timestamp_basis:'relative',timestamp:lastTrace},recording,true):{seconds:null};
    if(timing && lastSample.seconds==null)return exact;
    if(finalFailure) {
      const duration=recording?.duration_seconds;
      const seconds=lastSample.seconds!=null?lastSample.seconds:Number.isFinite(duration)&&duration>0?Math.max(0,duration-0.1):null;
      if(seconds!=null)return {seconds,mode:'end'};
    }
    const known=events.slice(0,index).map((row,i)=>({index:i,target:replayTarget(row,recording,true)}))
      .filter(row=>row.target.seconds!=null).at(-1);
    if(known)return {seconds:known.target.seconds,mode:'nearest'};
    const firstTrace=timing?.frame_trace_seconds?.[0];
    const first=Number.isFinite(firstTrace)?replayTarget({timestamp_basis:'relative',timestamp:firstTrace},recording,true).seconds:null;
    if(first!=null)return {seconds:first,mode:'nearest'};
    return Number.isFinite(recording?.duration_seconds)&&recording.duration_seconds>0?{seconds:0,mode:'nearest'}:exact;
  }
  function rememberReplay(video) {
    const key=video.dataset.replayKey;
    if(!key||video.dataset.replayRestoring==='true'||video.readyState<1||video.seeking||!Number.isFinite(video.currentTime))return;
    const selected=replaySelections.get(key);
    const selection=selected?.index!=null&&!selected.error&&!selected.pending&&!selected.seeking&&Math.abs(video.currentTime-selected.seconds)<.05
      ? {index:selected.index,seconds:selected.seconds,mode:selected.mode}:null;
    stored(`attention.replay:${key}`,JSON.stringify({seconds:video.currentTime,selection}));
  }
  function saveReplayPositions() {
    view.querySelectorAll('video[data-history-replay]').forEach(rememberReplay);
  }
  // Persist viewing state only. Restoring it never starts playback or a task.
  window.addEventListener('pagehide',saveReplayPositions);
  window.addEventListener('beforeunload',saveReplayPositions);
  function bindReplayTimeline(snapshot) {
    const panel = view.querySelector('[data-execution-viewer]');
    const video = panel?.querySelector('video[data-history-replay]');
    if (!video) return;
    const key = video.dataset.replayKey;
    const status = panel.querySelector('[data-replay-status]');
    const rows = [...panel.querySelectorAll('summary[data-replay-event]')];
    if(video.dataset.replayBound!==key) {
      video.dataset.replayBound=key;
      let saved;
      try {saved=JSON.parse(stored(`attention.replay:${key}`)||'null');} catch (_) {saved=null;}
      if(saved&&Number.isFinite(saved.seconds)&&saved.seconds>=0) {
        const choice=saved.selection;
        const row=choice&&Math.abs(saved.seconds-choice.seconds)<.05?rows.find(r=>r.dataset.replayEvent===choice.index&&r.hasAttribute('data-replay-seconds')&&
          Number(r.dataset.replaySeconds)===choice.seconds&&r.dataset.replayMode===choice.mode):undefined;
        replaySelections.set(key,{index:row?.dataset.replayEvent,seconds:saved.seconds,mode:row?choice.mode:'cursor',pending:true});
        video.dataset.replayRestoring='true';video.preload='auto';
      } else if(saved) stored(`attention.replay:${key}`,null);
    }
    const showSelection = () => {
      updateReplayPolicy(snapshot,video);
      const selected = replaySelections.get(key);
      rows.forEach(row => {
        const active = selected?.index === row.dataset.replayEvent && !selected.error;
        row.closest('[data-history-event]').dataset.selected = String(active);
        const link = row.querySelector('[data-replay-link]');
        if (active) link?.setAttribute('aria-current', 'true');
        else link?.removeAttribute('aria-current');
      });
      if(status)status.textContent=selected?.error||(selected?.pending?'Loading replay…':selected?.seeking?'Seeking to frame…':selected?.mode==='cursor'?`Replay position restored · ${replayTime(selected.seconds)}`:selected?`Located ${replayTime(selected.seconds)} · ${selected.mode==='moment'?'Selected keyframe':selected.mode==='sample'?'Synchronized sample frame':'Approximate position (legacy recording)'}`:'SDK call completion times · authorized trace');
    };
    const seek = () => {
      const selected = replaySelections.get(key);
      if (!selected?.pending || !panel.isConnected || !video.isConnected || video.readyState < 1) return;
      if (!Number.isFinite(video.duration) || selected.seconds > video.duration) {
        selected.pending = false; selected.error = selected.mode==='cursor'?'Saved replay position is outside the recording':'This action is outside the recorded replay';video.dataset.replayRestoring='false';
      } else {
        // Metadata alone may expose a zero-length seekable window. Load data
        // rather than accepting the browser's silent clamp back to frame zero.
        const available = Array.from({length:video.seekable.length}, (_, i) => i)
          .some(i => selected.seconds >= video.seekable.start(i) && selected.seconds <= video.seekable.end(i));
        if (!available) return;
        try {
          video.pause(); selected.seeking = true; video.currentTime = selected.seconds; selected.pending = false;
        } catch (_) { selected.pending = false; video.dataset.replayRestoring='false'; selected.error = 'Could not seek replay. Retry.'; }
      }
      showSelection();
    };
    // Video nodes survive snapshot refresh; replace handlers rather than stacking them.
    video.onloadedmetadata = seek;
    video.onloadeddata = seek;
    video.oncanplay = seek;
    video.onprogress = seek;
    video.onseeked = () => {
      const selected = replaySelections.get(key);
      if (!panel.isConnected || !video.isConnected || video.seeking) return;
      if(selected?.seeking) {
        selected.seeking=false;video.dataset.replayRestoring='false';
        const playback=replayPlayback.get(key);if(playback){video.playbackRate=playback.rate;if(!playback.paused)video.play().catch(()=>{});replayPlayback.delete(key);}
        if(Math.abs(video.currentTime-selected.seconds)>.05)selected.error='Could not reach the target frame. Retry.';
      } else if(selected&&!selected.pending&&Math.abs(video.currentTime-selected.seconds)>.05) {
        replaySelections.delete(key);
      }
      showSelection();rememberReplay(video);
    };
    video.ontimeupdate = () => {
      const selected=replaySelections.get(key);
      if(selected&&!selected.pending&&!selected.seeking&&!selected.error&&Math.abs(video.currentTime-selected.seconds)>.05) {
        replaySelections.delete(key);showSelection();
      }
      updateReplayPolicy(snapshot,video);rememberReplay(video);
    };
    video.onpause = () => rememberReplay(video);
    // 11-18 ui改动 (user): the step list follows playback. The step the video is at is marked, later steps are dimmed,
    // and the list scrolls to keep it in view; scrolling by hand pauses the follow for a few seconds.
    const list=panel.querySelector('.ab-history-events');
    if(video.followSteps){video.removeEventListener('timeupdate',video.followSteps);video.removeEventListener('seeked',video.followSteps);video.removeEventListener('loadeddata',video.followSteps);}
    if(list){
      const timed=rows.filter(r=>r.hasAttribute('data-replay-seconds')).map(r=>({row:r,t:Number(r.dataset.replaySeconds),el:r.closest('[data-history-event]')}));
      const heads=[...list.querySelectorAll('.op-stage-h[data-replay-seconds]')],all=[...list.querySelectorAll('[data-history-event]')];
      let holdUntil=0,lastEl=null;
      // 11-20 (user: "remove the timeline animation"): the list jumps to the current step, no glide.
      const hold=()=>{holdUntil=Date.now()+4000;};
      list.addEventListener('wheel',hold,{passive:true});list.addEventListener('touchmove',hold,{passive:true});list.addEventListener('pointerdown',hold);
      video.followSteps=()=>{
        if(!list.isConnected||!timed.length)return;
        const now=video.currentTime;let cur=null;
        for(const x of timed){if(x.t<=now+0.05)cur=x;else break;}
        list.dataset.follow=(now>0.05||!video.paused)?'on':'off';
        let curHead=null;for(const h of heads){if(Number(h.dataset.replaySeconds)<=now+0.05)curHead=h;}
        heads.forEach(h=>{h.dataset.now=String(h===curHead);});
        // every step row, timed or not, is marked by its place in the list: after the current one = later (dimmed)
        let seen=!cur;
        for(const el of all){const isCur=el===cur?.el;el.dataset.now=String(isCur);el.dataset.later=String(seen);if(isCur)seen=true;}
        if(cur&&cur.el!==lastEl){lastEl=cur.el;
          if(Date.now()>holdUntil&&list.scrollHeight>list.clientHeight){
            const lr=list.getBoundingClientRect(),er=cur.el.getBoundingClientRect(),want=list.scrollTop+(er.top-lr.top)-list.clientHeight*0.35;
            list.scrollTop=Math.max(0,Math.min(want,list.scrollHeight-list.clientHeight));}}
      };
      video.addEventListener('timeupdate',video.followSteps);video.addEventListener('seeked',video.followSteps);video.addEventListener('loadeddata',video.followSteps);
      // the list's saved scroll position is restored after this runs; scroll to the current step once layout has settled
      video.followSteps();setTimeout(()=>{lastEl=null;video.followSteps();},300);
    }
    video.onerror = () => {
      const selected = replaySelections.get(key);
      if (selected?.pending || selected?.seeking) { selected.pending = false; selected.seeking = false; video.dataset.replayRestoring='false'; selected.error = 'Replay failed to load; seeking is unavailable'; showSelection(); }
    };
    video.requestReplaySeek = (seconds, mode, index) => {
      if (!Number.isFinite(seconds) || seconds < 0) return;
      video.dataset.replayRestoring='true';
      replaySelections.set(key, {index, seconds, mode, pending:true});
      video.preload = 'auto';
      video.pause();
      if (video.error) {
        const selected = replaySelections.get(key); selected.pending = false; video.dataset.replayRestoring='false'; selected.error = 'Replay failed to load; seeking is unavailable';
      } else seek();
      showSelection();
    };
    rows.forEach(row => row.addEventListener('click', event => {
      if (event.target.closest('[data-replay-link]')) event.preventDefault();
      if (!row.hasAttribute('data-replay-seconds')) return;
      video.requestReplaySeek(Number(row.dataset.replaySeconds), row.dataset.replayMode, row.dataset.replayEvent);
      row.scrollIntoView({block:'nearest', inline:'nearest'});
    }));
    seek(); showSelection();
  }
  // Presentation-only transport. The same video node and native controls remain
  // available, so recording, synchronization and viewing-state logic stay intact.
  // ---- operator enhancements: tone, title, loading stages, counters, alerts, shortcuts ----
  const animatedRuns=new Set(), lastOperatorState=new Map(), framesSeen=new Set();
  let loadingTicker=null, keysBound=false, audioContext=null;
  // 11-25 (user): play a sound when help is needed: alerts are on unless the person turned them off with the bell.
  const alertsOn=()=>preference('attention.alerts')!=='off';
  function paintAlertsButton(){const on=alertsOn();alertsButton.setAttribute('aria-pressed',String(on));alertsButton.setAttribute('aria-label',on?'Alerts on':'Alerts off');alertsButton.title=(on?'Alerts on':'Alerts off')+': play a sound and show a notification when the robot needs your help';alertsButton.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>'+(on?'':'<path d="M3 3l18 18"/>')+'</svg>'+(alertsButton.classList.contains('op-sound-toggle')?`<span>${on?'Sound on':'Sound off'}</span>`:'');}
  alertsButton.addEventListener('click',async()=>{
    if(alertsOn()){preference('attention.alerts','off');paintAlertsButton();toast('Alerts turned off');return;}
    try{if('Notification' in window&&Notification.permission==='default')await Notification.requestPermission();}catch(_){}
    preference('attention.alerts','on');paintAlertsButton();beep();toast('Alerts on · you will hear a sound when the robot needs help');
  });
  paintAlertsButton();
  // Browsers start sound only after the person has touched the page; the first click or key readies it for later chimes.
  const readyAudio=()=>{try{audioContext=audioContext||new (window.AudioContext||window.webkitAudioContext)();if(audioContext.state==='suspended')audioContext.resume();}catch(_){}};
  for(const kind of ['pointerdown','keydown'])document.addEventListener(kind,readyAudio,{once:true,capture:true});
  function beep(){
    try{readyAudio();const t=audioContext.currentTime;
      [[660,0],[880,.18]].forEach(([hz,at])=>{const o=audioContext.createOscillator(),g=audioContext.createGain();
        o.type='sine';o.frequency.value=hz;g.gain.setValueAtTime(.0001,t+at);g.gain.exponentialRampToValueAtTime(.2,t+at+.02);g.gain.exponentialRampToValueAtTime(.0001,t+at+.4);
        o.connect(g);g.connect(audioContext.destination);o.start(t+at);o.stop(t+at+.45);});}catch(_){}
  }
  // One alert per help request: a sound, a toast, and a system notification while the tab is hidden. Both the open run
  // page and the run list (every run of yours) call it; a second call within 5 s (the same request seen twice) is quiet.
  let lastHelpChime=0;
  function helpChime(run,name){
    if(!alertsOn()||Date.now()-lastHelpChime<5000)return;
    lastHelpChime=Date.now();beep();toast(name?`${name} needs your help`:'The robot needs your help','warn');
    // 11-23: attention_log.js records each alert and a click on the system notification (raw human-attention data).
    const mark=(kind,system)=>{try{document.dispatchEvent(new CustomEvent('hail:attention',{detail:{kind,run,sound:true,system}}));}catch(_){}};
    let shown=false;
    try{if('Notification' in window&&Notification.permission==='granted'&&document.hidden){const n=new Notification('Robot needs your help',{body:name||''});shown=true;n.onclick=()=>{mark('notification_click',true);try{window.focus();}catch(_){}n.close();};}}catch(_){}
    mark('help',shown);
  }
  // 11-25 (user): any of your runs that starts needing help chimes, not only the open one. Runs already waiting when the
  // page loads do not (the list shows them).
  let helpWaiting=null;
  function helpWatch(records){
    const now=new Set(records.filter(r=>recordIsActive(r)&&recordTone(r)==='waiting'&&window.Lobby.isMine(r)).map(r=>r.run_id||r.session_id));
    const fresh=helpWaiting?[...now].filter(id=>!helpWaiting.has(id)):[];
    helpWaiting=now;
    if(fresh.length){const r=records.find(x=>(x.run_id||x.session_id)===fresh[0]);helpChime(fresh[0],r?displayRun(r):'');}
  }
  // A newly drawn replay <video> (another try or attempt) takes the place of a replay <video> already on screen: the old
  // element is kept, given the new element's attributes and source, and shows its last frame as the poster meanwhile.
  function swapReplayVideo(fresh,slots){
    const old=slots.find(v=>!v.isConnected);
    if(!old)return null;
    let still='';
    try{if(old.readyState>=2&&old.videoWidth){const c=document.createElement('canvas');c.width=old.videoWidth;c.height=old.videoHeight;c.getContext('2d').drawImage(old,0,0);still=c.toDataURL('image/jpeg',0.85);}}catch(_){still='';}
    old.pause();
    if(old.followSteps){old.removeEventListener('timeupdate',old.followSteps);old.removeEventListener('seeked',old.followSteps);old.removeEventListener('loadeddata',old.followSteps);old.followSteps=null;}
    for(const name of [...old.getAttributeNames()])if(name!=='src'&&name!=='poster')old.removeAttribute(name);
    for(const name of fresh.getAttributeNames())if(name!=='src')old.setAttribute(name,fresh.getAttribute(name));
    if(still)old.setAttribute('poster',still);else if(!fresh.hasAttribute('poster'))old.removeAttribute('poster');
    old.dataset.replaySwapping='1';
    const src=fresh.getAttribute('src');
    old.addEventListener('loadeddata',()=>{if(old.getAttribute('src')===src){delete old.dataset.replaySwapping;if(!fresh.hasAttribute('poster'))old.removeAttribute('poster');}},{once:true});
    old.setAttribute('src',src);old.load?.();
    fresh.replaceWith(old);
    return old;
  }
  function stageReady(stage) {
    const media=stage.querySelector('video,img#ab-camera-frame');
    if(!media)return false;
    if(media.tagName==='VIDEO')return media.readyState>=2||media.error!=null;
    return !media.hidden&&media.complete&&media.naturalWidth>0;
  }
  function stageStatus(stage,age) {
    const text=stage.querySelector('[data-op-loading-text]');if(!text)return;
    // 11-11 (user): one short status line; the longer explanation sits under the bar as a quiet second line.
    const hint=stage.querySelector('[data-op-loading-hint]');
    const note=value=>{if(hint){hint.textContent=value;hint.hidden=!value;}};
    note('');
    if(stage.dataset.opStage==='replay'){text.textContent=age>20?'Still loading the replay…':'Loading replay…';return;}
    const fresh=view.querySelector('[data-preview-freshness]')?.textContent||'';
    const launching=stage.dataset.opStage==='launch';
    const phase=stage.dataset.opPhase;
    if(phase==='model'||phase==='advisor'){text.textContent=phase==='model'?"The AI is writing the robot's plan…":'The advisor is preparing guidance…';stage.dataset.slow='false';return;}
    // 11-25 (user): an Agent run says what is happening (waiting for a simulator, a practice run starting) instead of a guess.
    if(stage.dataset.opNow&&age<=300){text.textContent=stage.dataset.opNow;note(age>15?'The first picture appears once the simulator has started.':'');stage.dataset.slow='false';return;}
    // Environment and planner start-up can take a few minutes the first time; only warn after that.
    const waiting=age>15||/Receiving|Waiting/i.test(fresh);
    note(age>300?'You can keep waiting or stop the run.':waiting?'The simulator can take a few minutes to start.':'');
    text.textContent=age>300?'Still starting — this is taking longer than usual':waiting?'Waiting for the first picture':age>5?'Connecting to camera…':age>2||!launching?'Starting simulator…':'Preparing your run…';
    stage.dataset.slow=String(age>300);
  }
  function initStages() {
    view.querySelectorAll('[data-op-stage]').forEach(stage=>{
      stage.dataset.since=String(Date.now());
      if(stage.querySelector('video')?.error){stage.dataset.state='loading';}
      else if(stage.querySelector('video[data-replay-swapping]'))stage.dataset.state='ready';  // the last frame stays up, no LOADING cover
      else if(stage.dataset.opKey && framesSeen.has(stage.dataset.opKey))stage.dataset.state='ready';
      else if(stageReady(stage)){if(stage.dataset.opKey)framesSeen.add(stage.dataset.opKey);stage.dataset.state='ready';}
      else{stage.dataset.state='loading';stageStatus(stage,0);}
    });
    runLoadingTicker();
  }
  function runLoadingTicker() {
    if(loadingTicker)return;
    loadingTicker=setInterval(()=>{
      const stages=[...view.querySelectorAll('[data-op-stage][data-state="loading"]')];
      view.querySelectorAll('[data-op-stage]').forEach(stage=>{
        const media=stage.querySelector('video');
        if(media){const o=stage.querySelector('[data-op-loading]');if(o&&media.offsetHeight)o.style.height=`${media.offsetHeight}px`;}
      });
      for(const stage of stages){
        const age=(Date.now()-Number(stage.dataset.since||Date.now()))/1000;
        if(stage.dataset.opEnded==='true'){
          const img=stage.querySelector('img#ab-camera-frame');
          if(!stageReady(stage)&&(age>4||(img&&img.complete&&img.naturalWidth===0&&!img.hidden&&img.getAttribute('src')))){
            stage.dataset.state='error';const w=stage.querySelector('.op-loading-word'),t=stage.querySelector('[data-op-loading-text]');
            if(w)w.textContent='NO PICTURE';if(t)t.textContent='No picture was saved for this run. Pick a submission above to see what the robot did.';continue;
          }
        }
        const vid=stage.querySelector('video');
        if(vid?.error){stage.dataset.state='error';const w=stage.querySelector('.op-loading-word'),t=stage.querySelector('[data-op-loading-text]');if(w)w.textContent='NO VIDEO';if(t)t.textContent='This recording is not available. The steps on the right still show what happened.';continue;}
        if(stageReady(stage)){if(stage.dataset.opKey)framesSeen.add(stage.dataset.opKey);stage.dataset.state='leaving';setTimeout(()=>{if(stage.dataset.state==='leaving')stage.dataset.state='ready';},520);}
        else stageStatus(stage,age);
      }
      // Actions are published when an attempt ends; until then the live preview's phase says what the robot is doing.
      view.querySelectorAll('[data-op-now][data-events="0"]').forEach(el=>{const m=/phase:\s*([^;·]+)/i.exec(view.querySelector('[data-preview-freshness]')?.textContent||'');if(m)el.textContent=m[1].trim();});
      view.querySelectorAll('[data-op-since]').forEach(el=>{el.textContent=`running for ${operatorTime(Date.now()/1000-Number(el.dataset.opSince))}`;});
      if(!stages.length&&!view.querySelector('[data-op-since]')){clearInterval(loadingTicker);loadingTicker=null;}
    },250);
  }
  function bindOperatorEnhancements(snapshot,runChanged) {
    if(DEBUG_VIEW)return;
    const state=operatorState(snapshot),name=taskTitle(snapshot.run);
    view.dataset.tone=state;
    document.title=operatorPageTitle(snapshot,name);
    const before=lastOperatorState.get(snapshot.run.run_id);lastOperatorState.set(snapshot.run.run_id,state);
    if(state==="waiting"&&before&&before!=="waiting")helpChime(snapshot.run.run_id,name);
    initStages();
    if(typeof codeFill==='function')view.querySelectorAll('.op-code[data-code-src]').forEach(box=>codeFill(box,snapshot));
    view.querySelectorAll('[data-op-follow]').forEach(list=>{list.scrollTop=list.scrollHeight;});
    view.querySelectorAll('.ab-history-events:not([data-op-follow])').forEach(list=>{const bad=list.querySelector('.op-step.failed');if(bad)list.scrollTop=Math.max(0,bad.offsetTop-list.offsetTop-90);});
    if(!animatedRuns.has(snapshot.run.run_id)){
      animatedRuns.add(snapshot.run.run_id);
      if(!matchMedia('(prefers-reduced-motion: reduce)').matches)view.querySelectorAll('.op-meter').forEach((meter,index)=>{
        meter.style.setProperty('--fill',`${meter.dataset.fill||0}%`);meter.classList.add('op-animate');meter.style.animationDelay=`${index*70}ms`;
        const el=meter.querySelector('[data-count-to]'),to=Number(el?.dataset.countTo);
        if(el&&el.dataset.countTo!==''&&Number.isFinite(to)&&to>0){
          const seconds=el.dataset.countSeconds==='1',start=performance.now(),duration=700,final=el.textContent;
          const tick=now=>{const k=Math.min(1,(now-start)/duration),v=to*(1-Math.pow(1-k,3));el.textContent=k>=1?final:seconds?operatorTime(v):number(Math.round(v));if(k<1&&el.isConnected)requestAnimationFrame(tick);};
          requestAnimationFrame(tick);
        }
      });
    } else view.querySelectorAll('.op-meter').forEach(meter=>meter.style.setProperty('--fill',`${meter.dataset.fill||0}%`));
    runLoadingTicker();
    if(!keysBound){
      keysBound=true;
      document.addEventListener('click',event=>{if(!matchMedia('(max-width:900px)').matches||!sidebarOpen)return;if(sidebar.contains(event.target)||sidebarToggle.contains(event.target))return;sidebarOpen=false;preference('attention.sidebar-open','false');sidebarLayout();});
      document.addEventListener('keydown',event=>{
        if(event.ctrlKey||event.metaKey||event.altKey)return;
        const t=event.target;if(t&&(/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)||t.isContentEditable))return;
        if(event.key==='t'||event.key==='T'){sidebarOpen=!sidebarOpen;preference('attention.sidebar-open',String(sidebarOpen));sidebarLayout();return;}
        const tabs=[...view.querySelectorAll('.op-tabs [data-history-select]:not([role=option]):not(.op-link)')];
        if((event.key==='ArrowLeft'||event.key==='ArrowRight')&&tabs.length){
          const at=Math.max(0,tabs.findIndex(b=>b.getAttribute('aria-pressed')==='true')),next=tabs[Math.min(tabs.length-1,Math.max(0,at+(event.key==='ArrowRight'?1:-1)))];
          if(next&&next!==tabs[at]){event.preventDefault();next.click();}
        }else if(event.key===' '){
          const video=view.querySelector('video[data-history-replay]');if(video&&t===document.body){event.preventDefault();video.paused?video.play():video.pause();}
        }
      });
    }
  }
  function bindOperatorPresentation() {
    view.querySelectorAll('[data-operator-expand]').forEach(button=>button.addEventListener('click',()=>{
      const copy=button.parentElement.querySelector('[data-operator-copy]');
      const expanded=copy.classList.toggle('expanded');button.setAttribute('aria-expanded',String(expanded));button.textContent=expanded?'Show less':button.dataset.operatorExpand || 'Show more';
    }));
    view.querySelectorAll('video[data-operator-failure-seconds],video[data-operator-failure-end]').forEach(video=>{
      const update=()=>{
        const scrubber=video.nextElementSibling?.querySelector('.ab-replay-scrubber');
        if (!scrubber || !(video.duration>0)) return;
        let marker=scrubber.querySelector('[data-operator-failure-marker]');
        if (!marker) {marker=document.createElement('span');marker.dataset.operatorFailureMarker='';marker.className='op-failure-marker';marker.textContent='failed';scrubber.append(marker);}
        marker.style.left=video.dataset.operatorFailureSeconds==null?'calc(100% - 4px)':`${pct(Number(video.dataset.operatorFailureSeconds),video.duration)}%`;
      };
      video.addEventListener('loadedmetadata',update,{once:true});update();
    });
  }

  // Trimmed replay: scrubber ticks for skipped spans, a brief flash when playback crosses one, real time in the bubble.
  function bindTrim(snapshot) {
    view.querySelectorAll('[data-trim-mode]').forEach(button=>button.addEventListener('click',()=>{
      if(trimMode()===button.dataset.trimMode)return;
      preference('attention.replay-trim',button.dataset.trimMode);render(snapshot);
    }));
    const panel=view.querySelector('[data-execution-viewer]');
    const video=panel?.querySelector('video[data-history-replay]');
    if(!video)return;
    const trim=Object.values(snapshot.traces).find(t=>t.attempt_id===panel.dataset.replayAttempt)?.trim;
    const active=Boolean(trim&&video.hasAttribute('data-trim-active'));
    video.trimInfo=active?trim:null;
    panel.querySelectorAll('.op-stage-h[data-replay-seconds]').forEach(row=>{
      const go=()=>video.requestReplaySeek?.(Number(row.dataset.replaySeconds),'moment');
      row.addEventListener('click',go);
      row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();go();}});
    });
    panel.querySelectorAll('[data-trim-break]').forEach(row=>{
      const go=()=>video.requestReplaySeek?.(Number(row.dataset.trimAt),'moment');
      row.addEventListener('click',go);
      row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();go();}});
    });
    video.removeEventListener('timeupdate',video.trimTick);
    video.trimTick=null;
    const scrubber=video.nextElementSibling?.querySelector('.ab-replay-scrubber');
    scrubber?.querySelectorAll('.op-skip-tick').forEach(tick=>tick.remove());
    if(active) {
      const timing=trim.replay_timing;
      video.trimReal=position=>{
        const i=timing.frame_video_seconds.findLastIndex(t=>t<=position+1e-6);
        return i<0?0:Math.min(timing.frame_orig_video_seconds[i+1]??Infinity,timing.frame_orig_video_seconds[i]+position-timing.frame_video_seconds[i]);
      };
      const ticks=()=>{
        if(!scrubber||!(video.duration>0))return;
        scrubber.querySelectorAll('.op-skip-tick').forEach(tick=>tick.remove());
        // 11-18 ui改动 (user): the seek bar carries nothing but the track; cuts and stages are in the step list.
      };
      video.addEventListener('loadedmetadata',ticks,{once:true});ticks();
      const figure=video.closest('figure');
      let flash=figure?.querySelector('.op-skip-flash'),hide=0,last=video.currentTime;
      if(figure&&!flash){flash=document.createElement('span');flash.className='op-skip-flash';flash.setAttribute('role','status');figure.append(flash);}
      video.trimTick=()=>{
        const now=video.currentTime;
        if(flash&&!video.paused&&!video.seeking&&now>last&&now-last<1.5*video.playbackRate)
          for(const b of trim.breaks)if(last<b.trim_at&&now>=b.trim_at){
            flash.textContent=`⏭ Skipped ${skipText(b.skipped_seconds)}`;flash.dataset.show='true';
            clearTimeout(hide);hide=setTimeout(()=>{flash.dataset.show='false';},1400);
          }
        last=now;
      };
      video.addEventListener('timeupdate',video.trimTick);
    }
    video.dispatchEvent(new Event('ratechange'));
  }

  function bindIndustrialReplayControls() {
    if (!root.classList.contains('ab-industrial')) return;
    const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${{
      play:'<path d="m8 5 11 7-11 7Z" fill="currentColor" stroke="none"/>',
      pause:'<path d="M8 5v14M16 5v14" stroke-width="4"/>',
      volume:'<path d="m11 5-6 4H2v6h3l6 4ZM15 8a6 6 0 0 1 0 8M18 5a10 10 0 0 1 0 14"/>',
      muted:'<path d="m11 5-6 4H2v6h3l6 4ZM17 9l5 6M22 9l-5 6"/>',
      fullscreen:'<path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"/>',
      more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    }[name]}</svg>`;
    view.querySelectorAll('video[data-history-replay]').forEach(video => {
      video.industrialTransportAbort?.abort();
      const controller = new AbortController();
      video.industrialTransportAbort = controller;
      const options = {signal:controller.signal};
      const bar = document.createElement('div');
      bar.className = 'ab-replay-transport';
      bar.setAttribute('role', 'group');
      bar.setAttribute('aria-label', 'Replay controls');
      bar.innerHTML = `<button type="button" data-replay-play aria-label="Play replay">${icon('play')}</button><time data-replay-clock>00:00</time><div class="ab-replay-scrubber"><input type="range" data-replay-seek min="0" max="0" step="0.01" value="0" aria-label="Replay position" disabled><output class="ab-replay-bubble" aria-hidden="true">00:00</output></div><time data-replay-duration>00:00</time><button type="button" data-replay-rate aria-label="Playback speed: 1×">1×</button><button type="button" data-replay-mute aria-label="Mute replay">${icon('volume')}</button><button type="button" data-replay-fullscreen aria-label="Fullscreen replay">${icon('fullscreen')}</button><button type="button" data-replay-native aria-label="More playback controls" aria-expanded="false">${icon('more')}</button>`;
      video.after(bar);
      // 11-20 (user: "Trimmed / Original should be near the timeline; now they are hard to see"): the length switch sits
      // in the replay's own control bar, right after the duration it changes.
      const trimSwitch=video.id==='ab-history-replay'&&video.closest('[data-execution-viewer]')?.querySelector('[data-trim-bar]');
      if(trimSwitch){trimSwitch.classList.add('op-trim-in-bar');bar.querySelector('[data-replay-duration]').after(trimSwitch);}
      // Full browser playback controls (volume, download, picture-in-picture)
      // are still accessible through More; avoid two permanent transport bars.
      video.controls = video.industrialNativeControls === true;
      const play = bar.querySelector('[data-replay-play]');
      const range = bar.querySelector('[data-replay-seek]');
      const scrubber = bar.querySelector('.ab-replay-scrubber');
      const rate = bar.querySelector('[data-replay-rate]');
      const mute = bar.querySelector('[data-replay-mute]');
      const native = bar.querySelector('[data-replay-native]');
      const clock = value => {
        const seconds = Math.max(0, Math.floor(Number(value) || 0));
        return `${String(Math.floor(seconds / 60)).padStart(2,'0')}:${String(seconds % 60).padStart(2,'0')}`;
      };
      const chapterData = (() => { try { return JSON.parse(video.closest('[data-execution-viewer]')?.querySelector('[data-replay-chapters]')?.dataset.replayChapters || 'null'); } catch (_) { return null; } })();
      const nowTag = document.createElement('span'); nowTag.className = 'ab-replay-stage'; nowTag.hidden = true;
      bar.querySelector('[data-replay-clock]').after(nowTag);
      let chapterDuration = 0;
      const drawChapters = duration => {
        if (!chapterData || !(duration > 0) || duration === chapterDuration) return;
        chapterDuration = duration;
        scrubber.querySelectorAll('.ab-chapter-tick,.ab-chapter-stop').forEach(el => el.remove());
      };
      const stageAt = position => { let label = ''; for (const c of chapterData?.list || []) if (c.at <= position + 0.05) label = c.label; return label || chapterData?.list?.[0]?.label || ''; };
      const update = () => {
        const duration = Number.isFinite(video.duration) ? video.duration : 0;
        if (chapterData?.list?.length) { drawChapters(duration); const label = stageAt(Math.min(duration, video.currentTime || 0)); nowTag.hidden = !label; nowTag.textContent = label ? `▸ ${label}` : ''; }
        const position = Math.min(duration, video.currentTime || 0);
        range.max = String(duration);
        range.disabled = duration <= 0;
        range.value = String(position);
        range.setAttribute('aria-valuetext', `${clock(position)} of ${clock(duration)}`);
        scrubber.style.setProperty('--seek', `${duration ? position / duration * 100 : 0}%`);
        bar.querySelector('[data-replay-clock]').textContent = clock(position);
        const trimmed = video.trimInfo;
        bar.querySelector('[data-replay-duration]').textContent = clock(duration) + (trimmed ? ` (real ${clock(trimmed.original_duration_seconds)})` : '');
        bar.querySelector('.ab-replay-bubble').textContent = clock(position) + (trimmed ? ` · real ${clock(video.trimReal(position))}` : '');
        const playing = !video.paused;
        if (play.dataset.playing !== String(playing)) {
          play.dataset.playing = String(playing);
          play.innerHTML = icon(playing ? 'pause' : 'play');
        }
        play.setAttribute('aria-label', video.paused ? 'Play replay' : 'Pause replay');
        rate.textContent = `${video.playbackRate}×`;
        rate.setAttribute('aria-label', `Playback speed: ${video.playbackRate}×`);
        if (mute.dataset.muted !== String(video.muted)) {
          mute.dataset.muted = String(video.muted);
          mute.innerHTML = icon(video.muted ? 'muted' : 'volume');
        }
        mute.setAttribute('aria-label', video.muted ? 'Unmute replay' : 'Mute replay');
        mute.setAttribute('aria-pressed', String(video.muted));
        native.setAttribute('aria-expanded', String(video.controls));
      };
      play.addEventListener('click', () => {
        if (!video.paused) video.pause();
        else video.play().catch(() => { play.setAttribute('aria-label','Play replay'); });
      }, options);
      range.addEventListener('input', () => {
        if (Number.isFinite(video.duration) && video.duration > 0) {
          video.currentTime = Math.max(0, Math.min(Number(range.value), video.duration));
          update();
        }
      }, options);
      // 16x is the browser's reliable limit. The choice is remembered for the next attempt and the next run.
      const rates = [.5,1,2,4,8,16];
      const remembered = Number(preference('attention.playback-rate'));
      const startRate = () => { if (rates.includes(remembered) && video.playbackRate !== remembered) video.playbackRate = remembered; };
      startRate(); video.addEventListener('loadedmetadata', startRate, options);
      rate.addEventListener('click', () => {
        const next = rates[(rates.indexOf(video.playbackRate) + 1) % rates.length] ?? 1;
        video.playbackRate = next;
        preference('attention.playback-rate', String(next));
      }, options);
      mute.addEventListener('click', () => { video.muted = !video.muted; }, options);
      native.addEventListener('click', () => {
        video.controls = !video.controls;
        video.industrialNativeControls = video.controls;
        update();
      }, options);
      video.addEventListener('fullscreenchange', () => {
        video.controls = document.fullscreenElement === video || video.industrialNativeControls === true;
        update();
      }, options);
      bar.querySelector('[data-replay-fullscreen]').addEventListener('click', () => {
        if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
        else {
          video.controls = true;
          video.requestFullscreen?.().catch(() => { video.controls = video.industrialNativeControls === true; update(); });
        }
      }, options);
      for (const event of ['loadedmetadata','durationchange','timeupdate','play','pause','ended','ratechange','volumechange','seeked']) {
        video.addEventListener(event, update, options);
      }
      // 11-20 (user: choppy timeline): timeupdate fires only ~4 times a second, so the playhead hopped. While playing,
      // move the playhead and clock every frame; the rest of the bar still updates on the events above.
      let headRaf=0,shownClock='';
      const head=()=>{
        if(!video.isConnected||video.paused||controller.signal.aborted){headRaf=0;return;}
        const duration=Number.isFinite(video.duration)?video.duration:0,position=Math.min(duration,video.currentTime||0);
        if(duration>0&&document.activeElement!==range){range.value=String(position);scrubber.style.setProperty('--seek',`${position/duration*100}%`);}
        const c=clock(position);if(c!==shownClock){shownClock=c;bar.querySelector('[data-replay-clock]').textContent=c;}
        headRaf=requestAnimationFrame(head);
      };
      video.addEventListener('play',()=>{if(!headRaf)headRaf=requestAnimationFrame(head);},options);
      if(!video.paused)headRaf=requestAnimationFrame(head);
      update();
    });
  }
  let graphOverride = initialSelection.get('graph');

  function esc(value) {
    return String(value ?? '—').replace(/[&<>"']/g, char => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[char]));
  }

  function label(value) {
    const names = {autonomous:'Zero shot',demo_first:'Demo first',reactive_help:'Help after every failed submission',agent_initiated_help:'Agent asks when stuck',
      retry_k_then_ask:'Help after 2 failed submissions',budget_matched_random_escalation:'Budget-matched random escalation',
      trace_aware_hint_only:'Trace-aware hints only',full_trace_aware_attention_planner:'Full trace-aware attention planner',
      live_human_first:'Human-first assistance',
      benchmark_proxy:'Automatic Advisor assistance',robosuite_sim:'Robosuite simulator',
      robocasa365_sim:'RoboCasa365 simulator',robocasa_sim:'RoboCasa simulator',simulation:'Simulator',real_robot:'Real robot',
      assistance:'Assistance credits',execution_seconds:'Execution time',tokens:'Tokens',gpu_seconds:'GPU time'};
    return names[value] || String(value ?? '—').replaceAll('_', ' ');
  }

  // Exact display-only mappings. Never rewrite the captured graph, its SHA,
  // immutable binding, history, or unfamiliar operator/model descriptions.
  const displayText = {
    '执行已批准的完整 Public SDK 策略。内部函数和 SDK 动作没有独立 Skill DAG 调度定义或子技能事件；本图仅记录整体任务节点。':
      'Execute the full approved Public SDK policy. Internal functions and SDK actions have no separate Skill DAG dispatch definitions or child skill events; this graph records only the overall task node.',
    '立方体抬升':'Lift the cube','台面物体移至水槽':'Move the object from the counter to the sink','移至水槽':'Move to the sink','移至柜内':'Move into the cabinet','将物体从台面移至水槽':'Move the object from the counter to the sink',
    '定位':'Locate','接近':'Approach','抓取':'Grasp','抬起':'Lift','检查':'Check','张开':'Open','夹紧':'Close',
    '公共定位':'Locate using public observations','夹爪张开':'Open the gripper','实际抓取任务':'Execute the grasp task','对准物体后接近抓取位置':'Align with the object, then approach the grasp position','抓稳后抬起物体':'Secure the grasp, then lift the object','核对原生任务结果':'Check the native task outcome',
    '本次未记录 Skill DAG':'No Skill DAG recorded for this submission',
    'Skill DAG 绑定或校验失败':'Skill DAG binding or verification failed'
  };
  function displayDescription(value, fallback = '') {
    return Object.hasOwn(displayText,value) ? displayText[value] : value || fallback;
  }

  function dateTime(value) {
    if (value == null) return '—';
    const date = typeof value === 'number' ? new Date(value * 1000) : new Date(value);
    return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('en-US', { hour12: false });
  }

  const sessionDialog = document.createElement('dialog');
  sessionDialog.className = 'ab-session-dialog';
  sessionDialog.setAttribute('aria-label', 'Agent session conversation');
  root.appendChild(sessionDialog);
  sessionDialog.addEventListener('click', event => {
    if (event.target === sessionDialog || event.target.closest('[data-close-session]')) sessionDialog.close();
  });
  const launchDialog = document.createElement('dialog');
  launchDialog.className = 'ab-session-dialog ab-launch-dialog';
  launchDialog.setAttribute('aria-label', 'Configure Attention run');
  root.appendChild(launchDialog);
  launchDialog.addEventListener('close',()=>{linkedSource=null;linkedRelation='policy_change';linkedConfiguration=null;});
  launchDialog.addEventListener('click', event => {
    if (event.target === launchDialog || event.target.closest('[data-close-launch]')) launchDialog.close();
  });

  const attemptDagDialog = document.createElement('dialog');
  attemptDagDialog.className = 'ab-session-dialog ab-attempt-dag-dialog';
  attemptDagDialog.setAttribute('data-attempt-dag-dialog', '');
  attemptDagDialog.setAttribute('aria-labelledby', 'ab-attempt-dag-title');
  root.appendChild(attemptDagDialog);
  attemptDagDialog.addEventListener('click', event => {
    if (event.target.closest('[data-close-attempt-dag]')) closeAttemptDag();
    else if (event.target === attemptDagDialog) {
      const rect=attemptDagDialog.getBoundingClientRect();
      if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)closeAttemptDag();
    }
  });
  function closeAttemptDag() {
    const closed=activeAttemptDag;activeAttemptDag=null;
    attemptDagDialog.close();attemptDagDialog.replaceChildren();
    if(closed?.runId===selectedRun) {
      [...view.querySelectorAll('[data-flow-kind=attempt]')].find(e=>e.dataset.entityId===closed.attemptId)?.focus({preventScroll:true});
    }
  }
  attemptDagDialog.addEventListener('cancel',event=>{event.preventDefault();closeAttemptDag();});
  attemptDagDialog.addEventListener('close',()=>{if(!attemptDagDialog.open)closeAttemptDag();});


  let activeFlowDetail=null, activeMoreRun=null;
  function createDetailDialog(name,attribute,closeAttribute,close) {
    const dialog=document.createElement('dialog');
    dialog.className=`ab-session-dialog ab-detail-dialog ${name}`;
    dialog.setAttribute(attribute,'');dialog.setAttribute('aria-labelledby',`${attribute}-title`);
    root.appendChild(dialog);
    dialog.addEventListener('click',event=>{
      const rect=dialog.getBoundingClientRect();
      if(event.target.closest(`[${closeAttribute}]`)||event.target===dialog&&
        (event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom))close();
    });
    dialog.addEventListener('cancel',event=>{event.preventDefault();close();});
    return dialog;
  }
  const flowDetailDialog=createDetailDialog('ab-flow-detail-dialog','data-flow-detail-dialog','data-close-flow-detail',closeFlowDetail);
  const moreDialog=createDetailDialog('ab-more-dialog','data-more-dialog','data-close-more',closeMore);
  function closeFlowDetail() {
    const closed=activeFlowDetail;activeFlowDetail=null;
    flowDetailDialog.close();flowDetailDialog.replaceChildren();
    if(closed?.runId===currentSnapshot?.run.run_id) {
      [...view.querySelectorAll(`[${closed.returnAttribute}]`)].find(e=>e.getAttribute(closed.returnAttribute)===closed.key)?.focus({preventScroll:true});
    }
  }
  function closeMore() {
    activeMoreRun=null;moreDialog.close();moreDialog.replaceChildren();
    view.querySelector('[data-open-more]')?.focus({preventScroll:true});
  }
  function detailIdentity(details) {
    return details.dataset.persistDetail||`${details.closest('[data-secondary]')?.dataset.secondary||''}:${details.closest('[data-feedback-layer]')?.dataset.feedbackLayer||''}:${details.querySelector(':scope > summary')?.textContent}`;
  }
  function replaceDialog(dialog,html) {
    const expanded=new Set([...dialog.querySelectorAll('details[open]')].map(detailIdentity));
    const active=document.activeElement,inside=dialog.contains(active);
    const detail=inside&&active?.tagName==='SUMMARY'?detailIdentity(active.parentElement):null;
    const identity=inside?[...active.attributes].find(a=>a.name==='id'||a.name==='name'||a.name.startsWith('data-')):null;
    const input=inside&&active?.tagName==='INPUT'?{value:active.value,start:active.selectionStart,end:active.selectionEnd,direction:active.selectionDirection}:null;
    const scroll=dialog.scrollTop;
    dialog.innerHTML=html;
    for(const item of dialog.querySelectorAll('details'))item.open=expanded.has(detailIdentity(item));
    dialog.scrollTop=scroll;
    if(inside) {
      const target=detail?[...dialog.querySelectorAll('details')].find(e=>detailIdentity(e)===detail)?.querySelector(':scope > summary'):
        identity?[...dialog.querySelectorAll(`[${identity.name}]`)].find(e=>e.getAttribute(identity.name)===identity.value):null;
      (target||dialog.querySelector('[data-close-flow-detail],[data-close-more]'))?.focus({preventScroll:true});
      if(target&&input) {target.value=input.value;if(input.start!=null)target.setSelectionRange(input.start,input.end,input.direction);}
    }
  }
  function detailHeader(title,attribute,closeAttribute) {
    return `<header class="ab-dag-dialog-header"><div><span class="label">${attribute==='data-more-dialog'?'Developer tools':'Task flow'}</span><h3 id="${attribute}-title">${esc(title)}</h3></div><button type="button" ${closeAttribute} aria-label="Close ${esc(title)}">Close</button></header><p class="ab-detail-stale" data-detail-stale-warning role="alert" ${root.dataset.connection!=='disconnected'?'hidden':''}>Disconnected · showing older records</p>`;
  }
  function openFlowDetail(snapshot,key) {
    const node=flowModel(snapshot).nodes.find(n=>n.key===key);if(!node)return;
    if(node.attemptId) {openAttemptDag(snapshot,node.attemptId);return;}
    const returnAttribute=document.activeElement?.hasAttribute('data-open-flow-node')?'data-open-flow-node':'data-flow-id';
    activeFlowDetail={runId:snapshot.run.run_id,key,returnAttribute};
    refreshFlowDetail(snapshot,true);flowDetailDialog.showModal();
    flowDetailDialog.querySelector('[data-close-flow-detail]')?.focus({preventScroll:true});
  }
  function refreshFlowDetail(snapshot,opening=false) {
    if(!activeFlowDetail||(!flowDetailDialog.open&&!opening))return;
    const node=flowModel(snapshot).nodes.find(n=>n.key===activeFlowDetail.key);
    if(snapshot.run.run_id!==activeFlowDetail.runId||!node) {closeFlowDetail();return;}
    const title={response:node.title+' · Feedback',request:node.title+' · Details',end:'Run outcome',result:'Result records',planned:node.title+' · Not started'}[node.kind]||node.title;
    replaceDialog(flowDetailDialog,detailHeader(title,'data-flow-detail-dialog','data-close-flow-detail')+`<div class="ab-detail-body">${nodeDetail(snapshot,node)}</div>`);
    bindNodeActions(flowDetailDialog,snapshot);
  }
  function moreButton() {return '<button type="button" class="ab-button-quiet" data-open-more aria-haspopup="dialog">More ···</button>';}
  function openMore() {
    activeMoreRun=currentSnapshot?.run.run_id||'empty';
    refreshMoreDialog(true);moreDialog.showModal();
    moreDialog.querySelector('[data-close-more]')?.focus({preventScroll:true});
  }
  function refreshMoreDialog(opening=false) {
    if(!activeMoreRun||(!moreDialog.open&&!opening))return;
    if(activeMoreRun!==(currentSnapshot?.run.run_id||'empty')) {closeMore();return;}
    const content=secondaryPanel(currentSnapshot);
    replaceDialog(moreDialog,detailHeader('More','data-more-dialog','data-close-more')+`<div class="ab-detail-body">${content}</div>`);
    bindOrchestratorControls(moreDialog);
  }
  function bindNodeActions(scope,snapshot) {
    scope.querySelectorAll('[data-node-replay]').forEach(button=>button.addEventListener('click',()=>{
      if(!snapshot.attempts.some(a=>a.attempt_id===button.dataset.nodeReplay))return;
      stored(`attention.history:${snapshot.run.run_id}`,button.dataset.nodeReplay);
      if(flowDetailDialog.open)closeFlowDetail();if(attemptDagDialog.open)closeAttemptDag();
      render(currentSnapshot);view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
    }));
    scope.querySelector('[data-open-flow-request]')?.addEventListener('click',event=>{
      selectedRequest=event.currentTarget.dataset.openFlowRequest;closeFlowDetail();render(currentSnapshot);
      const history=view.querySelector('[data-request-history]');
      if(!actionableRequests(snapshot).some(r=>r.request_id===selectedRequest)&&history)history.open=true;
      view.querySelector('[data-core-region=request]')?.scrollIntoView({block:'start'});
      view.querySelector('#ab-hint-content')?.focus({preventScroll:true});
    });
  }
  function attemptSummary(snapshot,attempt) {
    const native=snapshot.eval?.native_outcomes?.[attempt.attempt_id];
    const outcome=native?.evaluated===true?(native.native_success===true?'Task successful':native.native_success===false?'Task unsuccessful':'Outcome unconfirmed'):'Task outcome unconfirmed';
    return `<section class="ab-attempt-summary" data-attempt-summary><div class="ab-node-summary"><b>${esc(outcome)}</b><button type="button" data-node-replay="${esc(attempt.attempt_id)}">View this replay</button></div><details data-node-technical data-persist-detail="attempt-technical:${esc(attempt.attempt_id)}"><summary>Submission details</summary><dl><dt>Submission</dt><dd>${esc(attempt.attempt_id)}</dd><dt>Started</dt><dd>${esc(dateTime(attempt.started_at))}</dd><dt>Ended</dt><dd>${esc(dateTime(attempt.ended_at))}</dd><dt>Status source</dt><dd>${esc(attempt.status_source||'Persisted submission')}</dd></dl></details></section>`;
  }

  const runNotice = document.createElement('aside');
  runNotice.id = 'ab-run-notice';
  runNotice.hidden = true;
  runNotice.setAttribute('role', 'alert');
  root.appendChild(runNotice);
  function showRunNotice(text) {
    runNotice.replaceChildren();
    const message = document.createElement('strong'); message.textContent = text;
    const close = document.createElement('button'); close.type = 'button';
    close.textContent = 'Close'; close.setAttribute('aria-label', 'Close run notification');
    close.addEventListener('click', () => { runNotice.hidden = true; });
    runNotice.append(message, close); runNotice.hidden = false;positionRunNotice();
  }

  function positionRunNotice(){
    if(runNotice.hidden)return;
    runNotice.style.top='18px';
    const card=view.querySelector('[data-run-overview]');
    if(!card)return;
    const a=card.getBoundingClientRect(),b=runNotice.getBoundingClientRect();
    if(a.bottom>b.top&&b.bottom>a.top&&a.right>b.left&&b.right>a.left){
      runNotice.style.top=`${a.bottom+b.height+26<innerHeight?a.bottom+8:Math.max(18,a.top-b.height-8)}px`;
    }
  }

  // hero: the page-title call to action once a run has ended (the cover's NEW RUN look); otherwise the plain button in the controls row.
  function launchButton(snapshot=null,hero=false) {
    const cls=hero?'ab-button-primary op-new-run':'ab-button-primary',label=hero?'<span class="op-new-run-tri" aria-hidden="true"></span>New run':'New run';
    if(snapshot?.dev_v2?.lifecycle?.can_create_new===false)return `<button class="${cls}" type="button" data-open-launch disabled title="Original goal resources or worker availability prevent a new run">${label}</button>`;
    return `<button class="${cls}" type="button" data-open-launch ${(root.dataset.embodiment==='franka'?launchOptions?.dev_v2?.franka?.tasks?.length:launchOptions?.dev_v2?.profiles?.some(p=>p.enabled)) ? '' : 'disabled'}>${label}</button>`;
  }
  // Repeat keeps a settled Agent run's settings; older One call runs have no Agent settings to repeat.
  function runAgainButton(snapshot) {
    return snapshot?.dev_v2 && isTerminal(snapshot) && snapshot.dev_v2_selection?.dev_mode==='agent'
      ? '<button type="button" data-open-run-again>Run again with the same settings</button>' : '';
  }
  // Run again + Continue read as one split pill (11-14, user picked B), so they wrap to a new line together.
  function runPair(snapshot) {
    const inner=runAgainButton(snapshot)+continueButton(snapshot);
    return inner?`<span class="op-run-pair">${inner}</span>`:'';
  }
  function canContinue(snapshot) {
    return Boolean(snapshot?.dev_v2 && snapshot.dev_v2_selection?.dev_mode==='agent' && isTerminal(snapshot)
      && root.dataset.remote!=='1' && snapshot.lobby?.mine!==false && launchOptions?.dev_v2?.continue_from_attempt
      && snapshot.dev_v2.versions?.some(v=>v.valid===true));
  }
  function forkIcon(size=15) {
    return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9a6 6 0 0 1-6 6H6"/></svg>`;
  }
  // The per-attempt button is a small ghost button inside the attempt card's header row; the page-level one keeps its text.
  function continueButton(snapshot,version=null) {
    if(!canContinue(snapshot)||version!=null&&!snapshot.dev_v2.versions.some(v=>v.version===version&&v.valid===true))return '';
    const label=version==null?'Continue from a submission…':'Continue from here';
    return `<button type="button" class="op-continue${version==null?'':' op-continue-ghost'}" data-continue-attempt data-open-fork ${version==null?'':`data-fork-version="${esc(version)}"`}>${forkIcon(version==null?15:14)}${esc(label)}</button>`;
  }
  // Short labels for the check chips; the full sentence stays in the chip's tooltip (and, for a block, under the chips).
  const FORK_CHECK_LABELS={ok:{scene:'Same task and scene',sdk:'Same SDK'},
    warn:{sdk:'SDK text changed',grasp_settings:'Grasp settings changed',execution_settings:'Execution settings changed',run_notes:'Run notes not carried'}};
  function forkCheckChip(check) {
    const level=['ok','warn','block'].includes(check.level)?check.level:'warn';
    const short=FORK_CHECK_LABELS[level]?.[check.id]||check.title;
    const mark=level==='ok'?'✓':level==='block'?'✕':'!';
    return `<span class="fk-chip fk-check" data-level="${level}" title="${esc([check.title,check.body].filter(Boolean).join(' '))}">${mark} ${esc(short)}</span>`;
  }
  function forkAttemptVerdict(version,row) {
    if(row?.valid===false||version?.valid===false)return ['Invalid','grey'];
    if(version?.native_success===true)return ['Solved','green'];
    const passed=version?.evaluator_review?.passed;
    if(passed===false)return ['Eval fail','red'];
    if(passed===true)return ['Eval pass','amber'];
    if(version?.eval_unavailable)return ['Eval did not run','amber'];
    return row?.outcome?[row.outcome==='unsuccessful'?'Not solved':row.outcome,'grey']:['Checking…','grey'];
  }
  // " · detail" at the end of a line is shown muted.
  function forkLineHtml(line) {
    const text=String(line),at=text.indexOf(' · ');
    return at<0?esc(text):`${esc(text.slice(0,at))}<em class="fk-muted">${esc(text.slice(at))}</em>`;
  }
  function forkPanel(form,start,onChange) {
    const cell=currentSnapshot.dev_v2,eid=cell.experiment_id,key=cell.key;
    const {source,profile,reason}=start;
    const franka=currentSnapshot.dev_v2_selection?.embodiment==='franka';
    const versions=cell.versions.filter(v=>v.valid===true).map(v=>v.version).sort((a,b)=>a-b);
    const state={version:versions.includes(start.version)?start.version:versions.at(-1),carry:'feedback',preview:null,attempts:null,loading:true,error:'',seq:0,manifest:null,pictureError:''};
    const header=launchDialog.querySelector('.ab-launch-header');
    header.querySelector('.kicker').textContent='NEW RUN / CONTINUE FROM AN ATTEMPT';
    // The wizard already owns this section: it joined step 01 when the dialog was built.
    const panel=form.querySelector('[data-fork-panel]');
    const taskKey=fixtureTaskKey({task_id:source.task_id,rules_profile:source.execution_profile==='r5-fixture-20261031'?source.execution_profile:null});
    const lock=()=>{
      const values={benchmark:source.suite,task_id:taskKey,
        v2_mode:'interactive',seed:String(source.seed),robot_model:source.robot?.model,execution_arm:source.robot?.execution_arm};
      for(const [name,value] of Object.entries(values)){
        if(!franka||name!=='seed')form[name].innerHTML=`<option value="${esc(value)}">${esc(value)}</option>`;
        form[name].value=String(value??'');form[name].disabled=true;
        form[name].closest('label').hidden=true;
      }
    };
    form.querySelector('[data-task-picker]').hidden=true;
    if(!form.goal_id.readOnly)form.goal_id.value=`daily-v2-fork-${Date.now()}`;
    const armNames={single:'single arm',left:'left arm',right:'right arm',both:'both arms'};
    const dateText=value=>{
      const date=typeof value==='number'?new Date(value*1000):null;
      return date&&!Number.isNaN(date.getTime())?`${date.toLocaleDateString('en-US',{month:'short',day:'numeric'})}, ${date.toLocaleTimeString('en-US',{hour:'2-digit',minute:'2-digit',hour12:false})}`:'';
    };
    const lockIcon=size=>`<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>`;
    const picture=(card,seed)=>{
      if(franka)return `${card?taskCardHtml(card,{seed,picturesOnly:true}):''}<p class="tp-sentence">The same 3 frozen pretrain scenes as the source run.</p>`;
      const shown=card?.pictures.get(seed);
      const pic=(file,alt,tag)=>`<span class="tp-pic"><span class="tp-zoom"><img src="./tasks/${esc(file)}" alt="${esc(alt)}" width="640" height="360" decoding="sync"></span><span class="tp-tag${tag==='DONE'?' tp-tag-done':''}">${tag}</span></span>`;
      if(shown)return `<span class="tp-pics">${pic(shown.start,shown.alt_start||`Start of ${card.title}, seed ${seed}`,'START')}<span class="tp-between" aria-hidden="true">→</span>${pic(shown.done,shown.alt_done||`Done: ${card.title}, seed ${seed}`,'DONE')}</span>`;
      const why=state.pictureError?`Task pictures could not load: ${state.pictureError}`:!state.manifest?'Loading the task pictures…':card?.missing.get(seed)||`No picture for seed ${seed}`;
      return `<span class="tp-pics"><span class="tp-pic tp-nopic"><span>${esc(why)}</span><span class="tp-tag">START</span></span></span>`;
    };
    function render() {
      const p=state.preview,keep=focusKey();
      if(p?.attempts)state.attempts=p.attempts;
      const rows=state.attempts||cell.versions,solved=cell.versions.some(v=>v.native_success===true);
      const card=state.manifest?taskPickerCards([{value:taskKey,label:taskName(source.task_id),group:'',seeds:[source.seed]}],state.manifest)[0]:null;
      const title=card?.title||taskName(source.task_id),v=state.version;
      const earlier=v===1?'Submission 1':`Submissions 1–${v}`;
      const profileName=source.execution_profile==='r5-fixture-20261031'?'R5 fixture rules':!source.execution_profile||source.execution_profile==='legacy'?'Legacy rules':source.execution_profile;
      const checks=(p?.checks||[]).filter(r=>r.id!=='excluded'),excluded=(p?.checks||[]).find(r=>r.id==='excluded');
      const blocks=[...(!profile?[{title:`Cannot continue this run: ${reason||'The source configuration is no longer offered.'}`}]:[]),
        ...(state.error?[{title:state.error}]:[]),...(p?.checks||[]).filter(r=>r.level==='block'&&r.body)];  // a block without a body is already the whole chip text
      const chips=[...(!profile?[`<span class="fk-chip fk-check" data-level="block">✕ Source not offered</span>`]:[]),
        ...(state.loading?['<span class="fk-chip fk-check" data-level="pending">Checking the source submission…</span>']:[]),
        ...(state.error?[`<span class="fk-chip fk-check" data-level="block" title="${esc(state.error)}">✕ ${esc(state.error)}</span>`]:[]),
        ...checks.map(forkCheckChip)];
      header.querySelector('h3').textContent=`Continue from Submission ${v}`;
      panel.innerHTML=`<p class="fk-src" data-fork-source><span class="fk-src-icon">${forkIcon(16)}</span><span class="fk-src-k">CONTINUING</span><span class="fk-src-what">${esc([title,dateText(p?.created_at),`${rows.length} submission${rows.length===1?'':'s'}`,solved?'Solved':'Not solved'].filter(Boolean).join(' · '))}</span><span class="fk-chip fk-excluded" title="${esc(excluded?[excluded.title,excluded.body].join(' '):'Excluded from comparison.')}">Excluded from comparison</span></p>
        <div class="ab-run-section-head fk-head"><h4>Pick the starting submission</h4><small>Its code becomes version 1 of the new run. Task and scene stay the same.</small></div>
        <div class="fk-cols">
          <div class="fk-attempts" role="radiogroup" aria-label="Source submission"><p class="tp-list-h">Submissions</p>${rows.map(row=>{
            const full=cell.versions.find(x=>x.version===row.version)||row,[verdict,tone]=forkAttemptVerdict(full,row),off=row.valid===false,on=row.version===v;
            const reasonText=row.reason||(off?'The code never passed the validator.':'');
            return `<button type="button" class="tp-item fk-att${on?' is-selected':''}" role="radio" aria-checked="${on}" data-fork-attempt-card="${row.version}" ${off?'disabled':''}><span class="fk-att-top"><b class="tp-title">Submission ${row.version}</b><span class="fk-chip" data-tone="${tone}">${esc(verdict)}</span>${row.lines!=null?`<span class="fk-lines">${esc(row.lines)} lines</span>`:''}</span>${reasonText?`<span class="tp-item-sub fk-reason">${esc(reasonText)}</span>`:''}</button>`;}).join('')}</div>
          <div class="tp-card tp-preview-card fk-task" data-fork-conditions>${picture(card,source.seed)}
            <div class="tp-body fk-task-body">
              <div class="fk-title-row"><b class="tp-title">${esc(title)}</b><span class="tp-badge" title="${esc(source.execution_profile||'legacy')}">${esc(profileName)}</span><span class="fk-lock">${lockIcon(12)}Fixed to the source run</span></div>
              <div class="fk-seedrow">Scene seed <button type="button" class="tp-seed" aria-pressed="true" disabled>${lockIcon(11)}${esc(source.seed)}</button><span>· ${esc(source.robot?.model)} · ${esc(armNames[source.robot?.execution_arm]||source.robot?.execution_arm)} · interactive</span></div>
              <p class="fk-lbl">Carry into the new run</p>
              <div class="fk-carry" role="radiogroup" aria-label="Carry into the new run">${[['feedback','Code + earlier feedback',`Code, plus what happened in ${earlier}`],['code','Code only',`Just policy.py from Submission ${v}`]].map(([id,name,note])=>`<label class="fk-opt${state.carry===id?' is-on':''}"><input type="radio" name="fork_carry" value="${id}" ${state.carry===id?'checked':''}><span class="fk-opt-t"><i aria-hidden="true"></i>${name}</span><small>${note}</small></label>`).join('')}</div>
              <p class="fk-lbl">What Dev will see</p>
              <ol class="fk-see" data-fork-prompt>${(p?.prompt_includes||[]).map((line,i)=>`<li><span class="fk-n" aria-hidden="true">${i+1}</span><span>${forkLineHtml(line)}</span></li>`).join('')}</ol>
              <p class="fk-not">Not carried: ${state.carry==='code'?'earlier feedback, ':''}anything after Submission ${v}, the old Dev conversation${franka?'':', Memory notes from this run'}.</p>
            </div></div>
        </div>
        <div class="fk-checks" aria-live="polite"><span class="fk-lbl">Checks</span>${chips.join('')}</div>${blocks.map(b=>`<p class="fk-block" data-level="block" role="alert">${esc([b.title,b.body].filter(Boolean).join(' '))}</p>`).join('')}`;
      if(keep)panel.querySelector(keep)?.focus();
      lock();onChange();
    }
    // One set of listeners on the panel: its content is replaced on every preview.
    const focusKey=()=>{
      const el=typeof document!=='undefined'?document.activeElement:null;
      if(!el||!panel.contains?.(el))return '';
      return el.dataset?.forkAttemptCard?`[data-fork-attempt-card="${el.dataset.forkAttemptCard}"]`:el.name==='fork_carry'?`[name="fork_carry"][value="${el.value}"]`:'';
    };
    panel.addEventListener('click',event=>{
      const button=event.target.closest?.('[data-fork-attempt-card]');
      if(!button||button.disabled)return;
      const version=Number(button.dataset.forkAttemptCard);
      if(version!==state.version){state.version=version;load();}
    });
    panel.addEventListener('change',event=>{
      if(event.target.name!=='fork_carry')return;
      state.carry=event.target.value;load();
    });
    panel.addEventListener('keydown',event=>{
      const button=event.target.closest?.('[data-fork-attempt-card]');
      if(!button||!['ArrowDown','ArrowUp','ArrowRight','ArrowLeft'].includes(event.key))return;
      const all=[...panel.querySelectorAll('[data-fork-attempt-card]')].filter(b=>!b.disabled),i=all.indexOf(button);
      const next=all[(i+(event.key==='ArrowDown'||event.key==='ArrowRight'?1:-1)+all.length)%all.length];
      if(next){event.preventDefault();next.focus();}
    });
    async function load() {
      const seq=++state.seq;state.loading=true;state.error='';state.preview=null;render();
      try {
        const response=await fetch(`/api/dev-v2/experiments/${encodeURIComponent(eid)}/fork-preview?cell=${encodeURIComponent(key)}&version=${state.version}&carry=${state.carry}`,{cache:'no-store'});
        const value=await response.json();
        if(seq!==state.seq)return;
        if(!response.ok)throw new Error(value.error||`HTTP ${response.status}`);
        state.preview=value;
      } catch(error) {if(seq===state.seq)state.error=error.message;}
      finally {if(seq===state.seq){state.loading=false;render();}}
    }
    (franka?loadFrankaTaskPickerManifest():loadTaskPickerManifest()).then(manifest=>{state.manifest=manifest;},error=>{state.pictureError=error?.message||String(error);}).then(render);
    load();
    return {lock,ready:()=>Boolean(profile&&state.preview&&!state.preview.blocked&&!state.loading&&!state.error),
      request:()=>({experiment_id:eid,cell:key,version:state.version,carry:state.carry})};
  }
  function attemptLabel(status) {
    return {running:'Submission running', succeeded:'Submission succeeded', failed:'Submission unsuccessful', timed_out:'Submission timed out', cancelled:'Submission cancelled'}[status] || 'Not executed yet';
  }
  function isTerminal(snapshot) {
    return ['completed', 'failed', 'cancelled', 'condition_invalid', 'needs_review', 'stopped', 'budget_exhausted', 'timed_out', 'not_started'].includes(snapshot.run.status);
  }
  function executionFailure(trace) {
    const failure = trace?.failure;
    // Authorized traces carry an explicit no-failure summary with a message.
    return failure?.stage === 'none' && failure?.error_type === 'none' ? null : failure;
  }
  function replyExpired(request) {
    return request?.deadline_at != null && request.deadline_at * 1000 <= Date.now();
  }
  function actionableRequests(snapshot) {
    return isTerminal(snapshot) || snapshot.station.interrupt ? [] : snapshot.requests.filter(request =>
      request.state === 'pending' && request.mode === 'live_human_first' && !replyExpired(request));
  }

  // Keep the alert outside the replaced view. It never focuses, scrolls or
  // handles a click, and its receipt belongs only to this browser tab.
  const requestAlert = document.createElement('aside');
  requestAlert.id = 'ab-request-alert'; requestAlert.hidden = true;
  requestAlert.setAttribute('popover', 'manual');
  requestAlert.setAttribute('role', 'status');
  requestAlert.setAttribute('aria-live', 'polite');
  requestAlert.setAttribute('aria-atomic', 'true');
  requestAlert.innerHTML = '<div class="ab-alert-pulse" aria-hidden="true"></div><div class="ab-alert-scan" aria-hidden="true"></div><div class="ab-alert-message"><strong>HUMAN INPUT REQUIRED</strong><p></p></div>';
  root.appendChild(requestAlert);
  // The page-wide call for a person's reply: a jolt, then a lock onto panel 04, then a thin frame until the wait ends.
  // Only the form decides, so a viewer who cannot reply never sees it. Every pixel stays click-through.
  const helpAlert = document.createElement('aside');
  helpAlert.id = 'ab-help-alert'; helpAlert.hidden = true;
  helpAlert.setAttribute('popover', 'manual'); helpAlert.setAttribute('role', 'alert');
  helpAlert.innerHTML = '<div class="ab-help-scan" aria-hidden="true"></div><i class="ab-help-lock" aria-hidden="true"></i><p class="ab-help-words" data-t="HUMAN\nATTENTION\nREQUIRED">HUMAN\nATTENTION\nREQUIRED</p>';
  root.appendChild(helpAlert);
  let helpAlertKey = null, helpAlertTimers = [];
  function stopHelpAlert() {
    helpAlertTimers.forEach(clearTimeout); helpAlertTimers = [];
    if (typeof helpAlert.hidePopover === 'function' && helpAlert.matches(':popover-open')) helpAlert.hidePopover();
    helpAlert.hidden = true; helpAlertKey = null; delete helpAlert.dataset.stage;
  }
  function lockHelpAlert() {
    const panel = view.querySelector('[data-agent-reply]')?.closest('.ab-current-request,.c2')||(chatDemo()?view.querySelector('.c2[data-asking="true"]'):null);
    if (!panel) { helpAlert.dataset.stage = 'rest'; return; }
    panel.scrollIntoView({block:'center'});
    const box = panel.getBoundingClientRect(), edge = 12;
    Object.entries({x:box.left-edge,y:box.top-edge,w:box.width+2*edge,h:box.height+2*edge,cx:box.left+box.width/2,cy:box.top+box.height/2})
      .forEach(([key,value]) => helpAlert.style.setProperty('--'+key, value+'px'));
    helpAlert.dataset.stage = 'lock';
  }
  function syncHelpAlert() {
    // ?demo=wait: the sample question also plays the page-wide call so it can be looked at (nothing is sent anywhere).
    const key = view.querySelector('[data-agent-reply]')?.dataset.executionId||(chatDemo()&&view.querySelector('.c2[data-asking="true"]')?'demo-wait':null);
    if (!key) { if (helpAlertKey) stopHelpAlert(); return; }
    if (key === helpAlertKey) return;
    stopHelpAlert(); helpAlertKey = key;
    helpAlert.dataset.stage = 'jolt'; helpAlert.hidden = false;
    if (typeof helpAlert.showPopover === 'function') helpAlert.showPopover();
    helpAlertTimers = [setTimeout(lockHelpAlert, 4000), setTimeout(() => { helpAlert.dataset.stage = 'rest'; }, 10000)];
  }
  const seenRequestAlerts = new Set();
  const reducedAlertMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let requestAlertKey = null, requestAlertTimer = null;
  function dismissRequestAlert() {
    clearTimeout(requestAlertTimer); requestAlertTimer = null;
    if (typeof requestAlert.hidePopover === 'function' && requestAlert.matches(':popover-open')) requestAlert.hidePopover();
    requestAlert.hidden = true; requestAlertKey = null;
  }
  function syncRequestAlert(snapshot) {
    if (!snapshot || snapshot.run.run_id !== selectedRun || root.dataset.connection === 'disconnected') {
      dismissRequestAlert(); return;
    }
    const pending = actionableRequests(snapshot);
    const receipt = request => `attention.request-alert:${JSON.stringify([snapshot.run.run_id,request.request_id])}`;
    if (requestAlertKey && pending.some(request => receipt(request) === requestAlertKey)) return;
    dismissRequestAlert();
    const request = [...pending].sort((a,b) => Number(b.created_at)-Number(a.created_at))
      .find(request => !seenRequestAlerts.has(receipt(request)) && stored(receipt(request)) !== 'seen');
    if (!request) return;
    requestAlertKey = receipt(request);
    seenRequestAlerts.add(requestAlertKey); stored(requestAlertKey, 'seen');
    requestAlert.querySelector('p').textContent = request.request_type === 'hint'
      ? 'Review the request and send your hint.' : 'Review the request and choose a reply.';
    requestAlert.dataset.motion = reducedAlertMotion.matches ? 'reduced' : 'full';
    requestAlert.hidden = false;
    // Manual popovers sit above dialogs without making the workspace inert.
    // Older browsers retain the fixed-position fallback.
    if (typeof requestAlert.showPopover === 'function') requestAlert.showPopover();
    requestAlertTimer = setTimeout(dismissRequestAlert, 2500);
  }
  reducedAlertMotion.addEventListener('change', () => {
    requestAlert.dataset.motion = reducedAlertMotion.matches ? 'reduced' : 'full';
  });
  root.addEventListener('input', event => {
    if (event.target.matches('input,textarea,[contenteditable=true]')) dismissRequestAlert();
  });
  root.addEventListener('keydown', event => {
    if (event.target.matches('input,textarea,[contenteditable=true]') &&
        (event.key.length === 1 || ['Backspace','Delete'].includes(event.key))) dismissRequestAlert();
  });
  root.addEventListener('click', event => {
    if (event.target.closest('[data-answer-current],[data-respond],[data-defer-request],[data-cancel-request],#ab-emergency-interrupt')) dismissRequestAlert();
  });
  function stopText(snapshot) {
    const verb = snapshot.station.interrupt?.operator_action === 'cancel' ? 'Cancel' : 'Stop';
    const state = snapshot.station.interrupt?.state;
    const observed = state === 'requested' && snapshot.run.status !== 'running' ? 'stop_unconfirmed' : state;
    return {requested:`${verb} requested · awaiting executor confirmation`, stopped:`${verb} confirmed · physical stop verified`,
      stop_unconfirmed:`${verb} unconfirmed · check executor status`, too_late:`${verb} request had no effect · execution already ended`}[observed] || '';
  }
  function timedOutRequest(snapshot) {
    return snapshot.requests.find(request => request.mode === 'live_human_first' &&
      ((request.state === 'pending' && replyExpired(request)) || request.state === 'fallback' ||
       (snapshot.request_lifecycle?.[request.request_id] || []).some(e => ['request.timeout', 'request.fallback'].includes(e.event_type))));
  }
  function countdown(request) {
    if (request.deadline_at == null) return 'No reply deadline';
    const seconds = Math.max(0, Math.ceil(request.deadline_at - Date.now() / 1000));
    if (!DEBUG_VIEW) return seconds ? `⏱ Reply within ${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}` : 'Reply time ran out';
    return seconds ? `Reply time remaining: ${seconds} s · Reply deadline: ${dateTime(request.deadline_at)}` : 'Reply timed out · awaiting runtime handling';
  }
  let graphObserver = null;
  const flowKey = snapshot => `attention.flow:${snapshot.run.run_id}`;
  const skillKey = (snapshot, attemptId) => `attention.skill:${snapshot.run.run_id}:${attemptId}`;
  function taskName(value) {return taskTitles[value]||(/[ ]/.test(String(value??''))?String(value):taskWords(value)||label(value));}
  let taskPickerManifestLoad=null;
  function loadTaskPickerManifest() {
    if(!taskPickerManifestLoad)taskPickerManifestLoad=fetch('./tasks/manifest.json',{cache:'no-cache'}).then(response=>{
      if(!response.ok)throw new Error(`HTTP ${response.status} for tasks/manifest.json`);
      return response.json();
    }).catch(error=>{taskPickerManifestLoad=null;throw error;});
    return taskPickerManifestLoad;
  }
  let frankaTaskPickerManifestLoad=null;
  function loadFrankaTaskPickerManifest() {
    if(!frankaTaskPickerManifestLoad)frankaTaskPickerManifestLoad=fetch('./tasks/franka/manifest.json',{cache:'no-cache'}).then(response=>{
      if(!response.ok)throw new Error(`HTTP ${response.status} for tasks/franka/manifest.json`);
      return response.json();
    }).catch(()=>{frankaTaskPickerManifestLoad=null;return {tasks:[]};});
    return frankaTaskPickerManifestLoad;
  }
  // 11-10 flicker fix: a task picture is fetched and decoded once per page; the preview swaps only when the
  // new pictures are ready, so the old card stays on screen instead of a blank frame.
  const taskPictureReady=new Map();
  function loadTaskPicture(src) {
    if(!taskPictureReady.has(src)){
      const img=new Image();img.src=src;
      taskPictureReady.set(src,(img.decode?img.decode():new Promise((ok,bad)=>{img.onload=ok;img.onerror=bad;})).then(()=>img).catch(()=>{taskPictureReady.delete(src);return null;}));
    }
    return taskPictureReady.get(src);
  }
  function taskPictureSources(html) {return [...String(html).matchAll(/<img src="([^"]+)"[^>]*data-tp-img/g)].map(m=>m[1].replaceAll('&amp;','&'));}
  // 11-09: a stopped run says in plain words what happened and what to do; the internal code stays at the end for the lab.
  function fatalStopMessage(snapshot) {
    const cause=snapshot.agent?.fatal_cause;
    let raw='';try{raw=JSON.stringify([snapshot.agent?.errors,snapshot.agent?.reason,snapshot.dev_session?.reason,snapshot.dev_session?.error,snapshot.eval?.stopped_reason]);}catch(_){raw='';}
    if(/quota_unreadable_after_probe/.test(raw)||snapshot.agent?.quota?.error==='quota_unreadable_after_probe')
      return 'Quota reading unavailable: after the weekly reset, one minimal Codex probe still could not read the weekly quota. The run stopped for review. (quota_unreadable_after_probe)';
    if(/scene_contract_mismatch/i.test(raw)){
      const seed=snapshot.run?.seed??snapshot.dev_session?.seed;
      return `Could not start: this scene${seed!=null?` (seed ${seed})`:''} does not load correctly on the robot computer, so the robot never moved. Start a new run with another seed.${cause?` (error code: ${cause})`:''}`;
    }
    if(cause)return `Stopped: the run hit an internal error and cannot continue on its own. This was not caused by anything you did; start a new run, and tell the lab if it happens again. (error code: ${cause})`;
    return 'Stopped: the run stopped unexpectedly and cannot continue on its own. Start a new run, and tell the lab if it happens again.';
  }
  function quotaProbeNotice(snapshot) {
    const probe=snapshot.agent?.quota?.quota_probe;
    if(!probe)return '';
    const usage=probe.usage,tokens=usage?.total_tokens??(usage?Number(usage.input_tokens)+Number(usage.output_tokens):null);
    return `<small data-quota-reset-probe>Weekly reset quota probe: ${esc(probe.status)}${Number.isFinite(tokens)?` · ${tokens.toLocaleString('en-US')} tokens charged to this run`:''}.</small>`;
  }
  function attemptCopy(attempt) {
    return {running:'Running',failed:'Unsuccessful',succeeded:'Succeeded',cancelled:'Stopped',timed_out:'Timed out',unknown:'Unconfirmed'}[attempt.status] || 'Unconfirmed';
  }
  function flowModel(snapshot) {
    const nodes=[], edges=[], attempts=[...snapshot.attempts].sort((a,b)=>a.index-b.index);
    const node=(kind,id,title,state,copy,extra={})=>{const value={kind,id,key:`${kind}:${id}`,title,state,copy,...extra};nodes.push(value);return value;};
    const edge=(from,to,state='confirmed',copy='')=>edges.push({from:from.key,to:to.key,state,copy});
    let previous=null, previousRequests=[];
    for(const attempt of attempts) {
      const current=node('attempt',attempt.attempt_id,`Submission ${attempt.index+1}`,attempt.status,attemptCopy(attempt),{attemptId:attempt.attempt_id});
      if(previous) {
        const linked=previousRequests.filter(r=>snapshot.response_evidence?.[r.request_id]?.association?.status==='linked'&&snapshot.response_evidence[r.request_id].association.attempt_id===attempt.attempt_id);
        if(linked.length) for(const request of linked) {
          const reply=nodes.find(n=>n.key===`response:${request.request_id}`);
          if(reply) edge(reply,current,'confirmed','Linked');
        }
        else if(!previousRequests.length) edge(previous,current);
        else {
          const reply=nodes.findLast(n=>n.kind==='response'&&previousRequests.some(r=>r.request_id===n.id));
          edge(reply||previous,current,'unconfirmed','Unconfirmed');
        }
      }
      const requests=snapshot.requests.filter(r=>r.attempt_id===attempt.attempt_id).sort((a,b)=>a.created_at-b.created_at);
      for(const request of requests) {
        const pending=actionableRequests(snapshot).some(r=>r.request_id===request.request_id);
        const requestNode=node('request',request.request_id,request.request_type==='approval'?'Approval':'Help request',pending?'waiting':request.state,
          pending?'Needs your input':{answered:'Answered',fallback:'Handled by system',cancelled:'Cancelled',timeout:'Timed out'}[request.state]||'Unconfirmed',{requestId:request.request_id});
        edge(current,requestNode);
        const response=snapshot.responses[request.response_id];
        const receipt=submissionReceipts.get(`${snapshot.run.run_id}:${request.request_id}`);
        if(response||receipt) {
          const source=response?.responder==='human'?'Your reply':response?.responder==='advisor_proxy'?'System reply':response?.responder?'Other reply':'Reply';
          const reply=node('response',request.request_id,source,'answered','Received',{requestId:request.request_id});
          edge(requestNode,reply);
        }
      }
      previous=current;previousRequests=requests;
    }
    if(!attempts.length) node('preparing','prepare','Prepare','running','Starting');
    const max=snapshot.task_plan?.max_attempts ?? launches.find(l=>l.run_id===snapshot.run.run_id)?.locked?.max_attempts;
    const last=attempts.at(-1);
    if(!isTerminal(snapshot)&&!snapshot.station.interrupt&&last&&last.index+1<max&&last.status!=='succeeded'&&!(snapshot.work_items||[]).some(w=>w.state==='blocked')) {
      const planned=node('planned',String(last.index+1),`Submission ${last.index+2}`,'planned','Possible retry');
      edge(nodes.findLast(n=>n.kind==='response')||nodes.findLast(n=>n.kind==='request')||previous,planned,'planned','Possible');
    }
    if(!isTerminal(snapshot)&&(snapshot.eval?.native_success!=null||snapshot.eval?.diagnosis||snapshot.eval?.error)) {
      const result=node('result','result','Result records','unknown','Available');
      if(previous)edge(previous,result,'confirmed','Recorded');
    }
    if(isTerminal(snapshot)) {
      const end=node('end','end','Run ended',snapshot.run.status,snapshot.run.status==='cancelled'?'Cancelled':snapshot.eval?.native_success===true?'Task successful':snapshot.eval?.native_success===false?'Unsuccessful':'Outcome unconfirmed');
      if(previous) edge(previous,end,'confirmed','Ended');
    }
    return {nodes,edges};
  }
  function flowSelection(snapshot, model=flowModel(snapshot)) {
    const saved=stored(flowKey(snapshot));
    const chosen=model.nodes.find(n=>n.key===saved);
    if(chosen)return chosen;
    const pending=actionableRequests(snapshot)[0];
    return model.nodes.find(n=>pending&&n.key===`request:${pending.request_id}`)||
      model.nodes.find(n=>n.kind==='end')||model.nodes.findLast(n=>n.kind==='response')||
      model.nodes.findLast(n=>n.kind==='attempt')||model.nodes[0];
  }
  function graphEdges(edges,type) {
    return `<svg class="ab-graph-lines" style="position:absolute;left:0;top:0;pointer-events:none" aria-hidden="true"><defs><marker id="ab-${type}-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z"/></marker></defs>${edges.map(e=>`<g data-${type}-edge data-from="${esc(e.from)}" data-to="${esc(e.to)}" data-state="${esc(e.state||'confirmed')}"><path marker-end="url(#ab-${type}-arrow)"/><text>${esc(e.copy||'')}</text></g>`).join('')}</svg>`;
  }
  function taskFlow(snapshot) {
    const model=flowModel(snapshot), selected=flowSelection(snapshot,model);
    const attempts=model.nodes.filter(n=>n.kind==='attempt'), older=attempts.slice(0,-2);
    const canFold=attempts.length>3, expanded=stored(`attention.flow-expanded:${snapshot.run.run_id}`)==='true';
    let nodes=model.nodes,edges=model.edges;
    if(canFold&&!expanded) {
      const boundary=model.nodes.findIndex(n=>n.key===attempts.at(-2).key);
      const hidden=new Set(model.nodes.slice(0,boundary).map(n=>n.key));
      const history={kind:'history',id:'history',key:'history:history',title:'Earlier submissions',state:'recorded',copy:`${older.length} submissions · click to expand`};
      nodes=[history,...model.nodes.slice(boundary)];
      edges=model.edges.filter(e=>!hidden.has(e.to)).map(e=>hidden.has(e.from)?{...e,from:history.key,copy:'Folded'}:e);
    }
    return `<div class="ab-task-flow" data-task-flow data-stale="${root.dataset.connection==='disconnected'}"><div class="ab-flow-caption"><strong>Task progress</strong><span>Solid: recorded · dashed: possible or unconfirmed</span>${canFold&&expanded?'<button type="button" data-toggle-flow-history>Collapse earlier submissions</button>':''}</div><div class="ab-flow-scroll" tabindex="0" aria-label="Submission flow; scroll horizontally"><div class="ab-graph-canvas" style="position:relative" data-graph-canvas="flow">${graphEdges(edges,'flow')}<div class="ab-flow-track">${nodes.map(n=>`<button type="button" class="ab-flow-node" data-flow-kind="${esc(n.kind)}" data-entity-id="${esc(n.id)}" ${n.kind!=='history'?'aria-haspopup="dialog"':''} ${n.kind==='history'?'data-toggle-flow-history':`data-flow-id="${esc(n.key)}"`} data-graph-node="${esc(n.key)}" data-state="${esc(n.state)}" aria-pressed="${selected?.key===n.key}"><span class="ab-node-symbol">${['failed','timed_out'].includes(n.state)?'!':n.state==='waiting'?'◆':n.state==='planned'?'○':n.state==='unknown'?'?':'●'}</span><b>${esc(n.title)}</b><small>${esc(n.copy)}</small></button>`).join('')}</div></div></div></div>`;
  }
  function skillLabel(node) {
    const known={detect:'Locate',find_objects:'Locate',segment_camera_3d:'Locate',segment_camera:'Locate',approach:'Approach',grasp:'Grasp',lift:'Lift',evaluate:'Check',open:'Open',close:'Close'};
    return known[node.name] || displayDescription(node.label || node.display_name || node.name, `Skill ${node.ordinal||''}`);
  }
  function skillCopy(node) {
    if(node.goal_status==='succeeded')return 'Goal achieved';
    if(node.goal_status==='failed')return 'Goal not achieved';
    return {running:'Running',executed:'Executed · effect unconfirmed',failed:'Execution failed',blocked:'Blocked',stopped:'Stopped',planned:'Planned',not_executed:'Not executed',unknown:'Progress unconfirmed'}[node.execution_status]||'Progress unconfirmed';
  }
  function skillStates(node, isRoot) {
    const development = {done:'Complete',review:'Awaiting review',planned:'Planned',running:'In development',failed:'Development failed'}[node.development_status] || 'Unconfirmed';
    const execution = {running:'Running',executed:'Executed',failed:'Execution failed',blocked:'Blocked',stopped:'Stopped',planned:'Planned',not_executed:'Not executed',unknown:'Unconfirmed'}[node.execution_status] || 'Unconfirmed';
    const goal = {succeeded:'Succeeded',failed:'Unsuccessful',unconfirmed:'Unconfirmed'}[node.goal_status] || 'Unconfirmed';
    return `<p data-skill-state-summary><span data-skill-state="development">Development: ${development}</span> · <span data-skill-state="execution">Execution: ${execution}</span> · <span data-skill-state="goal">${isRoot?'Native task':'Outcome'}: ${goal}</span></p>`;
  }
  function skillIcon(node) {
    // Fixed local SVGs only; names and descriptions never become SVG markup.
    const icons={
      detect:'<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5M10 7v6M7 10h6"/>',
      approach:'<path d="M4 12h15m-5-5 5 5-5 5M4 5v14"/>',
      grasp:'<path d="M5 4v8l4 4m10-12v8l-4 4M9 8v4m6-4v4M9 19h6"/><rect x="9" y="13" width="6" height="6" rx="1"/>',
      lift:'<path d="M12 15V3m-4 4 4-4 4 4M5 19h14"/><path d="M7 15v6h10v-6"/>',
      evaluate:'<path d="m7 12 3 3 7-7"/><circle cx="12" cy="12" r="9"/>',
      open:'<path d="M9 4v7l-5 5m11-12v7l5 5M4 11v5h5m11-5v5h-5"/>',
      close:'<path d="M4 4v7l5 5m11-12v7l-5 5M4 16h5v-5m11 5h-5v-5"/>',
    };
    const names={find_objects:'detect',segment_camera_3d:'detect',segment_camera:'detect',定位:'detect',接近:'approach',抓取:'grasp',抬起:'lift',检查:'evaluate',张开:'open',夹紧:'close'};
    const path=icons[names[node.name]||node.name]||icons[names[node.label]]||'<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>';
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  }
  function skillNode(node,selected) {
    const state=node.goal_status==='succeeded'?'succeeded':node.goal_status==='failed'?'failed':node.execution_status;
    return `<button type="button" class="ab-flow-node" data-skill-node="${esc(node.node_id)}" data-graph-node="${esc(node.node_id)}" data-runtime="${esc(node.execution_status)}" data-state="${esc(state)}" aria-pressed="${selected}" title="${esc(node.name)}"><span class="ab-skill-shell"><span class="ab-skill-face"><span class="ab-skill-icon" aria-hidden="true">${skillIcon(node)}</span><b>${esc(skillLabel(node))}</b><small><i class="ab-skill-status-dot" aria-hidden="true"></i>${esc(skillCopy(node))}</small></span></span>${node.dependencies?.length?'<span class="ab-skill-port" data-port="in" aria-hidden="true"></span>':''}<span class="ab-skill-port" data-port="out" aria-hidden="true"></span></button>`;
  }
  function attemptDag(snapshot, attemptId) {
    const bound=snapshot.attempt_dags?.[attemptId];
    if(bound?.status!=='bound'||bound.run_id!==snapshot.run.run_id||bound.attempt_id!==attemptId||!bound.dag?.nodes?.length)return `<div class="ab-dag-gap" data-dag-gap>No skill graph recorded for this submission <small>${esc(displayDescription(bound?.reason,'No Skill DAG bound to this submission'))}</small></div>`;
    const dag={...bound.dag,nodes:bound.dag.nodes.map((n,i)=>({...n,ordinal:i+1}))},byId=new Map(dag.nodes.map(n=>[n.node_id,n]));
    const depths=new Map(),visiting=new Set();
    const depth=id=>{if(depths.has(id))return depths.get(id);if(visiting.has(id)||!byId.has(id))return 0;visiting.add(id);const value=Math.max(0,...(byId.get(id).dependencies||[]).map(d=>depth(d)+1));visiting.delete(id);depths.set(id,value);return value;};
    const levels=new Map();for(const n of dag.nodes){const level=depth(n.node_id);if(!levels.has(level))levels.set(level,[]);levels.get(level).push(n);}
    const selected=stored(skillKey(snapshot,attemptId));
    const skill=byId.get(selected)||dag.nodes.find(n=>n.execution_status==='running')||byId.get(dag.root_skill)||dag.nodes[0];
    const edges=dag.nodes.flatMap(n=>(n.dependencies||[]).map(dep=>({from:dep,to:n.node_id,state:dep===skill.node_id||n.node_id===skill.node_id?'focused':'confirmed'})));
    const trace=Object.values(snapshot.traces).find(t=>t.attempt_id===attemptId&&(!skill.trace_id||t.trace_id===skill.trace_id));
    const referenced=(trace?.events||[]).map((event,index)=>({event,index})).filter(({event})=>(skill.event_ids||[]).includes(event.event_id));
    const hasVideo=(trace?.evidence||[]).some(e=>e.mime_type?.startsWith('video/')&&e.media_url);
    const timed=referenced.map(item=>({...item,target:replayTarget(item.event,trace.recording,hasVideo)})).find(item=>item.target.seconds!=null);
    return `<div class="ab-attempt-dag" data-attempt-dag data-attempt-id="${esc(attemptId)}" data-dag-revision="${esc(dag.revision)}"><div class="ab-flow-caption"><strong>Skill dependencies · ${dag.nodes.length} ${dag.nodes.length === 1 ? 'node' : 'nodes'}</strong><div class="ab-dag-legend" aria-label="Skill status legend"><span data-legend="running"><i aria-hidden="true"></i>Running</span><span data-legend="recorded"><i aria-hidden="true"></i>Executed</span><span data-legend="unknown"><i aria-hidden="true"></i>Unconfirmed</span></div></div><div class="ab-flow-scroll" tabindex="0" aria-label="Skill dependency graph"><div class="ab-graph-canvas" style="position:relative" data-graph-canvas="skill">${graphEdges(edges,'skill')}<div class="ab-skill-track">${[...levels.keys()].sort((a,b)=>a-b).map(level=>`<div class="ab-skill-level">${levels.get(level).map(n=>skillNode(n,skill.node_id===n.node_id)).join('')}</div>`).join('')}</div></div></div><div class="ab-skill-detail" data-skill-detail><div class="ab-skill-detail-head"><span class="ab-skill-icon" aria-hidden="true">${skillIcon(skill)}</span><div><b>${esc(skillLabel(skill))}</b><span>${esc(skillCopy(skill))}</span></div></div>${skillStates(skill,skill.node_id===dag.root_skill)}<p>${esc(displayDescription(skill.description,'No description provided for this skill'))}</p><small data-skill-basis>Evidence basis: ${esc({executor_dispatch:'Executor record',persisted_attempt:'Submission record',verified_native_result:'Native result',advisor_visible_skill_event:'Skill event'}[skill.evidence_source]||'No execution evidence yet')}</small>${timed?`<button type="button" data-skill-replay="${timed.index}" data-skill-attempt="${esc(attemptId)}"><svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="m5 3 8 5-8 5Z"/></svg>View linked segment · ${timed.target.mode==='approximate'?'Approximate position':'Synchronized position'}</button>`:`<small>${hasVideo?'No timestamp recorded for this skill; seeking is unavailable':'No recording available for this submission'}</small>`}<details data-persist-detail="skill-technical:${esc(attemptId)}"><summary>Skill technical details</summary><p>${esc(displayDescription(skill.description,'No full description provided'))}</p><p>Skill: ${esc(skill.name)} · Development status: ${esc(skill.development_status)} (independent of this execution)</p><p>Graph: ${esc(dag.graph_id)} · Revision: ${esc(dag.revision)}</p><p>Status source: ${esc(skill.evidence_source||'Not recorded')}</p><p>Evidence: ${esc((skill.event_ids||[]).join(' · ')||'Not recorded')}</p></details></div></div>`;
  }
  function nodeDetail(snapshot,selected=flowSelection(snapshot)) {
    if(!selected)return '<div data-node-detail>Waiting for the task to start.</div>';
    const request=snapshot.requests.find(r=>r.request_id===selected.requestId);
    const attempt=snapshot.attempts.find(a=>a.attempt_id===selected.attemptId);
    let content='';
    if(attempt) {
      content=attemptSummary(snapshot,attempt);
    } else if(request) {
      const response=snapshot.responses[request.response_id];
      const fallback=(response?.responder==='advisor_proxy'&&!snapshot.dev_v2)||request.state==='fallback'||(snapshot.request_lifecycle?.[request.request_id]||[]).some(e=>e.event_type==='request.fallback');
      content=`${fallback?'<div class="ab-source-badge" data-fallback>Automatic system reply · fallback</div>':response?.responder==='human'?'<div class="ab-source-badge">Your reply</div>':''}${selected.kind==='request'?`<p class="ab-node-request-copy">${actionableRequests(snapshot).some(r=>r.request_id===request.request_id)?'Awaiting your decision':esc(label(request.state))}</p><button type="button" data-open-flow-request="${esc(request.request_id)}">View request${request.state==='pending'?' and reply':''}</button>`:''}${observationPanel(snapshot,request)}<details data-node-technical data-persist-detail="node-technical:${esc(selected.key)}"><summary>Technical details</summary><pre>${esc(JSON.stringify({request_id:request.request_id,response_id:request.response_id,evidence:snapshot.response_evidence?.[request.request_id],response_use:snapshot.response_uses?.[request.request_id]},null,2))}</pre></details>`;
    } else if(selected.kind==='end'||selected.kind==='result')content=evalPanel(snapshot);
    else if(selected.kind==='planned')content='<p>This permitted follow-up submission has not started. It depends on the outcome and run conditions.</p>';
    else content='<p>Launch accepted; awaiting executor dispatch.</p>';
    return `<div class="ab-node-detail" data-node-detail>${content}</div>`;
  }
  function drawGraphs() {
    for(const canvas of root.querySelectorAll('[data-graph-canvas]')) {
      const svg=canvas.querySelector('svg'),rect=canvas.getBoundingClientRect();
      svg.setAttribute('width',canvas.scrollWidth);svg.setAttribute('height',canvas.scrollHeight);
      const nodes=new Map([...canvas.querySelectorAll('[data-graph-node]')].map(n=>[n.dataset.graphNode,n.getBoundingClientRect()]));
      for(const group of svg.querySelectorAll('g[data-from]')) {
        const a=nodes.get(group.dataset.from),b=nodes.get(group.dataset.to);if(!a||!b)continue;
        const x1=a.right-rect.left+2,y1=a.top+a.height/2-rect.top,x2=b.left-rect.left-3,y2=b.top+b.height/2-rect.top;
        const bend=Math.max(18,(x2-x1)/2),path=group.querySelector('path');
        path.setAttribute('d',`M${x1},${y1} C${x1+bend},${y1} ${x2-bend},${y2} ${x2},${y2}`);
        const text=group.querySelector('text');text.setAttribute('x',(x1+x2)/2);text.setAttribute('y',(y1+y2)/2-9);
      }
    }
  }
  function bindTaskFlow(snapshot) {
    graphObserver?.disconnect();
    for(const button of view.querySelectorAll('[data-toggle-flow-history]'))button.addEventListener('click',()=>{
      const key=`attention.flow-expanded:${snapshot.run.run_id}`;
      stored(key,stored(key)==='true'?'false':'true');render(currentSnapshot);
    });
    for(const button of view.querySelectorAll('[data-flow-id]'))button.addEventListener('click',()=>{
      const model=flowModel(snapshot),node=model.nodes.find(n=>n.key===button.dataset.flowId);if(!node)return;
      stored(flowKey(snapshot),node.key);
      if(node.attemptId)stored(`attention.history:${snapshot.run.run_id}`,node.attemptId);
      render(currentSnapshot);
      if(node.attemptId)openAttemptDag(currentSnapshot,node.attemptId);
      else openFlowDetail(currentSnapshot,node.key);
    });
    if(typeof ResizeObserver==='function') {
      graphObserver=new ResizeObserver(drawGraphs);
      root.querySelectorAll('[data-graph-canvas]').forEach(c=>graphObserver.observe(c));
    }
    requestAnimationFrame(drawGraphs);
  }

  function openAttemptDag(snapshot,attemptId) {
    if(!snapshot.attempts.some(a=>a.attempt_id===attemptId))return;
    activeAttemptDag={runId:snapshot.run.run_id,attemptId};
    refreshAttemptDag(snapshot,true);
    if(!attemptDagDialog.open)attemptDagDialog.showModal();
    attemptDagDialog.querySelector('[data-close-attempt-dag]')?.focus({preventScroll:true});
    requestAnimationFrame(drawGraphs);
  }
  function refreshAttemptDag(snapshot,opening=false) {
    if(!activeAttemptDag||(!attemptDagDialog.open&&!opening))return;
    const {runId,attemptId}=activeAttemptDag;
    const attempt=snapshot.attempts.find(a=>a.attempt_id===attemptId);
    if(runId!==snapshot.run.run_id||!attempt) {
      if(attemptDagDialog.open)closeAttemptDag();
      activeAttemptDag=null;attemptDagDialog.replaceChildren();return;
    }
    const focused=document.activeElement?.dataset.skillNode;
    const closeFocused=document.activeElement?.hasAttribute('data-close-attempt-dag');
    const expanded=[...attemptDagDialog.querySelectorAll('[data-persist-detail][open]')].map(e=>e.dataset.persistDetail);
    const scroll=attemptDagDialog.querySelector('.ab-flow-scroll')?.scrollLeft||0;
    const top=attemptDagDialog.scrollTop;
    attemptDagDialog.innerHTML=`<header class="ab-dag-dialog-header"><div class="ab-dag-heading"><div class="ab-dag-emblem" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="3" width="6" height="6" rx="1"/><rect x="2" y="15" width="6" height="6" rx="1"/><rect x="16" y="9" width="6" height="6" rx="1"/><path d="M8 6h4v12H8m4-6h4"/></svg></div><div><h3 id="ab-attempt-dag-title">Submission ${attempt.index+1} · Skill flow</h3><span>${esc(attemptCopy(attempt))} · Execution record for this submission</span></div></div><button type="button" data-close-attempt-dag aria-label="CloseSkill flow">Close</button></header><div class="ab-dag-dialog-body"><p data-dag-stale-warning role="alert" ${root.dataset.connection!=='disconnected'?'hidden':''}>Disconnected · showing an older skill graph</p>${attemptSummary(snapshot,attempt)}${attemptDag(snapshot,attemptId)}</div>`;
    attemptDagDialog.querySelectorAll('[data-persist-detail]').forEach(e=>{e.open=expanded.includes(e.dataset.persistDetail);});
    bindNodeActions(attemptDagDialog,snapshot);
    const flowScroll=attemptDagDialog.querySelector('.ab-flow-scroll');if(flowScroll)flowScroll.scrollLeft=scroll;
    attemptDagDialog.scrollTop=top;
    for(const button of attemptDagDialog.querySelectorAll('[data-skill-node]'))button.addEventListener('click',()=>{
      stored(skillKey(snapshot,attemptId),button.dataset.skillNode);
      stored(`attention.history:${runId}`,attemptId);render(currentSnapshot);
      const replay=attemptDagDialog.querySelector('[data-skill-replay]');
      if(replay)view.querySelector(`[data-execution-viewer] summary[data-replay-event="${Number(replay.dataset.skillReplay)}"]`)?.click();
    });
    attemptDagDialog.querySelector('[data-skill-replay]')?.addEventListener('click',event=>{
      const index=Number(event.currentTarget.dataset.skillReplay);
      stored(`attention.history:${runId}`,attemptId);
      closeAttemptDag();render(currentSnapshot);
      view.querySelector(`[data-execution-viewer] summary[data-replay-event="${index}"]`)?.click();
      view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
    });
    if(focused)[...attemptDagDialog.querySelectorAll('[data-skill-node]')].find(e=>e.dataset.skillNode===focused)?.focus({preventScroll:true});
    else if(closeFocused)attemptDagDialog.querySelector('[data-close-attempt-dag]')?.focus({preventScroll:true});
    attemptDagDialog.querySelectorAll('[data-graph-canvas]').forEach(c=>graphObserver?.observe(c));
    requestAnimationFrame(drawGraphs);
  }

  function runOverview(snapshot) {
    if (snapshot.dev_session) return devOverview(snapshot);
    const run = snapshot.run, terminal = isTerminal(snapshot);
    const pending = actionableRequests(snapshot)[0];
    const latest = [...snapshot.attempts].sort((a,b) => b.index-a.index)[0];
    const liveAttempt = run.status === 'running' && snapshot.station.camera_attempt_id &&
      !snapshot.attempts.some(a => a.attempt_id === snapshot.station.camera_attempt_id);
    const liveIndex = Number(snapshot.station.camera_attempt_id?.split(':').at(-1));
    const index = latest?.status === 'running' ? latest.index + 1 : liveAttempt
      ? Number.isInteger(liveIndex) && liveIndex >= 0 ? liveIndex + 1 : snapshot.attempts.length + 1 : snapshot.attempts.length;
    const maximum = launches.find(item => item.run_id === run.run_id)?.locked?.max_attempts;
    const native = snapshot.eval?.native_success;
    const failure = latest?.attempt_id && executionFailure(Object.values(snapshot.traces).find(trace => trace?.attempt_id === latest.attempt_id));
    const failureSummary = failure?.message ? String(failure.message).split('\n')[0].slice(0, 160) : '';
    const stop = stopText(snapshot);
    const timeout = timedOutRequest(snapshot);
    let phase, title;
    if (terminal) {
      phase = run.status === 'cancelled' ? 'cancelled' : native === true ? 'success' : 'ended';
      title = `Run ended · ${run.status === 'cancelled' ? 'Cancelled' : native === true ? 'Task successful' : native === false ? 'Task unsuccessful' : 'Native outcome needs verification'}`;
    } else if (snapshot.station.interrupt) { phase = 'stopping'; title = stop; }
    else if (pending) { phase = 'waiting'; title = 'Awaiting your reply'; }
    else if (timeout?.state === 'pending' || timeout?.state === 'fallback') { phase = 'timeout'; title = 'Reply timed out · awaiting runtime handling'; }
    else if (latest?.status === 'running' || liveAttempt) { phase = 'running'; title = 'Execution in progress'; }
    else { phase = 'preparing'; title = run.status === 'created' ? 'Launch request accepted' : 'Preparing the next execution'; }
    const humanReplies = Object.values(snapshot.responses || {}).filter(item => item.responder === 'human').length;
    const humanRequests = snapshot.requests.filter(item => item.mode === 'live_human_first').length;
    const participation = humanReplies ? `Human replies sent: ${humanReplies}. Adoption still requires subsequent evidence.`
      : humanRequests ? 'No human replies sent yet.' : 'The human reply stage has not started yet.';
    if (observedRunPhase?.runId !== run.run_id) runNotice.hidden = true;
    if ((observedRunPhase?.runId === run.run_id && observedRunPhase.phase !== phase && (terminal || pending)) ||
        (newlyLinkedRun === run.run_id && terminal)) showRunNotice(`${title}. ${pending ? 'Review the request and send a reply.' : participation}`);
    observedRunPhase = {runId:run.run_id, phase}; newlyLinkedRun = null;
    const shortages = (snapshot.work_items || []).filter(item => item.state === 'blocked');
    const exhausted = ['tokens', 'gpu_seconds', 'execution_seconds'].filter(key =>
      snapshot.resources[key]?.limit > 0 && snapshot.resources[key].remaining <= 0);
    const needed = pending ? 'yes' : 'no';
    const canInterrupt = run.status === 'running' && ['robocasa_sim', 'robosuite_sim', 'robocasa365_sim'].includes(run.execution_target) && !snapshot.station.interrupt;
    return `${DEBUG_VIEW ? `<section class="panel ab-run-overview" data-core-region="status" data-run-overview="${esc(run.run_id)}" data-phase="${phase}" aria-label="Task Status & Progress">
      <div class="ab-status-panel-heading" aria-hidden="true">Task Status & Progress</div>
      <div class="ab-status-head"><button type="button" class="ab-overview-drag" data-overview-drag hidden aria-label="Move floating task bar" title="Drag to move, or use arrow keys">⠿</button><div><span class="label">${esc(run.suite)} · Current task</span><h2>${esc(taskDisplayName(run))}</h2></div><div class="ab-status-controls"><button type="button" data-overview-open-sidebar>Tasks</button>${launchButton()}${moreButton()}<button id="ab-cancel-run" type="button" ${canInterrupt ? '' : 'disabled'}>Cancel run</button><button class="danger" id="ab-emergency-interrupt" type="button" ${canInterrupt ? '' : 'disabled'} title="Stop target: ${esc(displayRun(run))} (${esc(run.run_id)})">■ Stop ${esc(run.run_id.slice(-8))}</button><button type="button" class="ab-overview-toggle" data-overview-toggle aria-expanded="true" aria-controls="ab-overview-details">Collapse progress</button></div></div>
      <div class="ab-status-main"><div class="ab-action-needed" data-action-needed data-needed="${needed}" role="status" data-connected-needed="${needed}" data-connected-text="${pending ? '⚠ Action required · review the current request' : '✓ No action required'}">${pending ? '⚠ Action required · review the current request' : '✓ No action required'}</div><div class="ab-phase-copy"><strong>${esc(title)}</strong><span data-attempt-count>Submission ${index || '—'}${maximum ? ` / ${maximum}` : ''}</span></div>${pending ? `<button class="ab-button-primary" type="button" data-answer-current="${esc(pending.request_id)}">Review request & reply</button>` : ''}</div>
      <div id="ab-overview-details" data-overview-details>${taskFlow(snapshot)}<div class="ab-status-meta"><span>${run.execution_target === 'simulation' || run.execution_target?.endsWith('_sim') ? 'Simulator' : 'Real robot'}</span><span>${run.assistance_mode === 'live_human_first' ? 'Human-first assistance' : 'Automatic Advisor assistance'}</span><span data-assistance-balance>Assistance remaining <b>${esc(number(snapshot.resources.assistance?.remaining))}</b> · Reserved ${esc(number(snapshot.resources.assistance?.reserved))}</span><span data-human-stage data-phase="${pending ? 'active' : humanReplies ? 'done' : terminal ? 'skipped' : 'upcoming'}">${esc(participation)}</span></div></div>
      <div class="ab-status-alerts">${stop ? `<p data-stop-state role="status">${esc(stop)}</p>` : ''}${terminal ? `<p data-run-stop-reason>Stop reason: ${esc(shortStopReason(snapshot))}</p>` : ''}${timeout ? `<p data-timeout-warning>${terminal ? 'Reply deadline passed · this run has ended. Replies are closed.' : timeout.state === 'pending' ? 'Reply timed out · awaiting runtime handling. This request no longer accepts replies.' : 'Reply deadline passed · the human reply window is closed. See request history for runtime handling.'}</p>` : ''}${pending ? `<p data-status-countdown>${esc(countdown(pending))}</p>` : ''}<p data-picture-warning hidden></p>${terminal && failureSummary ? `<p data-overview-extra>${failure.error_type === 'TaskOutcomeFailure' ? 'Submission result' : 'Execution error'}: ${esc(failureSummary)} · See execution details for the full error</p>` : ''}${snapshot.resources.assistance?.limit === 0 ? '<p>Assistance budget is 0; this run will not request help.</p>' : ''}${shortages.length || exhausted.length ? `<p data-resource-warning>Insufficient resources: ${esc([...shortages.map(item => `${label(item.resource)} requires ${number(item.required)}, remaining ${number(item.remaining)}`), ...exhausted.map(label)].join(' · '))} · See Resources</p>` : ''}</div>
    </section>` : operatorOverview(snapshot)}`;
  }

  const overviewUI={runId:null,floating:false,expanded:false,homeExpanded:true,homeHeight:0,position:null,drag:null,frame:null};
  function placeOverview(card) {
    if (!DEBUG_VIEW) return;
    if(!overviewUI.floating)return;
    const bounds=card.getBoundingClientRect(),margin=12;
    const form=view.querySelector('.ab-response-form')?.getBoundingClientRect();
    // Keep the default float away from reply controls while the form is visible.
    const replying=form&&form.bottom>0&&form.top<innerHeight;
    const position=overviewUI.position||{x:innerWidth-bounds.width-margin,y:replying?margin:innerHeight-bounds.height-margin};
    const x=Math.max(margin,Math.min(position.x,innerWidth-bounds.width-margin));
    const y=Math.max(margin,Math.min(position.y,innerHeight-bounds.height-margin));
    card.style.left=`${x}px`;card.style.top=`${y}px`;
  }
  function updateOverview() {
    if (!DEBUG_VIEW) return;
    overviewUI.frame=null;
    const card=view.querySelector('[data-run-overview]');
    const spacer=view.querySelector('[data-overview-spacer]');
    if(!card||!spacer)return;
    if(!overviewUI.floating)overviewUI.homeHeight=card.offsetHeight;
    // Use the card's own position; keep an active float until its header returns.
    // This also preserves a dragged float when responsive settings grow on resize.
    const homeBounds=(spacer.hidden?card:spacer).getBoundingClientRect();
    const floating=overviewUI.floating?homeBounds.top<8:homeBounds.bottom<8;
    if(floating!==overviewUI.floating) {
      overviewUI.floating=floating;overviewUI.expanded=false;
    }
    const expanded=floating?overviewUI.expanded:overviewUI.homeExpanded;
    card.dataset.floating=String(floating);card.dataset.expanded=String(expanded);
    spacer.hidden=!floating;spacer.style.height=`${overviewUI.homeHeight}px`;
    const toggle=card.querySelector('[data-overview-toggle]');
    toggle.setAttribute('aria-expanded',String(expanded));
    toggle.textContent=expanded?'Collapse progress':'Expand progress';
    card.querySelector('[data-overview-drag]').hidden=!floating;
    if(floating)placeOverview(card);
    else {card.style.left='';card.style.top='';}
    positionRunNotice();
    requestAnimationFrame(drawGraphs);
  }
  function scheduleOverview() {
    if(overviewUI.frame==null)overviewUI.frame=requestAnimationFrame(updateOverview);
  }
  window.addEventListener('scroll',scheduleOverview,{passive:true});
  window.addEventListener('resize',scheduleOverview,{passive:true});
  function bindOverview(snapshot) {
    if (!DEBUG_VIEW) return;
    const card=view.querySelector('[data-run-overview]');if(!card)return;
    if(overviewUI.runId!==snapshot.run.run_id) {
      overviewUI.runId=snapshot.run.run_id;overviewUI.expanded=false;
      overviewUI.homeExpanded=stored(`attention.overview-expanded:${overviewUI.runId}`)!=='false';
    }
    const spacer=document.createElement('div');
    spacer.dataset.overviewSpacer='';spacer.hidden=true;spacer.setAttribute('aria-hidden','true');
    card.before(spacer);
    // Measure its normal-flow height before it becomes a compact floating card.
    card.dataset.expanded=String(overviewUI.homeExpanded);
    overviewUI.homeHeight=card.offsetHeight;
    card.querySelector('[data-overview-toggle]').addEventListener('click',()=>{
      if(overviewUI.floating)overviewUI.expanded=!overviewUI.expanded;
      else {
        overviewUI.homeExpanded=!overviewUI.homeExpanded;
        stored(`attention.overview-expanded:${overviewUI.runId}`,String(overviewUI.homeExpanded));
        card.dataset.expanded=String(overviewUI.homeExpanded);overviewUI.homeHeight=card.offsetHeight;
      }
      updateOverview();
    });
    const handle=card.querySelector('[data-overview-drag]');
    handle.addEventListener('pointerdown',event=>{
      if(event.button!==0||!overviewUI.floating)return;
      event.preventDefault();handle.focus({preventScroll:true});
      handle.setPointerCapture(event.pointerId);
      const rect=card.getBoundingClientRect();
      overviewUI.drag={pointer:event.pointerId,offsetX:event.clientX-rect.left,offsetY:event.clientY-rect.top};
      card.dataset.dragging='true';
    });
    handle.addEventListener('keydown',event=>{
      if(!overviewUI.floating||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key))return;
      event.preventDefault();
      const rect=card.getBoundingClientRect(),step=event.shiftKey?40:12;
      overviewUI.position={x:rect.left+({ArrowLeft:-step,ArrowRight:step}[event.key]||0),y:rect.top+({ArrowUp:-step,ArrowDown:step}[event.key]||0)};
      placeOverview(card);
    });
    updateOverview();
  }
  window.addEventListener('pointermove',event=>{
    const drag=overviewUI.drag;if(!drag||event.pointerId!==drag.pointer)return;
    overviewUI.position={x:event.clientX-drag.offsetX,y:event.clientY-drag.offsetY};
    const card=view.querySelector('[data-run-overview]');if(card)placeOverview(card);
  });
  function finishOverviewDrag() {
    overviewUI.drag=null;
    view.querySelector('[data-run-overview]')?.removeAttribute('data-dragging');
  }
  window.addEventListener('pointerup',finishOverviewDrag);
  window.addEventListener('pointercancel',finishOverviewDrag);

  function handStatusContent(control,history) {
    const phase=({pickup:'Pickup',handoff:'Handoff',placement:'Placement'})[control?.task_phase]||'Not recorded';
    return `${['left','right'].map(side=>{const arm=control?.arms?.[side], grip=control?.grippers?.[side];return `<article data-arm="${side}"><b>${side[0].toUpperCase()+side.slice(1)} hand</b><p>${arm?.action_label?esc(arm.action_label):arm?arm.active?'Executing':arm.grasped||arm.holding?'Holding':'Idle':'State unavailable'} · ${arm?.action_id?esc(arm.action_id):'No active action recorded'}</p><small>grasped: ${arm?String(arm.grasped):'unavailable'} · holding: ${arm?String(arm.holding):'unavailable'} · ownership: ${esc(control?.ownership??'none')}</small><br><small>${grip?`Gripper ${Number(grip.driver_position_m).toFixed(4)} m · ${arm?.grasped?'Target contact confirmed':arm?.holding?'Physical hold verified · intermittent contact sample':'No bilateral target contact'}`:'Gripper state unavailable'}</small></article>`;}).join('')}<p data-cooperation-phase>Task phase: ${esc(phase)} · Handoff phase: ${esc(control?.handoff?.phase||'Not recorded')} · Physical step ${esc(control?.step??'Not recorded')}${history?' · Replay sample':''}</p>`;
  }
  function handReplayRows(snapshot,trace) {
    if(trace?.recording?.control_samples)return trace.recording.control_samples;
    const binding=trace?.recording?.control_recording;
    if(!binding)return null;
    const key=JSON.stringify([snapshot.run.run_id,trace.attempt_id,binding.url,binding.sha256]);
    let cached=handReplayCache.get(key);
    if(!cached){
      cached={rows:null};handReplayCache.set(key,cached);
      fetch(binding.url).then(async response=>{
        if(!response.ok)throw new Error('Hand replay unavailable');
        const value=await response.json();
        if(value.schema!=='attentionbench.bimanual-control-recording.v1'||value.run_id!==snapshot.run.run_id||value.attempt_id!==trace.attempt_id||!Array.isArray(value.samples)||!value.samples.length||value.samples.length>5000)throw new Error('Hand replay identity mismatch');
        let last=-1;
        for(const row of value.samples){if(!Number.isFinite(row.video_seconds)||row.video_seconds<=last||!Number.isInteger(row.control?.step)||!Number.isInteger(row.control?.epoch))throw new Error('Invalid hand replay clock');last=row.video_seconds;}
        cached.rows=value.samples;
        if(currentSnapshot?.run.run_id===snapshot.run.run_id&&stored(`attention.history:${snapshot.run.run_id}`)===trace.attempt_id)updateReplayArms(currentSnapshot,view.querySelector('video[data-history-replay]'));
      }).catch(error=>{cached.error=error.message;});
    }
    return cached.rows;
  }
  function updateReplayArms(snapshot,video) {
    if(snapshot?.run.robot?.execution_arm!=='both'||!video)return;
    const id=stored(`attention.history:${snapshot.run.run_id}`),trace=Object.values(snapshot.traces).find(t=>t.attempt_id===id);
    const rows=handReplayRows(snapshot,trace),panel=view.querySelector('[data-arm-status]');
    if(!panel)return;
    const sample=rows?.findLast(row=>row.video_seconds<=video.currentTime);
    panel.innerHTML=handStatusContent(sample?.control,true);
  }
  function armStatus(snapshot) {
    if (snapshot.dev_session && !snapshot.station?.arm_control) return '';
    if(snapshot.run.robot?.execution_arm!=='both')return '';
    const id=stored(`attention.history:${snapshot.run.run_id}`),historical=snapshot.attempts.some(a=>a.attempt_id===id);
    const trace=historical?Object.values(snapshot.traces).find(t=>t.attempt_id===id):null;
    const control=historical?handReplayRows(snapshot,trace)?.[0]?.control:snapshot.station?.arm_control;
    return `<div class="ab-arm-status" data-arm-status>${handStatusContent(control,historical)}</div>`;
  }

  // Values shared by the visible limits and the independent Dev v2 ledger.
  function codexQuotaText(quota) {
    if(quota?.reason==='quota_unreadable_after_probe'||quota?.error==='quota_unreadable_after_probe')
      return {text:'Quota reading unavailable: after the weekly reset, the last run’s minimal Codex probe still could not read the weekly quota. (quota_unreadable_after_probe)',low:false};
    const used=quota?.used_percent;
    if(quota?.reason==='quota_reading_unavailable_after_reset'||(quota?.window_minutes===10080&&Number(quota.resets_at)<=Date.now()/1000))
      return {text:'Quota reading unavailable after the weekly reset. A new run will make one minimal Codex probe, charged to that run, before checking its quota limits. If the reading is still unavailable, it stops for review.',low:false};
    if(typeof used!=='number'||!Number.isFinite(used)||used<0||used>100)return {text:'Quota unavailable',low:false};
    const date=new Date(Number(quota.resets_at)*1000);
    const reset=Number.isFinite(date.getTime())&&quota.resets_at!=null
      ? ` · resets ${date.toLocaleDateString('en-US',{weekday:'short'})} ${date.getDate()} ${date.toLocaleDateString('en-US',{month:'short'})}` : '';
    const low=used>=70;
    return {text:`Codex quota: ${Math.round(used)}% of ${quota.window_minutes===10080?'this week':'this window'} used${reset}${low?' · Running low this week':''}`,low};
  }
  // New run makes Agent runs only, which need the modern dev tier; on any other server it says why instead of starting.
  function agentOptionGate({channel,tier}) {
    return channel!=='dev_v2'||tier!=='dev'?'Agent runs need the modern dev tier. This server cannot start one.':'';
  }
  // Remote opens what a newcomer came for: their own live run, else the run on the robot now, else the lobby.
  // Someone else's finished run is history, never the first page.
  function remoteLanding(devs) {
    // 11-20 (user): no gallery; the Run page always opens a run. Own live run, any live run, own latest, latest.
    const ready=devs.filter(d=>resolvedTask(devNavigationRecord(d))&&d.lobby).sort((a,b)=>(b.lobby.started_at||0)-(a.lobby.started_at||0));
    const live=d=>['queued','running','waiting_human'].includes(d.lobby.state);
    return ready.find(d=>d.lobby.mine&&live(d))||ready.find(d=>['running','waiting_human'].includes(d.lobby.state))||ready.find(d=>d.lobby.mine)||ready[0]||null;
  }
  function devPolicyChoices(options) {
    return (options?.agent_policies?.policies||[]).map(p=>p.policy_id);
  }
  // 11-24 (user): New run is a playground. Two sliders, most autonomous on the left: who answers help, and when help
  // happens. Visitors see the help-based choices; admins (and local hubs) also see what only we run (AI only, Zero shot,
  // Demo first). A stop whose backend is not built is shown greyed out as Under construction. The gateway enforces the split.
  const POLICY_STOPS=[
    ['autonomous','The agent works alone from the start: no demonstration, no help.',{insider:true}],
    // 11-25: open again now that TruAres's demo-first-sample (the task's own RoboCasa demonstration) is on main (638dc96).
    ['demo_first','The agent watches one human demonstration of this task (video and keyframes) before it starts, then works alone.',{insider:true}],
    ['retry_k_then_ask','Each submission is scored in the simulator by the ground-truth checker. After 2 failed submissions in a row, the agent must ask for help.'],
    ['reactive_help','Each submission is scored in the simulator by the ground-truth checker. After every failed one, the agent must ask for help.'],
    ['agent_initiated_help','The agent decides when it is stuck and asks, after any practice or submission. It may also never ask.'],
    ['shared_help','Like Claude Code: you can step in at any moment, and the agent can ask whenever it wants.',{title:'You or the agent, anytime'}]];
  const POLICY_HELP=Object.fromEntries(POLICY_STOPS.map(([id,note])=>[id,note]));
  Object.assign(POLICY_HELP,{
    budget_matched_random_escalation:'A hint arrives at a failure picked at random in advance. A control for testing whether timing matters.',
    trace_aware_hint_only:'The system reads the run and sends a hint when Dev is stuck or repeats a failure.',
    full_trace_aware_attention_planner:'Like Trace aware Hint, but it checks saved Memory first, so a known problem may need no new hint.'});
  const HELP_MODES=[
    ['ai','AI only','The AI advisor answers every help request right away. Nobody needs to watch.',{insider:true}],
    ['human_first','You first, then AI','Help comes to you first. No reply within 2 minutes and the AI advisor answers.'],
    ['human_only','Only you','Help comes only to you, and the robot waits for your reply, however long it takes, like Claude Code waits for you. Skip to let it go on without a hint.']];
  const insiderView=()=>root.dataset.remote!=='1'||!!window.Lobby?.manager?.();
  // One slider: radios on a track (keyboard and forms as usual), a thumb that slides to the chosen stop. Drag snaps to the
  // nearest open stop; a click slides there quickly. bindSliders() wires every [data-slider] in a form.
  function stopSlider({label,ends,name,stops,attrs=''}){
    return `<div class="ab-slider" data-slider style="--n:${stops.length}"><div class="ab-slider-head"><b>${esc(label)}</b><span aria-hidden="true">${esc(ends[0])}<i></i>${esc(ends[1])}</span></div>
      <div class="ab-slider-track" data-slider-track role="radiogroup" aria-label="${esc(label)}"><span class="ab-slider-rail" aria-hidden="true"></span><span class="ab-slider-fill" aria-hidden="true"></span><span class="ab-slider-thumb" data-slider-thumb aria-hidden="true"></span>
      ${stops.map((st,i)=>`<label class="ab-slider-stop${st.soon?' is-soon':''}" style="--i:${i}" data-note="${esc(st.note)}"><input type="radio" name="${esc(name)}" value="${esc(st.value)}"${st.soon?' disabled':''}${st.checked?' checked':''} ${attrs}><span class="ab-slider-dot" aria-hidden="true"></span><b>${esc(st.title)}</b>${st.badge?`<span class="ab-tr-pol ab-slider-badge" data-pol="${esc(st.badge.tone)}" aria-hidden="true">${esc(st.badge.text)}</span>`:''}${st.soon?'<em>Under construction</em>':''}</label>`).join('')}</div>
      <p class="ab-slider-explain" data-slider-explain aria-live="polite"></p></div>`;
  }
  function placeSliders(scope){
    scope.querySelectorAll('[data-slider]').forEach(slider=>{
      const radios=[...slider.querySelectorAll('input[type=radio]')],i=radios.findIndex(r=>r.checked);
      slider.style.setProperty('--at',String(Math.max(i,0)));slider.classList.toggle('is-empty',i<0);
      radios.forEach((r,k)=>r.closest('label').classList.toggle('is-passed',i>=0&&k<i));
      slider.querySelector('[data-slider-explain]').textContent=i<0?'':radios[i].closest('label').dataset.note||'';
    });
  }
  function bindSliders(form){
    form.querySelectorAll('[data-slider]').forEach(slider=>{
      const track=slider.querySelector('[data-slider-track]'),radios=()=>[...slider.querySelectorAll('input[type=radio]')];
      let drag=null,suppress=false;
      const nearest=x=>{const box=track.getBoundingClientRect(),n=radios().length,raw=Math.round((x-box.left)/box.width*n-.5);
        const open=radios().map((r,k)=>r.disabled?null:k).filter(k=>k!==null);
        return open.reduce((a,b)=>Math.abs(b-raw)<Math.abs(a-raw)?b:a,open[0]);};
      const choose=k=>{const r=radios()[k];if(!r||r.disabled)return;if(!r.checked){r.checked=true;r.dispatchEvent(new Event('change',{bubbles:true}));}placeSliders(slider.parentElement);};
      track.addEventListener('pointerdown',event=>{if(event.button!==0)return;suppress=false;drag={x:event.clientX,moved:false};track.setPointerCapture(event.pointerId);});
      track.addEventListener('pointermove',event=>{
        if(!drag)return;if(Math.abs(event.clientX-drag.x)>4)drag.moved=true;if(!drag.moved)return;
        const box=track.getBoundingClientRect(),n=radios().length,f=Math.min(Math.max((event.clientX-box.left)/box.width*n-.5,0),n-1);
        slider.classList.add('is-dragging');slider.style.setProperty('--at',f.toFixed(3));
        radios().forEach((r,k)=>r.closest('label').classList.toggle('is-near',k===nearest(event.clientX)));
      });
      const end=event=>{
        if(!drag)return;const moved=drag.moved;drag=null;slider.classList.remove('is-dragging');
        radios().forEach(r=>r.closest('label').classList.remove('is-near'));
        // The track holds the pointer, so the label under it never gets the click: a press without a drag picks the stop too.
        suppress=true;choose(nearest(event.clientX));
      };
      track.addEventListener('pointerup',end);track.addEventListener('pointercancel',end);
      // The pointer already chose; the click that follows (if any) is dropped. Keyboard and label clicks without a pointer still work.
      track.addEventListener('click',event=>{if(suppress){suppress=false;event.preventDefault();event.stopPropagation();}},true);
      slider.addEventListener('change',()=>placeSliders(slider.parentElement));
    });
    placeSliders(form);
  }
  // 11-24 (user): Sign in with OpenRouter on the Models step. A pop-up goes to OpenRouter (OAuth PKCE); its callback page
  // on this site hands the code back over a BroadcastChannel; the gateway trades code + verifier for the person's key
  // and saves it as their key "openrouter". The verifier stays in this page's memory; the key never comes to the page.
  function bindOpenRouter(form,keys){
    const roles=form.querySelector('[data-keys-roles]');if(!roles||form.querySelector('[data-openrouter]'))return;
    roles.insertAdjacentHTML('beforebegin',`<div class="ab-openrouter" data-openrouter><div><b>Use your own OpenRouter account</b><small>Claude, GPT, Gemini and many more with one sign-in. Your runs are billed to your OpenRouter credits; the key is kept for 24 hours.</small></div><button type="button" class="ab-button-quiet" data-openrouter-signin>Sign in with OpenRouter</button><small class="ab-openrouter-status" data-openrouter-status role="status" aria-live="polite"></small></div>`);
    const box=form.querySelector('[data-openrouter]'),button=box.querySelector('button'),say=(text,bad)=>{const el=box.querySelector('[data-openrouter-status]');el.textContent=text;el.classList.toggle('is-bad',!!bad);};
    const b64=bytes=>btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
    let pending=null;
    button.addEventListener('click',async()=>{
      // Open the window inside the click so pop-up blockers allow it; its address is set once the challenge is ready.
      const popup=window.open('about:blank','hail-openrouter','width=520,height=720');
      if(!popup){say('Allow pop-ups for this site, then retry.',true);return;}
      try{
        const verifier=b64(crypto.getRandomValues(new Uint8Array(48)));
        const challenge=b64(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier)));
        pending?.channel.close();
        const channel=new BroadcastChannel('hail-openrouter');pending={verifier,channel};
        channel.onmessage=async event=>{
          const code=event.data?.code;if(typeof code!=='string'||!pending||pending.channel!==channel)return;
          channel.close();const {verifier:v}=pending;pending=null;
          say('Saving your OpenRouter key…');button.disabled=true;
          try{
            const answer=await window.Lobby.send('/api/provider/openrouter',{code,code_verifier:v});
            if(!answer.ok)throw new Error((typeof answer.value?.error==='string'?answer.value.error:answer.value?.error?.message)||'OpenRouter sign-in failed. Retry.');
            say('Signed in. Choose “openrouter” as the Source for any agent below.');
            button.textContent='Sign in again';
            await keys.refresh?.();
          }catch(error){say(error.message,true);}
          finally{button.disabled=false;}
        };
        popup.location.href=`https://openrouter.ai/auth?callback_url=${encodeURIComponent(location.origin+'/ui/openrouter-done')}&code_challenge=${challenge}&code_challenge_method=S256`;
        say('Finish signing in in the OpenRouter window.');
      }catch(error){popup.close();say('This browser cannot sign in here (it needs a secure page).',true);}
    });
  }
  // The select stays the form's value; the slider stops only show and set it.
  function policyPicker(ids) {
    const insider=insiderView();
    const line=POLICY_STOPS.filter(([id,,o={}])=>(o.soon||ids.includes(id))&&(insider||!o.insider)).map(([id,note,o={}])=>({value:id,title:o.title||policyTitle(id),note:o.soon?`Under construction. ${note}`:note,soon:o.soon,
      // 11-24 (user): the same badge the run list shows for this policy.
      badge:typeof POLICY_TONE==='object'&&typeof policyShort==='function'?{tone:POLICY_TONE[id]||'other',text:policyShort(id)}:null}));
    const other=root.dataset.remote==='1'?[]:ids.filter(id=>!POLICY_STOPS.some(([k])=>k===id));
    const offered=ids.filter(id=>line.some(st=>st.value===id)||other.includes(id));
    const modes=HELP_MODES.filter(([,,,o={}])=>insider||!o.insider).map(([value,title,note])=>({value,title,note,checked:value==='human_first'}));
    return `<fieldset class="ab-launch-field wide ab-policy-field"><select name="v2_policy" aria-label="When help happens" hidden>${offered.map(id=>`<option value="${esc(id)}">${esc(policyTitle(id))}</option>`).join('')}</select>
      ${stopSlider({label:'Who answers help',ends:['AI answers','You answer'],name:'help_mode',stops:modes})}
      ${stopSlider({label:'When help happens',ends:['More autonomous','More help'],name:'v2_policy_card',stops:line,attrs:'data-policy-card'})}
      ${other.length?`<div class="ab-policy-other"><small>Other (the system steps in)</small>${other.map(id=>`<label class="ab-policy-stop"><input type="radio" name="v2_policy_card" value="${esc(id)}" data-policy-card><span class="ab-policy-dot" aria-hidden="true"></span><b>${esc(policyTitle(id))}</b></label>`).join('')}</div>`:''}</fieldset>`;
  }
  function syncHelpMode(form,from) {
    const pick=form.querySelector('[name="help_mode"]:checked')?.value,mode=form.v2_mode;
    if(!pick||!mode)return;
    // 11-24 (user): no Session type field; it follows who answers help. AI only is a frozen comparison (nobody steps
    // in); a person answering makes the run interactive (left out of comparisons). A fixed (disabled) mode stays.
    const set=value=>{if(!mode.disabled&&mode.value!==value&&[...mode.options].some(o=>o.value===value)){mode.value=value;mode.dispatchEvent(new Event('change',{bubbles:true}));}};
    if(from==='help')set(pick==='ai'?'experiment':'interactive');
    else if(mode.value!=='interactive'&&pick!=='ai'){const ai=form.querySelector('[name="help_mode"][value="ai"]');if(ai)ai.checked=true;else set('interactive');}
    placeSliders(form);
  }
  function syncPolicyCards(form) {
    form.querySelectorAll('[data-policy-card]').forEach(input=>{input.checked=input.value===form.v2_policy.value;});
    placeSliders(form);
  }
  // The Agent envelope: versions 1-10 and 20 minutes to 6 hours. A run may lower both; the server refuses anything larger.
  const AGENT_DEFAULT_VERSIONS=10,AGENT_DEFAULT_WALL=21600,AGENT_MIN_WALL=1200;
  // What New run shows and checks. Remote replaces it with the shared host's limits (Lobby.newRunLimits).
  const AGENT_LIMITS={versions:AGENT_DEFAULT_VERSIONS,wall:AGENT_DEFAULT_WALL,help:5,maxHelp:20,versionsRange:'1–10 · default 10',wallRange:'20 minutes–6 hours · default 6',
    note:'Official Agent budget: 10 versions · 6 hours. Lower either one to test cheaply; the run is then marked as a reduced budget.'};
  const hoursText=seconds=>{if(seconds<3600)return `${Math.round(seconds/60)} minutes`;const hours=seconds/3600;return `${hours} hour${hours===1?'':'s'}`;};
  // The line under the 03 heading. It describes whoever pays: the lab quota only exists for Lab models, and the limits it
  // used to quote live in 05, so an own key never shows a quota stop.
  function agentReasonText(mode,{versions,wall,stop,source}) {
    if(mode==='all')return 'Billed to your own key; the lab quota does not apply. Limits are set in 05. Native success ends the run.';
    if(mode==='different')return 'Each agent is billed to the source chosen in Agent models below. Limits are set in 05. Native success ends the run.';
    const v=Math.min(10,Math.max(1,Number(versions)||10)),seconds=Math.min(21600,Math.max(AGENT_MIN_WALL,Number(wall)||21600));
    return `${v} formal versions · executions and read-only probes: no limit · ${hoursText(seconds)}${source==='codex'?` · stops at ${Number(stop)||90}% quota`:''}. Eval uses Dev's model; native success ends the run.`;
  }
  function agentBudgetCheck(versions,wallSeconds,limits=AGENT_LIMITS) {
    const v=Number(versions),w=Number(wallSeconds),errors={};
    if(!Number.isInteger(v)||v<1)errors.versions='Enter 1 to 10 versions.';
    else if(v>limits.versions)errors.versions=`Largest allowed: ${limits.versions} versions. A bigger budget needs separate approval.`;
    if(!Number.isInteger(w)||w<AGENT_MIN_WALL)errors.wall='Shortest allowed: 20 minutes (1200 seconds).';
    else if(w>limits.wall)errors.wall=`Longest allowed: ${hoursText(limits.wall)} (${limits.wall} seconds). A longer run needs separate approval.`;
    // Remote: limits.versions is the largest allowed, limits.defaultVersions what a run gets when nothing is changed.
    const base=limits.defaultVersions??limits.versions;
    const valid=!Object.keys(errors).length,reduced=valid&&(v!==base||w<limits.wall);
    return {errors,valid,reduced,limits:reduced?{versions:v,wall_seconds:w}:null};
  }
  function agentLaunchSelection(selection,values={}) {
    const reason=agentOptionGate({channel:values.channel,tier:values.tier});
    if(reason)throw new Error(reason);
    return {...selection,dev_mode:'agent',model_source:'codex',budget_tier:'dev',
      // 11-29 (owner, paper III): Eval is Dev's model in its own context (the harness enforces it too).
      dev_model:values.devModel||'gpt-6.1-sol',eval_model:values.devModel||'gpt-6.1-sol',advisor_model:values.advisorModel||'gpt-6.1-sol',quota_stop_percent:90,
      wall_limit:21600,...(values.limits?{agent_limits:{versions:values.limits.versions,wall_seconds:values.limits.wall_seconds}}:{})};
  }
  function runConfigDefaultsFromSelection(selection) {
    const parcc=['dev','eval','advisor'].every(role=>{const desc=selection?.agent_provider?.roles?.[role];return desc?.credential==='lab'&&desc.provider==='parcc';});
    return {taskId:selection?.tasks?.[0],rulesProfile:selection?.rules_profile,armMotion:selection?.arm_motion||'short',
      seed:selection?.seeds?.[0],policy:selection?.policies?.length===1?selection.policies[0]:null,
      devModel:selection?.dev_model,evalModel:selection?.eval_model,advisorModel:selection?.advisor_model||selection?.advisor_proxy?.model||'gpt-6-astra',
      ...(selection?.agent_limits?{agentLimits:selection.agent_limits}:{}),
      mode:selection?.mode,modelSource:parcc?'parcc':'codex',help:selection?.help_budget,
      goalId:selection?.goal_key,nameSuffix:selection?.name_suffix};
  }
  function fixtureTaskKey(profile) {
    return profile.rules_profile?`${profile.task_id}@${profile.rules_profile}`:profile.task_id;
  }
  function fixtureRunMode(profile,mode) {
    const fixture=profile?.rules_profile==='r5-fixture-20261031';
    mode.disabled=fixture;
    if(fixture)mode.value='interactive';
  }
  // New run offers three Dev v2 tasks: Counter → Sink (its own seed list) and two fixture presets whose scene
  // seed is fixed (shown as "Seed N", not chosen). A preset whose seed is excluded for its task falls back to
  // the normal seed list. Other tasks stay registered; they just are not offered for a new run.
  const TASK_PRESETS={turn_on_microwave:101,pick_place_counter_to_cabinet:101};
  const NEW_RUN_TASKS=['pick_place_counter_to_sink',...Object.keys(TASK_PRESETS)];
  // Remote (11-10, user): one fixed seed per task, the one we trust most; visitors do not choose a seed.
  // Evidence, best first: real solved runs (Sink 102: 5 solved on 8769; Cabinet 101: 1 solved; Microwave 101:
  // pilot v13 native success), then the 10-29 screening data (objects reachable without moving the base,
  // smallest base shift), then the 11-10 teleport check (Stand mixer 101 fails it). Ties take the lowest seed.
  // The main UI keeps every seed. Details: docs/PLAN-run-page-order-20261110.md §16.
  const REMOTE_SEEDS={pick_place_counter_to_sink:[102],pick_place_counter_to_cabinet:[101],turn_on_microwave:[101],
    open_cabinet:[102],close_blender_lid:[101],open_drawer:[101],turn_off_stove:[102],open_stand_mixer_head:[102],
    coffee_setup_mug:[101],prepare_coffee:[104],kettle_boiling:[102],heat_kebab_sandwich:[103],
    categorize_condiments:[102],weigh_ingredients:[102],arrange_tea:[106]};
  function remoteSeeds(profile,available) {
    const wanted=root.dataset.remote==='1'?REMOTE_SEEDS[profile?.task_id]:null;
    return wanted?wanted.filter(seed=>available.includes(seed)):null;
  }
  // A copied run keeps its own task selectable, so an older task still opens without an error.
  // 11-10 (user): every R5 fixture task the server offers is a New run task (the server already leaves out
  // set-aside tasks such as OpenStandMixerHead); legacy Dev v2 records without the fixture rules stay hidden.
  // 11-25 (user: "seen, unseen is weird wording ... just with demo and without"): RoboCasa's "seen" tasks have demonstrations
  // in the training data. The picker's tabs are All, Bundles, Atomic, Composite; Composite lists with-demo then without-demo tasks.
  const FRANKA_FAMILIES={atomic_seen:'Atomic',composite_seen:'Composite · with demo',composite_unseen:'Composite · without demo'};
  const FAMILY_TAB={atomic_seen:['atomic','Atomic'],composite_seen:['composite','Composite'],composite_unseen:['composite','Composite']};
  const familyTab=f=>FAMILY_TAB[f]?.[0]||f;
  function randomSceneSeed(random=Math.random) {
    return 1+Math.floor(random()*9999);
  }
  function frankaProfiles(options) {
    const offered=options?.dev_v2?.franka, defaults=options?.dev_v2?.profiles?.find(p=>p.channel==='dev_v2')||{};
    return (offered?.tasks||[]).map(task=>({id:task.id,suite:'robocasa365',task_id:task.id,task_title:taskWords(task.env_name),
      robot:offered.robot,execution_arm:offered.execution_arm,seed:offered.seed,channel:'dev_v2',embodiment:'franka',enabled:true,
      attempt_wall_seconds:defaults.attempt_wall_seconds??options?.dev_v2?.default_cell_budget?.sdk_wall_seconds??600,
      sdk_call_limit:defaults.sdk_call_limit??options?.dev_v2?.default_cell_budget?.sdk_calls??400,
      family:task.group,family_label:FRANKA_FAMILIES[task.group]}));
  }
  function isFrankaSession(session) {
    return session?.locked?.config?.embodiment==='franka'||session?.execution_profile==='franka';
  }
  function newRunProfiles(profiles,source=null) {
    const keep=p=>p.embodiment==='franka'||p.channel!=='dev_v2'||NEW_RUN_TASKS.includes(p.task_id)||!!p.rules_profile||(source!==null&&fixtureTaskKey(p)===fixtureTaskKey(source));
    return profiles.filter(keep);
  }
  function presetSeed(profile) {
    const seed=profile?.rules_profile&&Object.prototype.hasOwnProperty.call(TASK_PRESETS,profile.task_id)?TASK_PRESETS[profile.task_id]:null;
    return seed!==null&&profile.seed_options?.some(row=>row.seed===seed&&row.enabled)?seed:null;
  }
  function fixtureTaskOptions(profiles) {
    const option=p=>`<option value="${esc(fixtureTaskKey(p))}">${esc(p.task_title||taskName(p.task_id))}${p.rules_profile&&p.held_out?' · held-out':''}</option>`;
    const unique=[...new Map(profiles.map(p=>[fixtureTaskKey(p),p])).values()];
    if(unique.some(p=>p.embodiment==='franka'))return Object.entries(FRANKA_FAMILIES).map(([family,label])=>`<optgroup label="${esc(label)}">${unique.filter(p=>p.family===family).map(option).join('')}</optgroup>`).join('');
    // Remote has no Presets heading: it offers seeds 101 and 102 for those tasks, so 'seed 101' would be wrong (c5abdce).
    const remote=typeof root!=='undefined'&&root.dataset?.remote==='1';  // tests load this function alone
    const presets=remote?[]:Object.keys(TASK_PRESETS).map(id=>unique.find(p=>p.task_id===id&&presetSeed(p)!==null)).filter(Boolean);
    const presetGroup=presets.length?`<optgroup label="Presets · seed ${esc([...new Set(presets.map(presetSeed))].join('/'))} · fixture rules (R5)">${presets.map(option).join('')}</optgroup>`:'';
    return unique.filter(p=>!p.rules_profile).map(option).join('')+presetGroup+['A','B','C','D'].map(family=>{
      const rows=unique.filter(p=>p.family===family&&!presets.includes(p));
      return rows.length?`<optgroup label="${esc(family+' · '+rows[0].family_label)} · fixture rules (R5)">${rows.map(option).join('')}</optgroup>`:'';
    }).join('');
  }
  // Task picker (11-10, user design A2): cards with the real start scene (object circled orange, target dashed
  // blue) and the real goal state, both from the side camera runs record. Pictures, marks and text come from
  // ui/tasks/manifest.json (scripts/attentionbench/task_picker_pictures.py). The Task select stays the form's
  // value; a card only sets it. A task or seed without pictures gets a text card, never a broken image.
  const TASK_FAMILY_ORDER=['A','B','C','D','atomic_seen','composite_seen','composite_unseen'];
  function seedListText(seeds) {
    const s=[...seeds].sort((a,b)=>a-b);
    if(s.length>3&&s.every((v,i)=>!i||v===s[i-1]+1))return `seeds ${s[0]}–${s[s.length-1]}`;
    return s.length?`seed${s.length>1?'s':''} ${s.join(', ')}`:'';
  }
  // options: [{value,label,group,seeds}] from the Task select; manifest: the picker manifest or null.
  function taskPickerCards(options,manifest) {
    const byTask=new Map((manifest?.tasks||[]).map(t=>[t.task_id,t]));
    return options.map(o=>{
      const id=o.value.split('@')[0],m=o.family&&manifest?.schema!=='attentionbench.task-picker.franka.v1'?null:byTask.get(id);
      const badges=[o.value.includes('@')?'R5 fixture rules':'',/held-out/.test(o.label)?'held-out':'',/^Presets/.test(o.group||'')?'preset':''].filter(Boolean);
      return {value:o.value,task_id:id,title:m?.title||o.label,family:o.family||m?.family||'',family_label:o.family_label||m?.family_label||manifest?.families?.[m?.family]||'',
        sentence:m?.sentence||[{text:o.label}],rule:m?.rule||'',note:m?.note||'',defect:m?.defect||'',badges,seeds:o.seeds||[],
        ...(manifest?.schema==='attentionbench.task-picker.franka.v1'?{embodiment:'franka'}:{}),
        pictures:new Map((m?.seeds||[]).filter(s=>s.pictures).map(s=>[s.seed,s])),missing:new Map((m?.seeds||[]).filter(s=>!s.pictures).map(s=>[s.seed,s.reason||'']))};
    });
  }
  // 11-25: the three 5-task bundles of the notes' plans/task-bundle-15.md. The run list's bundle leaderboards and
  // New run's bundle start both use this list.
  // 11-29: the bundles (= the paper's tiers) are defined once, in lite_model.js, for the Analysis page too.
  const TASK_BUNDLES=(typeof LiteModel!=='undefined'&&LiteModel.TASK_BUNDLES)||[
    {id:'easy',name:'Easy bundle',tasks:['pick_place_counter_to_stove','turn_on_electric_kettle','turn_off_stove','slide_dishwasher_rack','stack_bowls_cabinet']},
    {id:'medium',name:'Medium bundle',tasks:['open_drawer','open_cabinet','open_stand_mixer_head','coffee_setup_mug','searing_meat']},
    {id:'hard',name:'Hard bundle',tasks:['turn_on_sink_faucet','close_toaster_oven_door','scrub_cutting_board','load_dishwasher','separate_freezer_rack']}];
  // 11-25 (user): "new run button should have bundle start as well ... as the first option, since that is hopefully
  // where most people will land on". Franka New run lists the bundles first (All tab only, and only when the search
  // matches the bundle or one of its tasks); a bundle starts one run per task, one request each (the gateway takes one
  // task per run). Each run's request key is the dialog's key plus the task, so pressing again never starts a task twice.
  const BUNDLE_NOTE='Starts 5 runs, one per task, all with the help mode and model you choose next.';
  function taskPickerBundles(cards,tab,query) {
    if(tab&&tab!=='all'&&tab!=='bundles'&&!String(query||'').trim())return [];
    const byTask=new Map(cards.map(c=>[c.value,c]));
    const q=String(query||'').trim().toLowerCase().replaceAll('_',' ');
    return TASK_BUNDLES.filter(b=>b.tasks.every(t=>byTask.has(t)))
      .filter(b=>!q||b.name.toLowerCase().includes(q)||b.tasks.some(t=>taskPickerMatches(byTask.get(t),'all',query)));
  }
  function bundleListHtml(bundles,chosen) {
    if(!bundles.length)return '';
    return `<p class="tp-list-h">Bundles</p>${bundles.map(b=>`<button type="button" class="tp-item tp-bundle-item${b.id===chosen?' is-selected':''}" role="radio" aria-checked="${b.id===chosen}" data-task-bundle="${esc(b.id)}"><b class="tp-title">${esc(b.name)}</b><span class="tp-item-sub">${b.tasks.length} tasks</span></button>`).join('')}`;
  }
  // The preview keeps a task card's shape (a 16:9 picture area, then the text), so pointing from a bundle to a task
  // never changes the preview's height: the picture area holds the five tasks' start pictures.
  function bundlePreviewHtml(bundle,cards,seedOf=()=>null) {
    const byTask=new Map(cards.map(c=>[c.value,c]));
    const tiles=bundle.tasks.map(t=>{
      const c=byTask.get(t),shown=c?(c.pictures.get(seedOf(c))||c.pictures.get(7)||[...c.pictures.values()][0]):null;
      const name=c?.title||String(t).replace(/_/g,' ');
      return shown?.start?`<span class="tp-bundle-tile"><img src="./tasks/${esc(shown.start)}" alt="Start of ${esc(name)}" width="640" height="360" decoding="sync" data-tp-img></span>`:`<span class="tp-bundle-tile tp-bundle-tile-text">${esc(name)}</span>`;
    }).join('');
    const names=bundle.tasks.map(t=>`<li>${esc(byTask.get(t)?.title||String(t).replace(/_/g,' '))}</li>`).join('');
    return `<div class="tp-card tp-preview-card tp-bundle-card" data-task-preview-card="bundle:${esc(bundle.id)}"><span class="tp-pics"><span class="tp-pic tp-bundle-pics">${tiles}<span class="tp-bundle-tile tp-bundle-count">${bundle.tasks.length} tasks</span></span></span>`
      +`<span class="tp-body"><span class="tp-title-row"><b class="tp-title">${esc(bundle.name)}</b><span class="tp-selected">${bundle.tasks.length} runs</span></span><span class="tp-sentence">${BUNDLE_NOTE}</span><ol class="tp-bundle-tasks">${names}</ol></span></div>`;
  }
  // One request per task not started yet, in the bundle's order; the same selection except the task and the key.
  function bundleRunRequests(base,bundle,requestKey,done=new Map()) {
    return bundle.tasks.filter(t=>!done.has(t)).map(t=>({task:t,position:bundle.tasks.indexOf(t)+1,selection:{...base,tasks:[t],request_key:`${requestKey}-${t}`.slice(0,100)}}));
  }
  // Sends them one at a time; the first failure stops the rest (done keeps what started, for the next press).
  async function startBundleRuns(runs,{send,progress=()=>{},done}) {
    for(const run of runs){
      progress(run);
      done.set(run.task,await send(run.selection));
    }
    return done;
  }
  function taskPickerFamilies(cards) {
    const counts=new Map();
    for(const c of cards)if(c.family){const id=familyTab(c.family);counts.set(id,{label:FAMILY_TAB[c.family]?.[1]||c.family_label,n:(counts.get(id)?.n||0)+1});}
    return [...TASK_FAMILY_ORDER,'atomic','composite'].filter(f=>counts.has(f)).map(f=>({id:f,label:counts.get(f).label,n:counts.get(f).n}));
  }
  function taskPickerMatches(card,tab,query) {
    const q=String(query||'').trim().toLowerCase();
    // 11-25 (user): Franka has no All tab, so a search looks in every tab; without one, the tab's own tasks (Bundles: none).
    if(!q)return !tab||tab==='all'||familyTab(card.family)===tab;
    return [card.title,card.task_id,card.family_label,card.rule,...card.sentence.map(s=>s.text)].join(' ').toLowerCase().replaceAll('_',' ').includes(q.replaceAll('_',' '));
  }
  // 11-10 (user, design C): the start picture is zoomed onto the marks; it shows only orange circles (what to
  // take or touch) and one dashed blue target. A task with several steps lists them under the description;
  // pointing at a step shows only that step (its circle, arrow and goal outline), the rest fades.
  // Step words: {o0},{o1} = the description's orange words in order, {b0} = its blue word (same order as the marks).
  const TASK_STEPS={
    open_cabinet:['Open the left door','Open the right door'],
    prepare_coffee:['Put the {o0} under the {b0}','Press the {o1}'],
    kettle_boiling:['Put the {o0} on a free {b0}','Turn that burner’s {o1} on'],
    heat_kebab_sandwich:['Put the {o0} in the {b0}','Put the {o1} in the {b0}','Close the door','Set the timer'],
    categorize_condiments:['Put the {o0} next to its match','Put the {o1} next to its match'],
    weigh_ingredients:['Put the {o0} on the {b0}','Close the left door','Close the right door'],
    arrange_tea:['Put the {o0} on the {b0}','Put the {o1} on the {b0}','Close the left door','Close the right door'],
  };
  // `own`: a Franka card's step list from its manifest row (Franka ids overlap OpenArm's, so the table is not used).
  function taskSteps(taskId,sentence,marks,own=null,franka=false) {
    if(franka)return Array.isArray(own)&&marks&&marks.length>1&&own.length===marks.length?own.map(String):null;
    const t=TASK_STEPS[taskId];if(!t||!marks||marks.length<2||t.length!==marks.length)return null;
    const words=k=>(sentence||[]).filter(x=>x.mark===k).map(x=>x.text);const o=words('o'),b=words('b');
    return t.map(step=>step.replace(/\{([ob])(\d)\}/g,(_,k,i)=>(k==='o'?o:b)[Number(i)]||''));
  }
  // The part of the 960x540 picture to show: all marks with room around them, 16:9, kept clear of the DONE
  // inset (bottom right, ~36% x 42%). null = the whole picture.
  function taskCrop(marks) {
    const n=v=>Number(v)||0;let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;
    const add=(x,y)=>{x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y);};
    for(const m of marks||[]){
      if(m.circle){const c=m.circle;add(n(c.cx)-n(c.r),n(c.cy)-n(c.r));add(n(c.cx)+n(c.r),n(c.cy)+n(c.r));}
      for(const p of m.region?.points||[])add(n(p[0]),n(p[1]));
      if(m.arrow){add(n(m.arrow[0]),n(m.arrow[1]));add(n(m.arrow[2]),n(m.arrow[3]));}
    }
    if(!isFinite(x0))return null;
    const pad=56,bx0=x0-pad,by0=y0-pad,bx1=x1+pad,by1=y1+pad;
    const clear=(x,y,w,h)=>bx1<=x+w*.62||by1<=y+h*.56;  // the marks end left of, or above, the inset
    for(let w=Math.max(540,bx1-bx0,(by1-by0)*16/9);w<900;w*=1.08){
      const h=w*9/16,clamp=(v,hi)=>Math.max(0,Math.min(hi,v));
      for(const [x,y] of [[(bx0+bx1-w)/2,(by0+by1-h)/2],[bx0,by0],[bx0,(by0+by1-h)/2],[(bx0+bx1-w)/2,by0]]){
        const cx=clamp(x,960-w),cy=clamp(y,540-h);
        if(bx0>=cx-1&&by0>=cy-1&&bx1<=cx+w+1&&by1<=cy+h+1&&clear(cx,cy,w,h))return {x:cx,y:cy,w,h};
      }
    }
    return null;
  }
  function taskMarksSvg(marks,uid) {
    const n=v=>Number(v)||0,arrowId=`tp-arrow-${uid}`,list=marks||[];
    const poly=pts=>pts.map(p=>`${n(p[0])},${n(p[1])}`).join(' ');
    // One dashed blue target: the goal region when one thing moves, else the box around all move goals.
    const goals=list.filter(m=>m.kind==='move'&&m.region?.points?.length>2);
    let target='';
    if(goals.length===1)target=`<polygon class="tp-mark-target" points="${poly(goals[0].region.points)}"/>`;
    else if(goals.length>1){
      const xs=goals.flatMap(m=>m.region.points.map(p=>n(p[0]))),ys=goals.flatMap(m=>m.region.points.map(p=>n(p[1])));
      const x=Math.min(...xs)-8,y=Math.min(...ys)-8;target=`<rect class="tp-mark-target" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${(Math.max(...xs)-x+8).toFixed(1)}" height="${(Math.max(...ys)-y+8).toFixed(1)}" rx="8"/>`;
    } else if(list.length===1&&list[0].region?.points?.length>2)target=`<polygon class="tp-mark-target" points="${poly(list[0].region.points)}"/>`;
    const groups=list.map((m,i)=>{
      const parts=[];
      if(m.region?.points?.length>2)parts.push(`<polygon class="tp-mark-region tp-step-only" points="${poly(m.region.points)}"/>`);
      const c=m.circle;
      if(c&&m.arrow){
        const [x1,y1,x2,y2]=m.arrow.map(n),dx=x2-x1,dy=y2-y1,len=Math.hypot(dx,dy)||1;
        if(len>n(c.r)+12){
          const sx=x1+dx/len*(n(c.r)+4),sy=y1+dy/len*(n(c.r)+4),ex=x2-dx/len*10,ey=y2-dy/len*10;
          parts.push(`<path class="tp-mark-arrow tp-step-only" d="M${sx.toFixed(1)} ${sy.toFixed(1)}L${ex.toFixed(1)} ${ey.toFixed(1)}" marker-end="url(#${arrowId})"/>`);
        }
      }
      if(c)parts.push(`<circle class="tp-mark-object" cx="${n(c.cx)}" cy="${n(c.cy)}" r="${n(c.r)}"/>`);
      return `<g class="tp-m" data-tp-mark="${i+1}">${parts.join('')}</g>`;
    }).join('');
    return `<svg class="tp-marks" viewBox="0 0 960 540" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false"><defs><marker id="${arrowId}" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="4" markerHeight="4" orient="auto"><path d="M0 0L10 5L0 10z"/></marker></defs>${target}${groups}</svg>`;
  }
  function taskSentenceHtml(segments) {
    return (segments||[]).map(s=>s.mark==='o'?`<b class="tp-o">${esc(s.text)}</b>`:s.mark==='b'?`<b class="tp-b">${esc(s.text)}</b>`:esc(s.text)).join('');
  }
  // One card. seed: the seed whose pictures to show (the form's seed for the selected card).
  // 11-10 (user): only the description under the title; counts, seeds, the done rule and known gaps are not shown.
  function taskCardHtml(card,{selected=false,seed=null,picturesOnly=false}={}) {
    const franka=card.embodiment==='franka';
    const shown=card.pictures.get(seed)||(franka?card.pictures.get(7):null)||null;
    // 11-23 (user): no "Example scene…" / "Example goal state…" lines on Franka cards; they stay as the pictures' alt text.
    const crop=shown?taskCrop(shown.marks):null;
    const zoom=crop?` style="transform:scale(${(960/crop.w).toFixed(4)}) translate(${(-crop.x/9.6).toFixed(3)}%,${(-crop.y/5.4).toFixed(3)}%)"`:'';
    const pic=(file,alt,tag,marks)=>`<span class="tp-pic"><span class="tp-zoom"${marks?zoom:''}><img src="./tasks/${esc(file)}" alt="${esc(alt)}"${tag==='START'&&file?.startsWith('franka/')?` title="${esc(alt)}"`:''} width="640" height="360" decoding="sync" data-tp-img>${marks||''}</span><span class="tp-tag${tag==='DONE'?' tp-tag-done':''}">${tag}</span></span>`;
    const steps=shown?taskSteps(card.task_id,shown.sentence||card.sentence,shown.marks,shown.step_texts,franka):null;
    const why=card.missing.has(seed)?card.missing.get(seed):'';
    const none=tag=>`<span class="tp-pic tp-nopic"><span>${tag==='START'?`No picture${seed!=null?` for seed ${esc(seed)}`:''}${why?`: ${esc(why)}`:''}`:'Goal picture not available'}</span><span class="tp-tag${tag==='DONE'?' tp-tag-done':''}">${tag}</span></span>`;
    const uid=`${card.value}-${seed}`.replace(/[^A-Za-z0-9_-]/g,'_');
    const pics=shown?`${pic(shown.start,shown.alt_start||`Start of ${card.title}, seed ${seed}`,'START',taskMarksSvg(shown.marks,uid))}<span class="tp-between" aria-hidden="true">→</span>${shown.done?pic(shown.done,shown.alt_done||`Done: ${card.title}, seed ${seed}`,'DONE',''):none('DONE')}`
      :`${none('START')}<span class="tp-between" aria-hidden="true">→</span>${none('DONE')}`;
    if(picturesOnly)return `<span class="tp-pics">${pics}</span>`;
    return `<button type="button" class="tp-card${selected?' is-selected':''}${card.defect?' has-defect':''}" role="radio" aria-checked="${selected}" data-task-card="${esc(card.value)}">
      <span class="tp-pics">${pics}</span>
      <span class="tp-body"><span class="tp-title-row"><b class="tp-title">${esc(card.title)}</b>${card.badges.map(b=>`<span class="tp-badge">${esc(b)}</span>`).join('')}${selected?'<span class="tp-selected">Selected</span>':''}</span>
      <span class="tp-sentence">${taskSentenceHtml(steps?(shown?.sentence||card.sentence).map(x=>({...x,text:x.text.replace(/[①-⑨]\s*/g,'')})):(shown?.sentence||card.sentence))}</span>
      ${steps?`<span class="tp-steps">${steps.map((t,i)=>`<span class="tp-step" data-tp-step="${i+1}"><span class="tp-step-n">${i+1}</span>${esc(t)}</span>`).join('')}</span>`:''}</span>
    </button>`;
  }
  // 11-10 (user, design H3): a text list on the left; the right shows the pointed (or chosen) task large,
  // start picture with its marks plus the done picture inset. The preview reuses the card renderer.
  function taskListItemHtml(card,selected){
    const plain=(card.sentence||[]).map?.(s=>s.text).join('')||'';
    return `<button type="button" class="tp-item${selected?' is-selected':''}" role="radio" aria-checked="${selected}" data-task-card="${esc(card.value)}"><b class="tp-title">${esc(card.title)}</b><span class="tp-item-sub">${esc(plain)}</span></button>`;
  }
  // With many tasks the list is grouped by family under "All" (11-10: 14 tasks); a single family needs no headings.
  function taskListGroupsHtml(cards,chosen,bundles=[],bundle=null){
    const families=[...new Set(cards.map(c=>c.family_label||''))],head=bundleListHtml(bundles,bundle);
    if(bundle)chosen=null;  // a chosen bundle: no single task is chosen
    if(families.length<2)return head+(head&&cards.length?'<p class="tp-list-h">Tasks</p>':'')+cards.map(c=>taskListItemHtml(c,c.value===chosen)).join('');
    return head+families.map(f=>`<p class="tp-list-h">${esc(f||'Other')}</p>${cards.filter(c=>(c.family_label||'')===f).map(c=>taskListItemHtml(c,c.value===chosen)).join('')}`).join('');
  }
  // extra: the seed chips, shown inside the card when it previews the chosen task (11-10: no loose seed row).
  function taskPreviewHtml(card,seed,extra=''){
    return taskCardHtml(card,{selected:false,seed}).replace(/^<button type="button" class="tp-card([^"]*)"[^>]*>/,'<div class="tp-card tp-preview-card$1" data-task-preview-card="'+esc(card.value)+'">').replace(/<\/span>\s*<\/button>\s*$/,extra+'</span></div>');
  }
  function taskPickerToolbarHtml(cards,tab,bundleCount=0,noAll=false) {
    const tabs=[...(noAll?[]:[{id:'all',label:'All',n:cards.length}]),...(bundleCount?[{id:'bundles',label:'Bundles',n:bundleCount}]:[]),...taskPickerFamilies(cards)];
    // 11-11 (user, design T1): one segmented bar (chosen tab = raised white segment, count in small grey digits)
    // and a small magnifier search on the same line.
    return `<div class="tp-tabs" role="group" aria-label="Task family">${tabs.map(t=>`<button type="button" class="tp-tab" data-task-tab="${esc(t.id)}" aria-pressed="${t.id===(tab||'all')}">${esc(t.label)} <i class="tp-n">${t.n}</i></button>`).join('')}</div>
      <label class="tp-search"><svg class="tp-search-icon" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="7" cy="7" r="5"/><path d="M11 11l3.5 3.5"/></svg><input type="search" placeholder="Search tasks" data-task-search aria-label="Search tasks" autocomplete="off"></label>`;
  }
  function taskSeedChipsHtml(seeds,current,disabled) {
    if(!seeds.length)return '';
    return `<div class="tp-seeds" role="group" aria-label="Scene seed"><span>Scene seed</span>${seeds.map(s=>`<button type="button" class="tp-seed" data-task-seed="${esc(s)}" aria-pressed="${String(s)===String(current)}"${disabled?' disabled':''}>${esc(s)}</button>`).join('')}</div>`;
  }
  function fixtureSeedOptions(profile) {
    return profile.seed_options.map(row=>`<option value="${row.seed}" ${row.enabled?'':'disabled'}>${esc(String(row.seed)+(row.enabled?'':' · '+row.reason))}</option>`).join('');
  }
  function launchCreationError(error) {
    if(error?.cause==='bundle')return error.message;  // a bundle says which runs started and which did not
    return `Could not create run: ${error?.message||String(error)}`;
  }
  function fixtureSceneNotice(config) {
    return config?.scene_verification==='fixture_contract_only'?'<span class="op-excluded" data-scene-verification="fixture_contract_only">Scene verification: fixture rules only · scene positions not verified · interactive · not compared</span>':'';
  }
  function runConfigSeedOptions(seeds,registered,mode,memory=false) {
    return seeds.map(seed=>({seed,unregistered:mode==='experiment'&&!registered.includes(seed),
      title:String(seed)+(!registered.includes(seed)?(mode==='experiment'?' (no scene contract · interactive only)':mode==='interactive'&&memory?' (no scene contract · Memory reference only)':''):'')}));
  }
  function runConfigSeedNote(seed,registered,mode,memory=false) {
    if(registered.includes(seed))return '';
    if(mode==='experiment')return 'No scene contract for this seed. Choose Interactive or a registered seed.';
    return mode==='interactive'&&memory?'Memory: reference only — this seed has no scene contract.':'';
  }
  function runConfigSummary({robot,arm,seed,layout,style,versions,help}) {
    return `${robot} · ${arm} · seed ${seed} · layout ${layout} / style ${style} · up to ${versions} versions · ${help} help requests`;
  }
  function runConfigSource(source,defaults) {
    if(!source||!defaults)return source;
    return {...source,task_id:defaults.taskId??source.task_id,seed:defaults.seed??source.seed,
      execution_profile:defaults.rulesProfile??source.execution_profile};
  }
  function launchSourceProfile(source, profiles, options) {
    if(!source)return {profile:null,reason:''};
    const matching=profiles.filter(p=>p.enabled && (!source.execution_profile||source.execution_profile==='legacy'? !p.rules_profile : source.execution_profile==='r5-fixture-20261031'?p.rules_profile===source.execution_profile:!p.rules_profile) && p.suite===source.suite && p.task_id===source.task_id
      && p.robot===source.robot?.model && p.execution_arm===source.robot?.execution_arm);
    const seeded=matching.filter(p=>p.channel==='dev_v2'
      ? (p.embodiment==='franka'?Number.isInteger(source.seed)&&source.seed>=0&&source.seed<2**32:(p.seeds||options?.dev_v2?.tasks?.find(t=>t.task_id===p.task_id)?.seeds||[p.seed]).includes(source.seed))
      : p.seed===source.seed);
    return {profile:seeded[0]||null,
      reason:!matching.length?'The task, robot and arm combination is no longer supported.'
        : !seeded.length?`Scene seed ${source.seed} is unavailable for this task.`:''};
  }
  // Run configuration as a wizard (11-10): one step on screen at a time, Next / Back in the footer,
  // Start run only on the last step. Sections keep their markup; a step hides the others with .wz-off.
  const LAUNCH_WIZARD_STEPS=[
    {key:'task',label:'Task',note:'Task and scene',sections:['what']},
    {key:'help',label:'Help',note:'Who helps, when',sections:['help']},
    {key:'models',label:'Models',note:'Agents and keys',sections:['models','reviewer']},
    {key:'start',label:'Start',note:'Name and limits',sections:['name','limits','advanced']},
  ];
  // A continuation (fork) opens step 01 as the source picker; the other three steps are the normal ones.
  const FORK_WIZARD_STEPS=[{...LAUNCH_WIZARD_STEPS[0],key:'source',label:'Source',note:'Submission and carry'},...LAUNCH_WIZARD_STEPS.slice(1)];
  function bindLaunchWizard(dialog,form,steps=LAUNCH_WIZARD_STEPS){
    const body=form.querySelector('.ab-launch-body'),actions=form.querySelector('.ab-launch-actions');
    if(!body||!actions)return;
    // Step 1 is the picker alone (11-10): Session type decides who answers help, so it joins Help;
    // the name suffix joins Start; Robot is set by the task and already shows in the footer summary.
    const field=name=>form.elements.namedItem(name)?.closest?.('label');
    const mode=field('v2_mode'),helpCount=field('help_count');if(mode&&helpCount)helpCount.before(mode);
    field('robot_model')?.classList.add('wz-hide');
    // 11-24 (user): on Remote a run needs no name and keeps the task's official limits, so there is no Start step; the
    // automatic reviewer is the Eval agent, described in its Models card.
    if(root.dataset.remote==='1'){
      steps=steps.filter(step=>step.key!=='start');
      for(const name of ['limits','advanced','reviewer'])body.querySelectorAll(`[data-run-config-section="${name}"]`).forEach(el=>{el.hidden=true;el.classList.add('wz-hide');});
      field('name_suffix')?.classList.add('wz-hide');field('name_suffix')&&(field('name_suffix').hidden=true);
      // 11-24 (user): no help cap on Remote (the gateway sets it), so no field for it.
      if(helpCount){helpCount.hidden=true;helpCount.classList.add('wz-hide');}
    }
    // 11-24 (user): Session type is not shown; syncHelpMode sets it from who answers help.
    if(mode){mode.hidden=true;mode.classList.add('wz-hide');}
    const suffix=root.dataset.remote==='1'?null:field('name_suffix'),limitsSection=body.querySelector('[data-run-config-section="limits"]');
    if(suffix&&limitsSection){const sec=document.createElement('section');sec.className='ab-launch-section';sec.dataset.runConfigSection='name';sec.innerHTML='<div class="ab-run-section-head"><h4>Run name</h4><small>How this run is listed. The task name comes first.</small></div><div class="ab-launch-grid"></div>';sec.querySelector('.ab-launch-grid').append(suffix);limitsSection.before(sec);}
    const stepOf=new Map();steps.forEach((step,i)=>step.sections.forEach(name=>stepOf.set(name,i)));
    // Every body child joins a step: a section by its name, anything else (notices, queue) the step before it.
    let current=0;const parts=[...body.children].map(el=>{const i=stepOf.get(el.dataset?.runConfigSection);if(i!==undefined)current=i;return [el,current];});
    const nav=document.createElement('nav');nav.className='wz-steps';nav.setAttribute('aria-label','Run configuration steps');
    nav.innerHTML=steps.map((step,i)=>`<button type="button" class="wz-step" data-wizard-go="${i}"><span class="wz-n" aria-hidden="true" data-n="0${i+1}"></span><span class="wz-t"><b>${esc(step.label)}</b><small>${esc(step.note)}</small></span></button>`).join('');
    dialog.querySelector('.ab-launch-header')?.after(nav);
    const back=document.createElement('button');back.type='button';back.className='ab-button-quiet';back.dataset.wizardBack='';back.textContent='Back';
    const next=document.createElement('button');next.type='button';next.className='ab-button-primary';next.dataset.wizardNext='';
    const cancel=actions.querySelector('[data-close-launch]');(cancel?cancel.after(back):actions.prepend(back));actions.append(next);
    const finals=[...actions.querySelectorAll('[data-start-no],[data-start-yes]')];
    const last=steps.length-1;let step=0;
    const show=i=>{
      step=Math.max(0,Math.min(last,i));form.dataset.wizardStep=steps[step].key;
      parts.forEach(([el,s])=>el.classList.toggle('wz-off',s!==step));
      const first=parts.find(([el,s])=>s===step&&!el.hidden);parts.forEach(([el])=>el.classList.toggle('wz-first',!!first&&el===first[0]));
      nav.querySelectorAll('[data-wizard-go]').forEach(b=>{const n=Number(b.dataset.wizardGo);b.classList.toggle('is-on',n===step);b.classList.toggle('is-done',n<step);b.setAttribute('aria-current',n===step?'step':'false');});
      back.classList.toggle('wz-off',step===0);next.classList.toggle('wz-off',step===last);
      next.textContent=step<last?`Next: ${steps[step+1].label}`:'Next';
      finals.forEach(b=>b.classList.toggle('wz-off',step!==last));
      body.scrollTop=0;
    };
    const stepValid=()=>{const bad=[...form.elements].find(el=>el.willValidate&&!el.disabled&&parts.some(([p,s])=>s===step&&p.contains(el))&&!el.checkValidity());if(bad){bad.reportValidity();return false;}return true;};
    next.addEventListener('click',()=>{if(stepValid())show(step+1);});
    back.addEventListener('click',()=>show(step-1));
    nav.addEventListener('click',event=>{const b=event.target.closest('[data-wizard-go]');if(!b)return;const to=Number(b.dataset.wizardGo);if(to<=step||stepValid())show(to);});
    // Enter in a field advances earlier steps, but never activates the first submit button.
    form.addEventListener('keydown',event=>{
      if(event.key!=='Enter'||event.isComposing||!event.target.matches('input:not([type="submit"]):not([type="button"]):not([type="reset"]),select'))return;
      event.preventDefault();
      if(step<last&&stepValid())show(step+1);
    });
    form.addEventListener('submit',event=>{if(step<last){event.preventDefault();event.stopImmediatePropagation();if(stepValid())show(step+1);}},true);
    form.addEventListener('submit',event=>{if(step===last&&!finals.includes(event.submitter)){event.preventDefault();event.stopImmediatePropagation();}},true);
    // A field that fails on Start run lives on another step: open that step so the browser can point at it.
    form.addEventListener('invalid',event=>{const hit=parts.find(([p])=>p.contains(event.target));if(hit&&hit[1]!==step)show(hit[1]);},true);
    show(0);
    // Keep the dialog as tall as step 1 so Next and Back do not make it jump.
    const shell=dialog.querySelector('.ab-launch-shell');
    requestAnimationFrame(()=>{if(shell&&!shell.style.minHeight)shell.style.minHeight=`${Math.round(shell.getBoundingClientRect().height)}px`;});
  }

  // 11-11 (user): the read-only limits are one line of plain text under the only editable limit (versions),
  // not boxes that look like inputs. The original fields stay in the form, hidden, so their values still submit.
  function updateLimitsNote(form) {
    const note=form.querySelector('[data-limits-note]');if(!note)return;
    const text=sel=>form.querySelector(sel)?.textContent.trim()||'';
    const parts=[];
    if(form.querySelector('[data-no-time-limit]'))parts.push(`No time limit for the whole run${text('[data-no-time-limit] [data-agent-range]')?' · '+text('[data-no-time-limit] [data-agent-range]').replace(/^No time limit\s*·\s*/i,''):''}`);
    const robot=text('[data-robot-time]'),versions=Number(form.max_attempts?.value)||1,steps=Math.round((Number(form.sdk_calls?.value)||0)/versions);
    if(robot||steps)parts.push('Each submission: up to '+[robot&&robot+' of robot time',steps&&steps+' robot steps'].filter(Boolean).join(' and '));
    const tokens=text('[data-tokens-unlimited]');
    if(/own key/i.test(tokens))parts.push('AI tokens are billed to your own key');
    note.textContent=parts.join('. ')+(parts.length?'.':'');
    note.hidden=!parts.length;
  }
  function launchSourceNotice(source,profile,reason) {
    // 11-24 (user): no "Copied from" line; the note stays only when the source's configuration cannot be reused.
    return source&&!profile?`<p class="ab-launch-note ab-launch-source" data-launch-source><span>COPIED FROM</span><strong>${esc(displayRun(source).replace(/\s--\s/g,' · '))}</strong>${profile?'':`<small>The current configuration is unavailable for a new run: ${esc(reason)} Choose a supported configuration below.</small>`}</p>`:'';
  }

  // The cover's New run links here with #new-run. Startup may rewrite the address to the newest
  // record before the first render, so the request is read at load and used once.
  function openRequestedLaunch() {
    const open=view.querySelector('[data-open-launch]');
    if(!launchRequested||!open||open.disabled)return;
    launchRequested=false;if(location.hash==='#new-run')history.replaceState(null,'',location.pathname+location.search);open.click();
  }
  // Models & keys (BYOK phase 1). A key is sent once to the server's memory and lives there for its time
  // limit; this page keeps only names and expiry times, never the key, and writes nothing to browser storage.
  const BYOK_ALL_ROLES = true; // Dev, Eval and Advisor can each use a saved key; the server preflights every role.
  const KEYS_API='/api/provider/credentials';
  // 11-29 (owner, Run and Franka tabs): Dev and Eval run on one source and model, and PARCC is not offered where
  // Lab Codex is (PARCC is not usable now). A host with only PARCC still lists it.
  const oneDevEval=()=>true;
  const KEY_ROLES=[['dev','Dev agent','Writes the robot program and practices it in the simulator, then makes a submission'],['eval','Eval agent','After each submission runs on its seeds, looks at the scene and gives a verdict, evidence and suggestions'],['advisor','Advisor','Answers help requests that the AI answers']];
  // What each lab source offers per role. PARCC runs Dev on GLM only; Eval may use Qwen, which reads images (11-11, user);
  // the Advisor may also use gpt-oss-120b, which reads text only and cannot call tools on PARCC.
  // 11-29 (owner): every model Codex lists, for every role (all take effort high and read images).
  const CODEX_ALL=['gpt-6.1-sol','gpt-6.2-sol','gpt-6.2-astra','gpt-6.1-terra','gpt-6-astra','gpt-6-sol','gpt-6-luna','gpt-5.6-sol','gpt-5.6-terra','gpt-5.6-luna'];
  const LAB_MODELS={codex:{dev:[...CODEX_ALL],eval:[...CODEX_ALL],advisor:[...CODEX_ALL]},
    parcc:{dev:['parcc/GLM'],eval:['parcc/GLM','parcc/Qwen'],advisor:['parcc/GLM','parcc/Qwen','openai/gpt-oss-120b']}};
  const KEY_CHECKS=[['auth','Key accepted'],['chat','Chat works'],['streaming','Streaming'],['tools','Tool calls'],['vision','Images']];
  // Eval and Advisor may use a model that cannot read images; the run then says so, and is sent none.
  const TEXT_ONLY_NOTE='<span class="ab-keys-warn">This model reads text only, so this agent will not see images.</span>';
  const readsTextOnly=result=>Boolean(result?.role&&result.role!=='dev'&&result.checks?.vision==='fail'&&Object.entries(result.checks).every(([key,value])=>key==='vision'||value!=='fail'));
  // Public routing only: neither helper accepts or retains an API key.
  function keyRoleAssignments(state,allRoles=BYOK_ALL_ROLES) {
    return Object.fromEntries(KEY_ROLES.map(([role])=>[role,
      state.mode==='lab'?{choice:state.labSource||'codex',model:''}:
      !allRoles&&role!=='dev'?{choice:'codex',model:''}:
      state.devEvalOne&&role==='eval'&&state.mode==='different'?{choice:state.choice.dev,model:state.model.dev}:
      state.mode==='all'?{choice:`key:${state.shared.credential}`,model:state.shared.model}:
      {choice:state.choice[role],model:state.model[role]}]));
  }
  function keysSelection(state,allRoles=BYOK_ALL_ROLES,now=Date.now()/1000) {
    if(state.mode!=='lab'&&state.saving)throw new Error('Wait for the key to finish saving and testing.');
    const roles={},lab=state.labModels||LAB_MODELS;
    for(const [role,{choice,model}] of Object.entries(keyRoleAssignments(state,allRoles))) {
      // A test host that offers the lab's Codex needs every role named, Codex ones included.
      if(choice==='codex'){if(state.explicitCodex)roles[role]={credential:'lab',provider:'openai',model:state.labModel?.[role]||lab.codex[role][0]};continue;}
      if(choice==='parcc'){roles[role]={credential:'lab',provider:'parcc',model:state.labModel?.[role]||lab.parcc[role][0]};continue;}
      const row=state.creds.find(c=>`key:${c.credential_id}`===choice);
      const title=KEY_ROLES.find(([id])=>id===role)[1];
      if(!row||Number(row.expires_at)<=now)throw new Error(`The ${title} key is missing or has expired. Save a key or choose Lab models.`);
      if(!model.trim())throw new Error(`Enter the ${title} model name for your key.`);
      roles[role]={credential:row.credential_id,provider:row.provider,model:model.trim()};
      const seen=state.test?.[role];
      if(readsTextOnly(seen)&&seen.signature===JSON.stringify([row.credential_id,model.trim()]))roles[role].vision=false;
    }
    if(!Object.keys(roles).length)return null;
    // The server routes every role from Dev, so a Dev left on lab Codex is named as the lab role it is.
    if(!roles.dev)roles.dev={credential:'lab',provider:'openai',model:state.labModel?.dev||lab.codex.dev[0]};
    return {roles};
  }
  // A text input with a menu of the provider's models; typing a name always works.
  const modelComboHtml=id=>`<button type="button" class="ab-keys-combo-btn" data-model-menu="${id}" aria-label="Show models offered by the provider" aria-haspopup="listbox" aria-expanded="false" hidden></button><ul class="ab-keys-combo-list" role="listbox" data-model-list="${id}" hidden></ul>`;
  function keysSectionHtml() {
    return `<section class="ab-launch-section ab-keys" data-keys data-run-config-section="models"><div class="ab-run-section-head"><h4><span class="op-number">03</span>Models &amp; keys</h4><small>Choose who runs the agents and who pays.<input name="quota_stop_percent" value="90" readonly aria-label="Quota stop %" hidden></small></div><div data-agent-controls><p class="ab-run-hint" data-agent-reason role="status"></p></div>
      <div class="ab-source-row" data-model-source-field>
        <label class="ab-launch-field ab-model-source">Model source<select data-keys-source aria-label="Model source and billing"><option value="codex">Lab models · Codex subscription</option>${oneDevEval()?'':'<option value="parcc">Lab models · PARCC (GLM + Qwen)</option>'}<option value="all">My key for all agents</option><option value="different">Different per agent</option></select><small data-source-help></small></label>
        <div class="ab-bill-field"><span class="ab-bill-k">Billed to</span><div class="ab-bill" data-bill role="status"><strong data-bill-name></strong><div class="ab-meter" data-bill-meter hidden aria-hidden="true"><i></i><b></b></div><small data-codex-quota hidden role="status"></small><small data-bill-note></small></div></div>
      </div>
      <select name="model_source" aria-label="Model source" hidden tabindex="-1"><option value="parcc">PARCC (GLM + Qwen)</option><option value="codex" selected>Codex subscription (gpt-6-astra, high effort)</option></select>
      <fieldset class="ab-keys-modes" hidden><legend class="op-sr-only">Model setup</legend>
        <label class="ab-keys-mode"><input type="radio" name="keys_mode" value="lab" data-keys-mode checked><span><b>Lab models</b><small>Ready to run · nothing to fill in</small></span></label>
        <label class="ab-keys-mode"><input type="radio" name="keys_mode" value="all" data-keys-mode disabled><span><b>My key for all agents</b><small>One provider, model and key</small></span></label>
        <label class="ab-keys-mode"><input type="radio" name="keys_mode" value="different" data-keys-mode disabled><span><b>Different per agent</b><small>Choose each role separately</small></span></label>
      </fieldset>
      <div class="ab-launch-grid ab-keys-models" data-keys-models>${KEY_ROLES.map(([role,title])=>`<div class="ab-keys-role-model" data-role-model-wrap="${role}"${oneDevEval()&&role==='eval'?' hidden':''}>
        <label class="ab-launch-field" data-key-lab-model="${role}">${role==='dev'?(oneDevEval()?'Dev + Eval':'Dev'):role==='eval'?'Eval':'Advisor'} model<select name="${role}_model" aria-label="${role==='dev'?'Dev':role==='eval'?'Eval':'Advisor'} model">${LAB_MODELS.codex[role].map((model,index)=>`<option${index?'':' selected'}>${model}</option>`).join('')}</select></label>
        <label class="ab-launch-field" data-key-own-model="${role}" hidden>${role==='dev'?(oneDevEval()?'Dev + Eval':'Dev'):role==='eval'?'Eval':'Advisor'} model<span class="ab-keys-combo"><input data-role-model="${role}" aria-label="${title} key model" maxlength="128" autocomplete="off" spellcheck="false" placeholder="Model name">${modelComboHtml(role)}</span></label>
      </div>`).join('')}</div>
      <div class="ab-keys-shared" data-keys-shared hidden><div data-keys-shared-form></div>
        <p class="ab-run-hint" data-keys-phase2 ${BYOK_ALL_ROLES?'hidden':''}>Eval and Advisor use the lab's models until phase 2</p>
        <div class="ab-keys-status" data-keys-status hidden><span class="ab-keys-saved" data-keys-shared-saved></span><span class="ab-keys-test" data-keys-shared-test role="status" aria-live="polite"></span><span class="ab-keys-status-actions"><button type="button" class="ab-button-quiet" data-key-shared-test>Test again</button><button type="button" class="ab-button-quiet" data-keys-shared-remove data-key-remove="">Remove</button></span></div>
      </div>
      <details class="ab-keys-details" data-keys-details><summary>Agent models <small>Dev / Eval / Advisor</small></summary>
        <div class="ab-keys-roles" data-keys-roles>${KEY_ROLES.map(([role,title,about])=>`<div class="ab-keys-role" data-key-role="${role}"${oneDevEval()&&role==='eval'?' hidden':''}>
          <div class="ab-keys-role-name"><b>${oneDevEval()&&role==='dev'?'Dev + Eval agents':title}</b><small>${oneDevEval()&&role==='dev'?'Dev writes the robot program and practises it; Eval checks each submission. Both use the same model.':about}</small></div>
          <label class="ab-launch-field ab-keys-role-pick"><span>Source</span><select data-role-choice="${role}" aria-label="${title} source"><option value="codex">Lab models</option></select></label>
          <div class="ab-keys-role-act" data-role-act="${role}" hidden><button type="button" class="ab-button-quiet" data-role-test="${role}" title="Check this key and model" hidden>Test</button></div>
          <div class="ab-keys-test" data-key-test="${role}" role="status" aria-live="polite" hidden></div>
        </div>`).join('')}</div>
        <div data-keys-custom hidden><h5>Saved keys</h5><div class="ab-keys-list" data-keys-list></div>
          <div class="ab-keys-add" data-keys-add><h5 data-keys-add-title>Add a key</h5><div class="ab-keys-formrow">
        <label class="ab-launch-field" data-shared-key-field hidden>Key<select data-shared-key aria-label="Saved key for all agents"></select></label>
        <label class="ab-launch-field" data-key-name-field>Key name<input data-key-name maxlength="32" autocomplete="off" spellcheck="false" placeholder="e.g. my-deepseek"></label>
        <label class="ab-launch-field" data-key-provider-field>Provider<select data-key-provider></select></label>
        <label class="ab-launch-field" data-key-base-field hidden>Base URL<input data-key-base autocomplete="off" spellcheck="false" placeholder="https://…"></label>
        <label class="ab-launch-field" data-key-model-field>Model<span class="ab-keys-combo"><input data-key-model maxlength="128" autocomplete="off" spellcheck="false" placeholder="Model name">${modelComboHtml('add')}</span></label>
        <label class="ab-launch-field" data-key-secret-field>API key<input data-key-value type="password" autocomplete="off" spellcheck="false" placeholder="Paste key" title="Held in server memory for 24 hours and never written to disk"></label>
        <button type="button" class="ab-button-quiet ab-keys-save" data-key-save>Save key</button>
      </div></div></div></details>
      <p class="ab-run-hint ab-keys-note" data-keys-note role="status" aria-live="polite"></p></section>`;
  }
  function keyTimeLeft(expiresAt) {
    const left=Math.max(0,Math.floor(Number(expiresAt)-Date.now()/1000));
    return `${Math.floor(left/3600)}:${String(Math.floor(left%3600/60)).padStart(2,'0')}:${String(left%60).padStart(2,'0')}`;
  }
  function providerErrorText(value) {
    const error=value?.error;
    if(!error)return '';
    if(typeof error==='string')return error;
    return `${error.message||error.code||'Request failed'}${error.redacted?' (the part that looked like a key is hidden)':''}`;
  }
  // lab: the lab source every role starts on. Remote passes 'parcc' and then offers no Codex at all, unless its host
  // offers lab Codex models (labCodex: {model, models, label}, default first); every role then names its source.
  function bindKeys(form,lab='codex',labCodex=null) {
    const labModels=labCodex?{...LAB_MODELS,codex:{dev:[...labCodex.models],eval:[...labCodex.models],advisor:[...labCodex.models]}}:LAB_MODELS;
    const box=form.querySelector('[data-keys]');
    const rolesBox=box.querySelector('[data-keys-roles]'),listBox=box.querySelector('[data-keys-list]'),note=box.querySelector('[data-keys-note]');
    const nameInput=box.querySelector('[data-key-name]'),providerSelect=box.querySelector('[data-key-provider]');
    const baseField=box.querySelector('[data-key-base-field]'),baseInput=box.querySelector('[data-key-base]'),valueInput=box.querySelector('[data-key-value]');
    const saveButton=box.querySelector('[data-key-save]'),modelInput=box.querySelector('[data-key-model]');
    const addBox=box.querySelector('[data-keys-add]'),details=box.querySelector('[data-keys-details]');
    const customBox=box.querySelector('[data-keys-custom]'),sharedBox=box.querySelector('[data-keys-shared]');
    const tokens=form.querySelector('[data-tokens-unlimited]'),labTokens=tokens.textContent;
    const state={mode:'lab',labSource:lab,shared:{credential:'',model:''},presets:[],creds:[],available:false,saving:false,
      choice:{dev:lab,eval:lab,advisor:lab},model:{dev:'',eval:'',advisor:''},test:{},models:{},keyError:{},keyModel:{},sharedNew:false,menu:'',
      labModels,explicitCodex:!!labCodex,devEvalOne:true};
    function say(text,bad=false) { note.textContent=text; note.classList.toggle('ab-keys-bad',bad); }
    async function call(method,path,body) {
      const response=await controlFetch(path.startsWith('/api/')?path:KEYS_API+path,{method,cache:'no-store',headers:body?{'Content-Type':'application/json'}:{},...(body?{body:JSON.stringify(body)}:{})});
      const value=await response.json().catch(()=>null);
      if(!response.ok)throw new Error(providerErrorText(value)||`HTTP ${response.status}`);
      return value;
    }
    const preset=id => state.presets.find(p=>p.id===id);
    const cred=id => state.creds.find(c=>c.credential_id===id);
    const signature=(id,model)=>JSON.stringify([id,model.trim()]);
    function roleOptions(role,choice) {
      const later=!BYOK_ALL_ROLES&&role!=='dev';
      const mine=state.creds.map(c=>`<option value="key:${esc(c.credential_id)}" ${later?'disabled':''}>My key · ${esc(c.credential_id)} (${esc(preset(c.provider)?.label||c.provider)}${preset(c.provider)?.thinking?` · thinking ${esc(preset(c.provider).thinking)}`:''})${later?' · coming in phase 2':''}</option>`).join('');
      const missing=choice.startsWith('key:')&&!cred(choice.slice(4));
      return `${lab==='parcc'&&!labCodex?'':`<option value="codex">${labCodex?esc(labCodex.label):'Lab models · Codex'}</option>`}${state.devEvalOne&&!(lab==='parcc'&&!labCodex)?'':'<option value="parcc">Lab models · PARCC</option>'}${mine}${later&&!state.creds.length?'<option disabled>My key · coming in phase 2</option>':''}${missing?`<option value="${esc(choice)}" disabled>Save a key · missing or expired</option>`:''}`;
    }
    function checksHtml(result) {
      if(!result)return '';
      if(result.busy)return 'Testing…';
      if(result.hint)return esc(result.hint); // An instruction, not a failure.
      if(result.text)return `<span class="ab-keys-bad">${esc(result.text)}</span>`;
      // Checks the provider could not answer ("unknown", e.g. Images for Dev) are left out rather than shown grey.
      const shown=KEY_CHECKS.filter(([key])=>(result.checks[key]||'unknown')!=='unknown');
      const bad=shown.filter(([key])=>result.checks[key]==='fail');
      return (bad.length?bad.map(([,name])=>`<span class="ab-keys-chip fail">${name} failed</span>`).join('')
        :`<span class="ab-keys-chip ok" title="${esc(shown.map(([,name])=>name).join(' · '))}">✓ All checks passed</span>`)+
        (result.errors||[]).map(e=>`<small class="ab-keys-bad">${esc(e.message||e.code||'')}${e.redacted?' (key fragment hidden)':''}</small>`).join('');
    }
    // What the model picker offers: the provider's own list for a saved key, else the preset's suggestions.
    const modelChoices=(id,provider)=>(state.models[id]?.length?state.models[id]:preset(provider)?.suggested_models)||[];
    // 11-24 (user): OpenRouter lists hundreds of models, so the field is also a search box: what is typed filters the list
    // (every word must appear, any order, any case). A chosen model shows the whole list again; at most 60 rows are drawn.
    const MODEL_ROWS=60;
    function modelMatches(choices,text){
      const query=String(text||'').trim().toLowerCase();
      if(!query||choices.includes(text))return choices;
      const words=query.split(/[\s/]+/).filter(Boolean);
      return choices.filter(m=>{const name=m.toLowerCase();return words.every(w=>name.includes(w));});
    }
    function drawCombo(id,choices,current) {
      const button=box.querySelector(`[data-model-menu="${id}"]`),list=box.querySelector(`[data-model-list="${id}"]`);
      const shown=modelMatches(choices,current),open=state.menu===id&&choices.length>0;
      button.hidden=!choices.length;button.setAttribute?.('aria-expanded',String(open));
      list.hidden=!open;
      list.innerHTML=!open?'':shown.length?shown.slice(0,MODEL_ROWS).map(m=>`<li role="option" data-model-option="${esc(m)}" aria-selected="${m===current}">${esc(m)}</li>`).join('')
        +(shown.length>MODEL_ROWS?`<li class="ab-keys-combo-more" aria-disabled="true">${shown.length-MODEL_ROWS} more · keep typing to narrow</li>`:'')
        :'<li class="ab-keys-combo-more" aria-disabled="true">No model matches · the name is used as typed</li>';
      const input=list.parentElement?.querySelector('input');
      if(input&&choices.length>20&&!input.disabled&&!input.readOnly)input.placeholder=`Type to search ${choices.length} models`;
    }
    function drawAddCombo() {
      const saved=state.mode==='all'?cred(state.shared.credential):null;
      const ready=!!saved&&modelReady(saved.credential_id);
      modelInput.disabled=state.mode==='all'&&!ready;
      modelInput.placeholder=ready?'Model name':!saved?'Save key first':state.models[saved.credential_id]===null?'Checking key…':'Key rejected';
      drawCombo('add',ready?modelChoices(saved.credential_id,saved.provider):[],modelInput.value.trim());
    }
    async function chooseModel(id,value) {
      state.menu='';
      const sharedKey=id==='add'&&state.mode==='all'&&state.shared.credential;
      if(id==='add'){modelInput.value=value;if(sharedKey){state.shared.model=value;state.keyModel[state.shared.credential]=value;}}
      else{state.model[id]=value;state.test[id]=null;}
      drawRoles();
      if(sharedKey)await test('dev',state.shared.credential,value); // Picking the model completes "Save and test".
    }
    // Listing the models is also the first check of a saved key: null while it runs, an array once it is done.
    const loading={};
    function loadModels(id) {
      if(id in state.models)return loading[id]; // The running listing, or undefined once it is done.
      state.models[id]=null;delete state.keyError[id];
      return loading[id]=(async()=>{
        try { state.models[id]=(await call('GET',`/${encodeURIComponent(id)}/models`)).models||[]; }
        catch (error) { state.models[id]=[];state.keyError[id]=error.message; }
        delete loading[id];drawRoles();
      })();
    }
    // The model field stays grey until the key has been checked. A provider that cannot list models still
    // allows typing a name, but a rejected key (401/403) does not.
    const keyRejected=id=>/\bHTTP 40[13]\b/.test(state.keyError[id]||'');
    const modelReady=id=>Array.isArray(state.models[id])&&!keyRejected(id);
    const keyNote=id=>state.models[id]===null?'Checking key…':state.keyError[id]?`<span class="ab-keys-bad">${keyRejected(id)?'The provider rejected this key':'Could not list models'} · ${esc(state.keyError[id].slice(0,200))}</span>`:'';
    // The named model selects list the lab source in use; each source remembers its own pick.
    const labPicks={codex:{},parcc:{}};
    function drawLabModel(role,source) {
      const select=form[`${role}_model`];
      if(!select?.dataset||(select.dataset.labSource||'codex')===source)return;
      labPicks[select.dataset.labSource||'codex'][role]=select.value;
      select.innerHTML=labModels[source][role].map(model=>`<option>${esc(model)}</option>`).join('');
      select.value=labModels[source][role].includes(labPicks[source][role])?labPicks[source][role]:labModels[source][role][0];
      select.dataset.labSource=source;
    }
    // Franka: Eval's lab model select stays mounted (launch and repeat runs read it) but always holds Dev's pick.
    function syncEvalModel() {
      const dev=form.dev_model,ev=form.eval_model;
      if(!state.devEvalOne||!dev||!ev)return;
      if(ev.options&&![...ev.options].some(o=>o.value===dev.value))ev.insertAdjacentHTML?.('beforeend',`<option>${esc(dev.value)}</option>`);
      ev.value=dev.value;
    }
    form.addEventListener?.('change',event=>{if(event.target===form.dev_model)syncEvalModel();});
    function drawRoles() {
      const assignments=keyRoleAssignments(state);
      KEY_ROLES.forEach(([role])=>{
        const {choice,model}=assignments[role],own=choice.startsWith('key:');
        if(!own)drawLabModel(role,choice);
        const pick=rolesBox.querySelector(`[data-role-choice="${role}"]`);
        pick.innerHTML=roleOptions(role,choice);pick.value=choice;pick.disabled=state.mode!=='different';
        // Keep the original named selects mounted: launch defaults and repeat-run restoration use them.
        box.querySelector(`[data-key-lab-model="${role}"]`).hidden=own;
        box.querySelector(`[data-key-own-model="${role}"]`).hidden=!own;
        const input=box.querySelector(`[data-role-model="${role}"]`);
        input.value=model;input.readOnly=state.mode==='all';
        const ready=own&&modelReady(choice.slice(4));
        input.disabled=own&&state.mode!=='all'&&!ready;input.placeholder=ready&&role!=='dev'&&preset(cred(choice.slice(4))?.provider)?.vision_model?'Model name · images: '+preset(cred(choice.slice(4)).provider).vision_model:ready||!own?'Model name':keyRejected(choice.slice(4))?'Key rejected':'Checking key…';
        drawCombo(role,ready&&state.mode!=='all'?modelChoices(choice.slice(4),cred(choice.slice(4))?.provider):[],model);
        const result=cred(choice.slice(4))&&state.test[role]?.signature===signature(choice.slice(4),model)?state.test[role]:null;
        const button=rolesBox.querySelector(`[data-role-test="${role}"]`);
        box.querySelector(`[data-role-act="${role}"]`).hidden=!own;
        button.hidden=!own;button.disabled=!!result?.busy||!cred(choice.slice(4));
        // One compact control: Test → Testing… → ✓ Passed (click to retest); only a failure opens a detail line.
        const idle=!result||!!result.hint;
        const failed=!idle&&!result.busy&&!!(result.text||(!readsTextOnly(result)&&Object.values(result.checks||{}).includes('fail')));
        const note=own&&!failed?(result?.hint?esc(result.hint):readsTextOnly(result)?TEXT_ONLY_NOTE:keyNote(choice.slice(4))):'';
        const keyBad=note.includes('ab-keys-bad');
        button.textContent=idle?(keyBad?'Retry':'Test'):result.busy?'Testing…':failed?'Retry':'✓ Passed';
        button.dataset.result=idle?(keyBad?'fail':''):result.busy?'':failed?'fail':'ok';
        const status=rolesBox.querySelector(`[data-key-test="${role}"]`);
        status.hidden=!own||(!failed&&!note);status.innerHTML=own?(failed?checksHtml(result):note):'';
      });
      const sharedResult=cred(state.shared.credential)&&state.test.dev?.signature===signature(state.shared.credential,state.shared.model)?state.test.dev:null;
      const saved=cred(state.shared.credential);
      box.querySelector('[data-keys-shared-saved]').innerHTML=saved?`<b>${esc(saved.credential_id)}</b> · ${esc(preset(saved.provider)?.label||saved.provider)}${saved.base_url_host?` · ${esc(saved.base_url_host)}`:''}${preset(saved.provider)?.thinking?` · thinking ${esc(preset(saved.provider).thinking)}`:''} · <span class="ab-keys-left">expires in <em data-key-left="${esc(saved.expires_at)}">${keyTimeLeft(saved.expires_at)}</em></span>`:'';
      const listed=saved&&state.models[saved.credential_id],keyError=saved&&state.keyError[saved.credential_id];
      const sharedBlind=['eval','advisor'].some(role=>saved&&readsTextOnly(state.test[role])&&state.test[role].signature===signature(state.shared.credential,state.shared.model));
      box.querySelector('[data-keys-shared-test]').innerHTML=sharedResult?checksHtml(sharedResult)+(sharedBlind?'<span class="ab-keys-warn">This model reads text only, so Eval and Advisor will not see images.</span>':''):!saved||listed===undefined?'':listed===null?'Checking key…':
        keyError?`<span class="ab-keys-bad">${esc(keyError.slice(0,160))}</span>`:`<span class="ab-keys-chip ok">✓ Key accepted · ${listed.length} model${listed.length===1?'':'s'}</span>`;
      box.querySelector('[data-keys-status]').hidden=!saved;
      box.querySelector('[data-keys-shared-remove]').dataset.keyRemove=saved?saved.credential_id:'';
      box.querySelector('[data-key-shared-test]').disabled=!!sharedResult?.busy;
      syncEvalModel();
      tokens.textContent=assignments.dev.choice.startsWith('key:')?'Billed to your own key':labTokens;if(typeof updateLimitsNote==='function')updateLimitsNote(form);
      drawAddCombo();
      form.dispatchEvent(new CustomEvent('ab-keys-change'));
    }
    function drawList() {
      listBox.innerHTML=state.creds.length?state.creds.map(c=>`<div class="ab-keys-row" data-key-id="${esc(c.credential_id)}"><b>${esc(c.credential_id)}</b><span>${esc(preset(c.provider)?.label||c.provider)} · ${esc(c.base_url_host||'')}</span><span class="ab-keys-left">expires in <em data-key-left="${esc(c.expires_at)}">${keyTimeLeft(c.expires_at)}</em></span><button type="button" class="ab-button-quiet" data-key-remove="${esc(c.credential_id)}">Remove</button></div>`).join(''):`<p class="ab-run-hint">No keys yet. Without one, runs use the lab's models and nothing is needed here.</p>`;
    }
    function drawMode() {
      ensureShared();
      const shared=state.mode==='all',different=state.mode==='different';
      sharedBox.hidden=!shared;customBox.hidden=!different;details.hidden=!different;
      // In per-agent mode each role's model field sits in that role's row instead of the shared row above.
      const modelsGrid=box.querySelector('[data-keys-models]');
      KEY_ROLES.forEach(([role])=>{
        const wrap=box.querySelector(`[data-role-model-wrap="${role}"]`),row=box.querySelector(`[data-key-role="${role}"]`);
        if(!wrap||!row)return;
        if(different){if(wrap.parentElement!==row)row.appendChild(wrap);}
        else if(wrap.parentElement!==modelsGrid)modelsGrid.appendChild(wrap);
      });
      modelsGrid.hidden=state.mode!=='lab';
      const host=shared?box.querySelector('[data-keys-shared-form]'):customBox;
      if(addBox.parentElement!==host)host.appendChild(addBox);
      addBox.hidden=!state.available||state.mode==='lab';
      box.querySelector('[data-key-name-field]').hidden=shared;
      box.querySelector('[data-key-model-field]').hidden=!shared;
      box.querySelector('[data-keys-add-title]').hidden=shared;
      saveButton.textContent=shared?'Save and test':'Save key';
      saveButton.disabled=!state.available||state.saving;
      addBox.querySelectorAll('input,select').forEach(input=>{input.disabled=state.saving;});
      box.querySelectorAll('[data-keys-mode]').forEach(input=>{
        input.checked=input.value===state.mode;input.disabled=state.saving||(input.value!=='lab'&&!state.available&&!(input.value==='different'&&state.explicitCodex));
      });
      drawAddFields();
      drawRoles();
    }
    async function load() {
      try {
        state.presets=await call('GET','/api/provider/presets');
        state.available=state.presets.some(p=>p.needs_key);
      } catch (error) { state.available=false; }
      if(!state.available){
        say("Using your own provider key is not available on this server. Runs use the lab's models.");
        drawMode();return;
      }
      providerSelect.innerHTML=state.presets.filter(p=>p.needs_key).map(p=>`<option value="${esc(p.id)}">${esc(p.label)}</option>`).join('');
      syncProvider();
      await refreshList();drawMode();
    }
    async function refreshList() {
      try { state.creds=await call('GET',''); } catch (error) { say(error.message,true); }
      drawList();drawMode();
      state.creds.forEach(c=>loadModels(c.credential_id));
    }
    // "My key for all agents" picks among the saved keys (the same ones "Different per agent" uses);
    // the provider / API key fields only appear while a new key is being added.
    function ensureShared() {
      if(state.shared.credential&&!cred(state.shared.credential))state.shared={credential:'',model:''};
      if(state.mode==='all'&&!state.shared.credential&&!state.sharedNew&&state.creds.length){
        const row=state.creds.find(c=>`key:${c.credential_id}`===state.choice.dev)||state.creds.at(-1);
        const usedForDev=`key:${row.credential_id}`===state.choice.dev;
        state.shared={credential:row.credential_id,model:state.keyModel[row.credential_id]||(usedForDev?state.model.dev:'')};
        modelInput.value=state.shared.model;
      }
    }
    function drawAddFields() {
      const shared=state.mode==='all',saved=shared&&!!cred(state.shared.credential),creating=!saved;
      box.querySelector('[data-shared-key-field]').hidden=!(shared&&state.creds.length);
      box.querySelector('[data-key-provider-field]').hidden=!creating;
      box.querySelector('[data-key-secret-field]').hidden=!creating;
      baseField.hidden=!(creating&&providerSelect.value==='openai-compatible');
      saveButton.hidden=!creating;
      const pick=box.querySelector('[data-shared-key]');
      pick.innerHTML=state.creds.map(c=>`<option value="${esc(c.credential_id)}">${esc(c.credential_id)} · ${esc(preset(c.provider)?.label||c.provider)}</option>`).join('')+'<option value="">+ New key…</option>';
      pick.value=saved?state.shared.credential:'';
    }
    function syncProvider() {
      modelInput.value=preset(providerSelect.value)?.suggested_models?.[0]||'';
      drawAddFields();drawAddCombo();
    }
    function nextKeyName(provider,creds,requested='') {
      if(requested.trim())return requested.trim();
      const prefix=['deepseek','openai','parcc'].includes(provider)?provider:'custom';
      const names=new Set(creds.map(c=>c.credential_id));
      let number=1;
      while(names.has(`${prefix}-${number}`))number++;
      return `${prefix}-${number}`;
    }
    function summary() {
      // Display metadata only. Never read the password field or return credential records.
      const now=Date.now()/1000;
      return Object.fromEntries(Object.entries(keyRoleAssignments(state)).map(([role,{choice,model}])=>{
        const row=state.creds.find(c=>`key:${c.credential_id}`===choice&&Number(c.expires_at)>now);
        const thinking=row&&preset(row.provider)?.thinking; // Shown wherever the choice is summarised: never silent.
        return [role,row&&model.trim()?{model:model.trim(),keyName:row.credential_id,...(thinking?{thinking}:{}),...(readsTextOnly(state.test[role])?{textOnly:true}:{})}:null];
      }));
    }
    async function save() {
      if(state.saving||!state.available||state.mode==='lab')return;
      const shared=state.mode==='all',provider=providerSelect.value;
      // A per-agent key has no model of its own: each role row takes one from the provider's list.
      const model=shared?modelInput.value.trim():(preset(provider)?.suggested_models?.[0]||'');
      // The easy path needs no key name and never silently overwrites another saved key.
      const name=nextKeyName(provider,state.creds,nameInput.value);
      if(!/^[a-z0-9-]{1,32}$/.test(name)){say('Key name: 1–32 lowercase letters, digits or dashes.',true);return;}
      if(!valueInput.value){say('Paste the API key first.',true);return;}
      state.saving=true;drawMode();
      let saved=null;
      try {
        const value=await call('PUT',`/${encodeURIComponent(name)}`,{provider,key:valueInput.value,...(provider==='openai-compatible'&&baseInput.value.trim()?{base_url:baseInput.value.trim()}:{})});
        valueInput.value='';nameInput.value='';
        state.creds=state.creds.filter(c=>c.credential_id!==value.credential_id).concat(value);
        delete state.models[value.credential_id];
        // Replacing a named key invalidates all previous checks for that credential.
        for(const [role,result] of Object.entries(state.test))if(result?.signature&&JSON.parse(result.signature)[0]===value.credential_id)delete state.test[role];
        if(shared){state.shared={credential:value.credential_id,model,baseUrl:baseInput.value.trim()};state.sharedNew=false;state.keyModel[value.credential_id]=model;}
        else if(!state.choice.dev.startsWith('key:')){state.choice.dev=`key:${value.credential_id}`;state.model.dev=model;}
        say(''); // The saved-key line shows the name and the 24 h expiry.
        drawList();drawRoles();
        saved=value;
      } catch (error) { say(error.message,true); }
      finally { valueInput.value='';state.saving=false;drawMode(); }
      // Saving ends with the PUT. The follow-up reads and the key test can take as long as the provider takes (or never
      // answer); the Model source and the key-mode choice must stay usable meanwhile, and the test shows its own busy state.
      if(!saved)return;
      await refreshList(); // PUT omits the public host; GET supplies it for the saved-key list.
      if(shared&&model)for(const role of ['dev','eval','advisor'])await test(role,saved.credential_id,model);
    }
    async function test(role,id=keyRoleAssignments(state)[role].choice.slice(4),model=keyRoleAssignments(state)[role].model.trim()) {
      const sig=signature(id,model);
      if(state.test[role]?.busy&&state.test[role].signature===sig)return;
      // A key whose listing failed (or never ran) is checked again first: that is what Test means before a model exists.
      if(state.keyError[id]||state.models[id]===undefined)delete state.models[id];
      await loadModels(id); // Starts a listing, joins a running one, or returns at once when it is done.
      if(!modelReady(id)){state.test[role]=null;drawRoles();return;}
      if(!model){state.test[role]={signature:sig,hint:modelChoices(id,cred(id)?.provider).length?'Pick a model first.':'Enter a model name first.'};drawRoles();return;}
      const pending={signature:sig,busy:true};state.test[role]=pending;drawRoles();
      let result;
      try {
        const value=await call('POST',`/${encodeURIComponent(id)}/test`,{model,role});
        result={signature:sig,role,checks:value.checks||{},errors:value.errors||[]};
      } catch (error) { result={signature:sig,text:error.message}; }
      if(state.test[role]===pending)state.test[role]=result;
      drawRoles();
    }
    box.addEventListener('change',event=>{
      const sharedPick=event.target.closest('[data-shared-key]');
      if(sharedPick){
        state.sharedNew=!sharedPick.value;
        state.shared=sharedPick.value?{credential:sharedPick.value,model:state.keyModel[sharedPick.value]||''}:{credential:'',model:''};
        modelInput.value=state.shared.model;state.menu='';drawMode();return;
      }
      const mode=event.target.closest('[data-keys-mode]');
      if(mode){
        valueInput.value='';state.mode=mode.value;details.open=state.mode==='different';
        if(state.mode==='all'&&state.shared.credential){
          const saved=cred(state.shared.credential);
          if(saved){providerSelect.value=saved.provider;baseInput.value=state.shared.baseUrl||'';}
          modelInput.value=state.shared.model;
        }
        say('');drawMode();return;
      }
      const pick=event.target.closest('[data-role-choice]');
      if(pick){
        const role=pick.dataset.roleChoice;state.choice[role]=pick.value;state.test[role]=null;
        if(pick.value.startsWith('key:'))state.model[role]=preset(cred(pick.value.slice(4))?.provider)?.suggested_models?.[0]||state.model[role];
        drawRoles();return;
      }
      if(event.target===providerSelect){
        syncProvider();valueInput.value='';baseInput.value='';
        if(state.mode==='all'){state.shared={credential:'',model:''};drawMode();}
      }
    });
    box.addEventListener('input',event=>{
      const model=event.target.closest('[data-role-model]');
      // Typing opens the list, filtered to what is typed.
      if(model){state.model[model.dataset.roleModel]=model.value;state.test[model.dataset.roleModel]=null;state.menu=model.dataset.roleModel;drawRoles();}
      if(event.target===modelInput){state.menu='add';drawAddCombo();}
      if(event.target===modelInput&&state.mode==='all'&&state.shared.credential){
        // Editing the model of the saved shared key does not require re-entering its secret.
        state.shared.model=modelInput.value;state.keyModel[state.shared.credential]=modelInput.value;drawRoles();
      }
      if(event.target===baseInput&&state.mode==='all'){
        state.shared={credential:'',model:''};drawRoles();
      }
    });
    box.addEventListener('click',async event=>{
      const menu=event.target.closest('[data-model-menu]');
      if(menu){const id=menu.dataset.modelMenu;state.menu=state.menu===id?'':id;drawRoles();return;}
      const option=event.target.closest('[data-model-option]');
      if(option){await chooseModel(state.menu,option.dataset.modelOption);return;}
      if(event.target.closest('[data-key-save]')){await save();return;}
      if(event.target.closest('[data-key-shared-test]')){
        const id=state.shared.credential;
        if(state.keyError[id]){delete state.models[id];await loadModels(id);} // Re-check a key whose listing failed.
        if(state.shared.model.trim())await test('dev',id,state.shared.model.trim());
        return;
      }
      const remove=event.target.closest('[data-key-remove]');
      if(remove){
        if(!remove.dataset.keyRemove)return; // An empty id would address the whole collection.
        try {
          await call('DELETE',`/${encodeURIComponent(remove.dataset.keyRemove)}`);
          say('Key removed from server memory.');
          state.creds=state.creds.filter(c=>c.credential_id!==remove.dataset.keyRemove);
          delete state.models[remove.dataset.keyRemove];
        } catch (error) { say(error.message,true); }
        await refreshList();return;
      }
      const run=event.target.closest('[data-role-test]');
      if(run)await test(run.dataset.roleTest);
    });
    const closeMenus=event=>{if(state.menu&&!event.target.closest('.ab-keys-combo')){state.menu='';drawRoles();}};
    form.addEventListener('click',closeMenus);
    launchDialog.addEventListener('close',()=>form.removeEventListener?.('click',closeMenus),{once:true});
    // Enter anywhere in this block must never implicitly submit the enclosing run form.
    box.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&state.menu){event.preventDefault?.();state.menu='';drawRoles();return;}
      // Enter in a model search box takes the top match.
      const top=state.menu&&event.key==='Enter'&&event.target.closest?.('.ab-keys-combo')&&box.querySelector(`[data-model-list="${state.menu}"] [data-model-option]`);
      if(top){event.preventDefault?.();chooseModel(state.menu,top.dataset.modelOption);return;}
      if(event.key==='Enter'){
        if(event.target.closest('button,summary'))return; // Native controls retain their explicit action.
        event.preventDefault();
        if(event.target.closest('[data-keys-add]'))save();
      }
    });
    const clock=setInterval(()=>{
      if(!launchDialog.open){valueInput.value='';clearInterval(clock);return;}
      const now=Date.now()/1000;
      box.querySelectorAll('[data-key-left]').forEach(node=>{node.textContent=keyTimeLeft(node.dataset.keyLeft);});
      if(state.creds.some(c=>Number(c.expires_at)<=now)){
        state.creds=state.creds.filter(c=>Number(c.expires_at)>now);
        drawList();drawMode();
      }
    },1000);
    launchDialog.addEventListener('close',()=>{valueInput.value='';clearInterval(clock);},{once:true});
    drawMode();load();
    return {
      // 11-24: Sign in with OpenRouter saves a key on the server; the list then shows it.
      refresh() { return refreshList(); },
      // The public part of the choice, or null when everything runs on the lab's defaults.
      selection() { return keysSelection({...state,labModel:Object.fromEntries(KEY_ROLES.map(([role])=>[role,form[`${role==='eval'&&state.devEvalOne?'dev':role}_model`]?.value]))}); },
      // Which lab source the Model source row chose; a repeated run names the models it used.
      labSource(source,picks) {
        if(picks)Object.assign(labPicks[source],picks);
        if(state.labSource!==source){state.labSource=source;drawRoles();}
      },
      clearSecrets() { valueInput.value=''; },
      summary,
      // Whether the server offers own keys at all (the key-mode radios are also disabled for a moment while a key is being saved).
      get available() { return state.available; },
    };
  }

  function bindLaunch() {
    view.querySelectorAll('[data-open-launch],[data-open-run-again],[data-open-fork]').forEach(button=>button.addEventListener('click', () => {
      const forkStart=button.hasAttribute('data-open-fork')&&canContinue(currentSnapshot)?{version:Number(button.dataset.forkVersion)||null}:null;
      const repeat=button.hasAttribute('data-open-run-again')||forkStart?runConfigDefaultsFromSelection(currentSnapshot?.dev_v2_selection):null;
      const options = launchOptions;
      const devProfiles = frankaMode?frankaProfiles(options):options?.dev_v2?.profiles || [];
      const hosted = window.Lobby.enabled || !!options?.hosted;  // A shared host: its own limits, and never the lab's Codex.
      const limits = options?.hosted?.limits || window.Lobby.newRunLimits() || AGENT_LIMITS;
      if (!devProfiles.length&&!forkStart) return;
      const benchmarkNames = {robosuite:'Robosuite',robocasa:'RoboCasa',robocasa365:'RoboCasa365'};
      const armNames = {single:'Single arm',left:'Left only',right:'Right only',both:'Both arms'};
      // 11-18 (user): on Remote, Run again copies any run's settings, someone else's too (was: only your own).
      const source = runConfigSource(forkStart?currentSnapshot?.run:linkedConfiguration?.run || currentSnapshot?.run,repeat);
      const {profile:sourceProfile,reason:sourceUnavailable}=launchSourceProfile(source,frankaMode&&forkStart?devProfiles.map(p=>({...p,seed:source.seed})):devProfiles,options);
      launchDialog.innerHTML = `<div class="ab-launch-shell">
        <header class="ab-launch-header"><div><span class="kicker">NEW RUN / SIMULATION</span><h3>Run configuration</h3></div><button class="ab-button-quiet" type="button" data-close-launch aria-label="Close configuration">Close</button></header>
        <form id="ab-launch-form"><div class="ab-launch-body">
          ${window.Lobby.newRunNotice()}${forkStart?'':launchSourceNotice(source,sourceProfile,sourceUnavailable)}
          ${forkStart?'<section class="ab-launch-section ab-fork" data-fork-panel></section>':''}<section class="ab-launch-section" data-run-config-section="what"><div class="ab-run-section-head"><h4><span class="op-number">01</span>What to run</h4><small>${frankaMode?'Choose an official Franka task. Each submission is tested on 3 random seeds of that task.':forkStart?'Task and scene are fixed to the source run.':'Choose the task and its starting scene. Left: how it starts. Right: what done looks like.'}</small></div>
          <div class="tp" data-task-picker><div class="tp-toolbar" data-task-toolbar></div><p class="tp-error" data-task-picker-error role="alert" hidden></p><div class="tp-grid" data-task-cards></div><div data-task-seeds></div></div>
          <div class="ab-launch-grid">
            <label class="ab-launch-field">Benchmark<select name="benchmark" aria-label="Benchmark" required></select></label>
            <label class="ab-launch-field" hidden data-task-select>Task<select name="task_id" aria-label="Task" required></select></label>
            ${frankaMode?`<label class="ab-launch-field" hidden>Scene seed<input type="number" name="seed" aria-label="Scene seed" min="0" max="4294967295" step="1" required value="${options.dev_v2.franka.seed}"><small data-seed-note role="status"></small></label>`:'<label class="ab-launch-field" >Scene seed<select name="seed" aria-label="Scene seed"></select><small data-seed-note role="status"></small></label>'}
            <label class="ab-launch-field">Session type<select name="v2_mode"><option value="experiment">Frozen policy comparison</option><option value="interactive">Interactive · excluded from comparison</option></select></label>
            <label class="ab-launch-field">Robot <small class="ab-field-meta">· Set by task</small><output data-robot-summary>OpenArm365 · both arms</output><select name="robot_model" aria-label="Robot" required></select><select name="execution_arm" aria-label="Execution mode" required></select></label>
            <label class="ab-launch-field">Name suffix (optional)<input name="name_suffix" aria-label="Name suffix" maxlength="80" placeholder="e.g. lower-grasp-v2"><small data-launch-name-preview aria-live="polite"></small></label>
          </div></section>
          <section class="ab-launch-section" data-run-config-section="help"><div class="ab-run-section-head"><h4><span class="op-number">02</span>Help</h4><small>How the robot gets help while it works.</small></div><div class="ab-launch-grid">
            ${policyPicker(devPolicyChoices(options?.dev_v2))}
            <label class="ab-launch-field">Help requests per run<input name="help_count" type="number" min="1" max="${limits.maxHelp}" value="${limits.help}"></label>
          </div></section>
          ${keysSectionHtml()}
          <section class="ab-launch-section" data-run-config-section="reviewer"><div class="ab-run-section-head"><h4><span class="op-number">04</span>Automatic reviewer</h4><small>Check the outcome after every formal version.</small></div>
            <label class="ab-reviewer-toggle"><input name="eval_agent_enabled" type="checkbox" checked disabled><span class="ab-switch" aria-hidden="true"></span><span><strong>Review every submission automatically</strong><small>Eval reviews formal submissions only and returns a verdict, evidence and suggestions. Native success ends the run. Each review can take up to 15 minutes. It uses the Eval model chosen in 03.</small></span></label>
          </section>
          <section class="ab-launch-section" data-run-config-section="limits"><div class="ab-run-section-head"><h4><span class="op-number">05</span>Limits</h4><small>Bound versions, elapsed time and robot work.</small></div><div class="ab-launch-grid">
            <label class="ab-launch-field"><span data-iterations-label>Versions per task</span><em class="ab-chip" data-reduced-chip="versions" hidden>Reduced budget</em><small class="ab-range" data-agent-range>${limits.versionsRange}</small><input name="max_attempts" type="number" min="1" max="${limits.versions}" value="${limits.defaultVersions??limits.versions}" required><small class="ab-limit-error" data-limit-error="versions" hidden role="alert"></small></label>
            <label class="ab-launch-field"${limits.noTimeLimit?' data-no-time-limit':''}>Whole run time <small class="ab-field-meta" data-wall-description>6 hours · stored in seconds</small><em class="ab-chip" data-reduced-chip="wall" hidden>Reduced budget</em><small class="ab-range" data-agent-range>${limits.wallRange}</small>${limits.noTimeLimit?'<output data-no-time-limit-box>No time limit</output>':''}<span class="ab-launch-unit"${limits.noTimeLimit?' hidden':''}><input name="wall_seconds" type="number" min="1200" max="${limits.wall}" value="${limits.wall}" ${limits.wall===AGENT_MIN_WALL||limits.noTimeLimit?'readonly':''} required><span>seconds</span></span><small class="ab-limit-error" data-limit-error="wall" hidden role="alert"></small></label>
            <label class="ab-launch-field ab-limits-set ab-limit-info">Robot time per submission <small class="ab-field-meta">· Set by task</small><output data-robot-time>32 min</output><input name="attempt_wall_seconds" type="number" readonly hidden></label>
            <label class="ab-launch-field ab-limit-info">Robot steps (SDK calls) <small class="ab-field-meta">· Set by task</small><output data-readonly-sdk-calls></output><input name="sdk_calls" type="number" readonly hidden></label>
            <label class="ab-launch-field ab-limit-info">AI tokens <small class="ab-field-meta">· Set by model · usage is recorded</small><output data-tokens-unlimited>Not limited · free models</output></label>
          </div><p class="ab-limits-note" data-limits-note></p><p class="ab-run-hint" data-official-budget hidden>${limits.note}</p>
          <p class="ab-reduced" data-reduced-note hidden><b>Reduced budget</b> · <span data-reduced-text></span> Results cannot be compared directly with the official 10-version results; the summary, the run header and exports say so. Limits can be lowered, not raised.</p></section>
          ${root.dataset.remote==='1'?`<input type="hidden" name="goal_id" value="${esc(options?.dev_v2?.goal_key||'set-by-host')}">`:`<details class="ab-launch-section ab-run-advanced" data-run-config-section="advanced"><summary><h4><span class="op-number">06</span>Advanced</h4><small>The budget record this run belongs to.</small><span class="ab-advanced-state" aria-hidden="true"></span></summary><div class="ab-launch-grid">
            <label class="ab-launch-field">New goal ID<input name="goal_id" value="${esc(options?.dev_v2?.goal_key||`daily-v2-${Date.now()}`)}" ${options?.dev_v2?.goal_key?'readonly':''} required></label>
          </div></details>`}
          ${window.Lobby.newRunHtml()}
        </div><footer class="ab-launch-footer"><p class="ab-launch-note" id="run-config-summary" data-launch-preview aria-live="polite"></p><div class="ab-launch-actions"><button class="ab-button-quiet" type="button" data-close-launch>Cancel</button><input name="v2_start" type="hidden" value="yes"><button class="ab-button-quiet" type="submit" data-start-no>Create only</button><button class="ab-button-primary" type="submit" data-start-yes>Start run</button></div><p role="alert" id="ab-launch-message"></p></footer></form></div>`;
      const form = launchDialog.querySelector('form');
      let fork=null;
      if(forkStart)bindLaunchWizard(launchDialog,form,FORK_WIZARD_STEPS);else bindLaunchWizard(launchDialog,form);
      // A host may offer lab Codex models next to PARCC (11-23: a list, default first; older gateways send one model);
      // without lab_codex Codex is not listed.
      const hostedCodex=options?.hosted?.lab_codex,codexModels=hosted&&typeof hostedCodex?.model==='string'?(Array.isArray(hostedCodex.models)&&hostedCodex.models.length?hostedCodex.models:[hostedCodex.model]):null;
      const labCodex=codexModels?{...hostedCodex,models:codexModels,label:codexModels.length>1?'Lab Codex':`Lab Codex · ${hostedCodex.model}`}:null;
      // 11-29 (owner): PARCC is not usable now; with Lab Codex offered the form starts on it and lists no PARCC.
      const noParcc=!!labCodex;
      const keys = bindKeys(form,hosted&&!noParcc?'parcc':'codex',labCodex);
      if(hosted)for(const select of [form.model_source,form.querySelector('[data-keys-source]')]){
        const codex=select.querySelector('option[value="codex"]');
        if(labCodex)codex.textContent=labCodex.label;else codex.remove();
      }
      if(labCodex)form.model_source.value='codex'; // 11-29 (owner): PARCC is not usable now, so Lab Codex is preselected.
      if(labCodex&&Number.isFinite(labCodex.quota_stop_percent))form.quota_stop_percent.value=String(labCodex.quota_stop_percent);
      form.addEventListener('ab-keys-change',updateSummary);
      window.Lobby.shapeNewRun(form);
      // 11-24 (user): on Remote each agent picks its own model; the shared source menu and the fold are not shown.
      // The keys load after the form opens, so this is tried again on each change until per agent can be chosen.
      if(root.dataset.remote==='1'){
        const perAgent=()=>{
          const per=form.querySelector('[data-keys-mode][value="different"]');
          if(!per||per.disabled)return;
          form.removeEventListener('ab-keys-change',perAgent);
          form.classList.add('ab-per-agent');
          form.querySelector('[data-model-source-field]')?.setAttribute('hidden','');
          const reason=form.querySelector('[data-agent-reason]');if(reason)reason.hidden=true;
          if(!per.checked){per.checked=true;per.dispatchEvent(new Event('change',{bubbles:true}));}
          const fold=form.querySelector('[data-keys-details]');if(fold)fold.open=true;
        };
        form.addEventListener('ab-keys-change',perAgent);perAgent();
        bindOpenRouter(form,keys);
      }
      const quotaLine=form.querySelector('[data-codex-quota]');
      let dialogQuota=null;
      // 03's Model source is a view over two existing controls: the hidden model_source select (PARCC / Codex) and the
      // hidden key-mode radios that bindKeys owns. Choosing here sets them; their own events paint this row back.
      const keyMode=()=>form.querySelector('[data-keys-mode]:checked')?.value||'lab';
      function showQuota() {
        quotaLine.hidden=form.model_source.value!=='codex'||keyMode()!=='lab';
        if(!quotaLine.hidden){
          const message=codexQuotaText(dialogQuota);
          quotaLine.textContent=message.text;
          quotaLine.classList.toggle('ab-codex-quota-low',message.low);
        }
        drawSource();
      }
      function drawSource() {
        const select=form.querySelector('[data-keys-source]');
        if(!select)return;
        const mode=keyMode();
        // Different per agent also mixes the two lab sources (PARCC and Lab Codex) when the host offers Lab Codex, no own key needed (11-09).
        for(const name of ['all','different'])select.querySelector(`option[value="${name}"]`).disabled=!(keys.available||(name==='different'&&labCodex));
        keys.labSource(form.model_source.value);
        select.value=mode==='lab'?form.model_source.value:mode;
        const mine=keys.summary(),stop=Number(form.quota_stop_percent.value)||90;
        // The 03 summary follows the source, so it never quotes the lab quota next to "billed to your own key".
        const gate=agentOptionGate({channel:selectedProfile()?.channel,tier:options?.dev_v2?.budget_tier});
        if(!gate)form.querySelector('[data-agent-reason]').textContent=agentReasonText(mode,{versions:form.max_attempts.value,wall:form.wall_seconds.value,stop,source:form.model_source.value});
        const name=form.querySelector('[data-bill-name]'),note=form.querySelector('[data-bill-note]'),help=form.querySelector('[data-source-help]');
        const meter=form.querySelector('[data-bill-meter]'),used=dialogQuota?.used_percent;
        const usable=typeof used==='number'&&Number.isFinite(used)&&used>=0&&used<=100;
        meter.hidden=!(select.value==='codex'&&usable);
        if(!meter.hidden){meter.querySelector('i').style.width=`${used}%`;meter.querySelector('b').style.left=`${stop}%`;}
        if(select.value==='codex'&&labCodex){
          help.textContent=`${labCodex.models.length>1?`Dev and Eval share one model and the Advisor has its own, picked below (${labCodex.models.join(', ')})`:`Dev, Eval and Advisor run on ${labCodex.model}`}, reasoning ${labCodex.reasoning_effort||'high'}.`;
          name.textContent=labCodex.label;note.innerHTML=`Uses the lab's Codex quota. The run stops at <span data-quota-stop-label>${stop}</span>% of the weekly quota${labCodex.run_token_caps?`; every run also stops after ${labCodex.run_token_caps.before_first_version_m}M tokens before its first version, ${labCodex.run_token_caps.without_version_m}M tokens without a new version after that, or ${labCodex.run_token_caps.total_m}M tokens in total`:''}.`;
        }else if(select.value==='codex'){
          help.textContent='Uses the lab\'s Codex subscription quota. Dev and Eval share one model; the Advisor has its own.';
          name.textContent='Codex subscription';note.innerHTML=`The run stops at <span data-quota-stop-label>${stop}</span>% of the quota.`;
        }else if(select.value==='parcc'){
          help.textContent='Free lab models. Dev runs on GLM. GLM and gpt-oss-120b read text only; choose Qwen for Eval or the Advisor to include camera frames. Results are not comparable with Codex results.';
          name.textContent='PARCC (free)';note.textContent='No quota. Usage is still recorded.';
        }else if(select.value==='all'){
          help.textContent='One provider, model and key for Dev, Eval and Advisor.';
          const key=mine.dev?.keyName;
          name.textContent=key?`Your key · ${key}`:'Your key';note.textContent=key?'Billed to your own key. The lab quota does not apply.':'Save a key below, or choose Lab models.';
        }else{
          help.textContent='Choose each agent\'s source in Agent models below.';
          name.textContent='Set per agent';
          note.textContent=['dev','eval','advisor'].map(role=>`${role[0].toUpperCase()+role.slice(1)}: ${mine[role]?`your key ${mine[role].keyName}`:labCodex?form[`${role}_model`]?.value||'lab':'lab'}`).join(' · ');
        }
      }
      fetch('/api/codex-quota',{credentials:'same-origin'}).then(response=>response.ok?response.json():null).then(value=>{
        dialogQuota=value;
        if(launchDialog.open)showQuota();
      }).catch(()=>{dialogQuota=null;if(launchDialog.open)showQuota();});
      const requestKey = globalThis.crypto?.randomUUID?.() || `dev-${Date.now()}-${Math.random().toString(16).slice(2)}`;
      let submitting = false;
      function fillOptions(select, values, title, unavailable = () => false) {
        const previous = select.value;
        select.innerHTML = values.map(value => `<option value="${esc(value)}" ${unavailable(value)?'disabled':''}>${esc(title(value))}</option>`).join('');
        if (values.includes(previous)) select.value = previous;
        else select.value = values.find(value => !unavailable(value)) || values[0] || '';
      }
      function taskProfiles() {
        return devProfiles.filter(p => p.suite === form.benchmark.value && fixtureTaskKey(p) === form.task_id.value);
      }
      function selectedProfile() {
        return taskProfiles().find(p => p.robot === form.robot_model.value && p.execution_arm === form.execution_arm.value);
      }
      function syncSeedOptions() {
        if(frankaMode){
          form.seed.disabled=!!forkStart;
          if(forkStart)form.seed.value=String(source.seed);
          // 11-23 (user): no seed control for Franka. The server draws a random seed for every new run and ignores this field.
          return;
        }
        if(forkStart){form.seed.innerHTML=`<option value="${esc(source.seed)}">${esc(source.seed)}</option>`;form.seed.value=String(source.seed);return;}
        const profile=selectedProfile(),v2=profile?.channel==='dev_v2';
        const registered=profile?.rules_profile?profile.seeds:options?.dev_v2?.registered_scene_seeds||[];
        const remote=remoteSeeds(profile,profile?.rules_profile?(profile.seed_options||[]).filter(row=>row.enabled).map(row=>row.seed)
          :v2?(options?.dev_v2?.tasks?.find(t=>t.task_id===profile.task_id)?.seeds||[]):[]);
        if(remote?.length){
          const previous=Number(form.seed.value);
          form.seed.disabled=false;
          form.seed.innerHTML=remote.map(seed=>`<option value="${seed}">Seed ${seed}</option>`).join('');
          form.seed.value=String(remote.includes(previous)?previous:remote[0]);
          form.querySelector('[data-seed-note]').textContent=profile.rules_profile?'':v2?runConfigSeedNote(Number(form.seed.value),registered,form.v2_mode.value,!!options?.dev_v2?.memory):'';
          return;
        }
        const fixedSeed=presetSeed(profile);
        form.seed.disabled=fixedSeed!==null;
        if(fixedSeed!==null){
          form.seed.innerHTML=`<option value="${fixedSeed}">Seed ${fixedSeed}</option>`;
          form.seed.value=String(fixedSeed);
          form.querySelector('[data-seed-note]').textContent='';  // 11-10 (user): no R5 note under the seed
          return;
        }
        if(profile?.rules_profile){
          const previous=Number(form.seed.value);
          form.seed.innerHTML=fixtureSeedOptions(profile);
          form.seed.value=String(profile.seeds.includes(previous)?previous:profile.seeds[0]);
          form.querySelector('[data-seed-note]').textContent='';  // 11-10 (user): no R5 note under the seed
          return;
        }
        const seeds=v2?(options?.dev_v2?.tasks?.find(t=>t.task_id===profile.task_id)?.seeds||Array.from({length:25},(_,i)=>101+i)):[profile?.seed??101];
        const previous=Number(form.seed.value);
        form.seed.innerHTML=runConfigSeedOptions(seeds,registered,form.v2_mode.value,v2&&!!options?.dev_v2?.memory).map(row=>`<option value="${row.seed}">${esc(row.title)}</option>`).join('');
        form.seed.value=seeds.includes(previous)?String(previous):String(v2&&seeds.includes(102)?102:seeds[0]);
        form.querySelector('[data-seed-note]').textContent=v2?runConfigSeedNote(Number(form.seed.value),registered,form.v2_mode.value,!!options?.dev_v2?.memory):'';
      }
      function syncAgentOptions() {
        const reason=agentOptionGate({channel:selectedProfile()?.channel,tier:options?.dev_v2?.budget_tier});
        form.querySelector('[data-agent-reason]').textContent=reason||agentReasonText(keyMode(),{versions:form.max_attempts.value,wall:form.wall_seconds.value,stop:form.quota_stop_percent?.value,source:form.model_source.value});
        // Per agent (Remote) shows this line only when it says why the agent cannot run.
        if(form.classList?.contains('ab-per-agent'))form.querySelector('[data-agent-reason]').hidden=!reason;
        showQuota();
        return reason;
      }
      function updatePreview() {
        fixtureRunMode(selectedProfile(),form.v2_mode);
        const blocked=syncAgentOptions();
        const profile = selectedProfile();
        const bundle=chosenBundle();
        if(!submitting){
          const left=bundle?bundle.tasks.filter(t=>!bundleDone.has(t)).length:0;
          const yes=form.querySelector('[data-start-yes]'),no=form.querySelector('[data-start-no]');
          if(yes)yes.textContent=!bundle?'Start run':left===bundle.tasks.length?`Start ${left} runs`:`Start the other ${left} run${left===1?'':'s'}`;
          if(no)no.textContent=bundle?`Create ${left} runs only`:'Create only';
        }
        if(bundle)form.querySelector('[data-launch-name-preview]').textContent=`${bundle.name}: ${bundle.tasks.length} runs, each named after its task${form.name_suffix.value.trim()?` -- ${form.name_suffix.value.trim()}`:''}`;
        else form.querySelector('[data-launch-name-preview]').textContent = `${taskName(selectedProfile()?.task_id||form.task_id.value)}${form.name_suffix.value.trim()?` -- ${form.name_suffix.value.trim()}`:''}`;
        const iterations = Number(form.max_attempts.value);
        drawBudget();
        form.sdk_calls.value=profile?Number(profile.sdk_call_limit||0)*iterations:0;
        form.querySelector('[data-readonly-sdk-calls]').textContent=form.sdk_calls.value;
        form.querySelector('[data-robot-time]').textContent=profile?`${Math.round(Number(profile.attempt_wall_seconds)/60)} min`:'';
        form.querySelector('[data-robot-summary]').textContent=frankaMode?'PandaOmron · one arm + mobile base · 3 scenes per submission':profile?`${profile.robot} · ${armNames[profile.execution_arm]?.toLowerCase()||profile.execution_arm}`:'';
        // A Remote host with time-share has no time limit; the field keeps its nominal value and says so.
        form.querySelector('[data-wall-description]').textContent=limits.noTimeLimit?'':`${hoursText(Number(form.wall_seconds.value))} · stored in seconds`;
        updateLimitsNote(form);
        const stopLabel=form.querySelector('[data-quota-stop-label]');
        if(stopLabel)stopLabel.textContent=form.quota_stop_percent.value;
        updateSummary();
        const bundleOff=bundle&&!bundleProfiles(bundle).every(p=>p?.enabled);
        for(const button of form.querySelectorAll('button[type=submit]'))button.disabled=submitting||!profile?.enabled||!budget.valid||!!blocked||!!fork&&!fork.ready()||!!bundleOff;
        // A blocked continuation cannot move past the source step either.
        const nextStep=form.querySelector('[data-wizard-next]');if(nextStep&&fork)nextStep.disabled=!fork.ready();
        window.Lobby.syncJoin(form,profile);
        syncSeedOptions();
        renderTaskPicker();
        fork?.lock();
      }
      // 05: lowered limits get a Reduced budget mark; anything above the envelope is blocked here and by the server.
      let budget=agentBudgetCheck(limits.defaultVersions??limits.versions,limits.wall,limits);
      function drawBudget() {
        budget=agentBudgetCheck(form.max_attempts.value,form.wall_seconds.value,limits);
        const versions=Number(form.max_attempts.value),wall=Number(form.wall_seconds.value);
        const lowered=budget.valid&&(versions<(limits.defaultVersions??limits.versions)||wall<limits.wall);
        form.querySelector('[data-reduced-chip="versions"]').hidden=!(lowered&&versions<(limits.defaultVersions??limits.versions));
        form.querySelector('[data-reduced-chip="wall"]').hidden=!(lowered&&wall<limits.wall);
        form.querySelectorAll('[data-limit-error]').forEach(node=>{
          const text=budget.errors[node.dataset.limitError]||'';
          node.textContent=text;node.hidden=!text;node.closest('label').classList.toggle('ab-limit-bad',!!text);
        });
        form.querySelector('[data-reduced-note]').hidden=!lowered;
        if(lowered)form.querySelector('[data-reduced-text]').textContent=`${versions} of ${limits.defaultVersions??limits.versions} versions · ${wall/3600} of ${hoursText(limits.wall)}.`;
        form.querySelector('[data-official-budget]').hidden=!(budget.valid&&!lowered)||!limits.note;
      }
      function updateSummary() {
        const profile=selectedProfile(),preview=form.querySelector('[data-launch-preview]');
        if(!profile){preview.textContent='';return;}
        // 11-24 (user): the Franka form says it all above; no summary line at the bottom (a reduced budget is noted next to it).
        // A bundle is the exception: the footer says which bundle the button starts.
        const bundle=chosenBundle();
        if(frankaMode&&bundle){preview.hidden=false;preview.textContent=`${bundle.name}: ${bundle.tasks.length} runs, one per task.`;return;}
        if(frankaMode){preview.textContent='';preview.hidden=true;return;}
        preview.hidden=false;
        const mine=keys.summary();
        const label=(role,lab)=>mine[role]?`${mine[role].model} (your key ${mine[role].keyName}${mine[role].thinking?` · thinking ${mine[role].thinking}`:''}${mine[role].textOnly?' · no images':''})`:labCodex&&labCodex.models.includes(lab)?`${lab} (Lab Codex · reasoning ${labCodex.reasoning_effort||'high'})`:lab;
        const base=frankaMode?`PandaOmron · one arm + mobile base · 3 random scenes per submission · up to ${form.max_attempts.value} versions · ${form.help_count.value} help requests`:runConfigSummary({robot:profile.robot,arm:'both arms',seed:form.seed.value,layout:profile.layout_id??11,
          style:profile.style_id??34,versions:form.max_attempts.value,help:form.help_count.value});
        preview.textContent=base.replace(' · up to ','\nUp to ')+` · Agent · Dev ${label('dev',form.dev_model.value)} · Eval ${label('eval',form.eval_model.value)}${mine.advisor||labCodex?` · Advisor ${label('advisor',form.advisor_model?.value||'')}`:''}${budget.reduced?`\nREDUCED BUDGET · ${form.max_attempts.value} of ${limits.versions} versions · ${Number(form.wall_seconds.value)/3600} of ${hoursText(limits.wall)} · not directly comparable with the official 10-version results`:''}`;
      }
      function syncProfile() {
        const profile = selectedProfile();
        fixtureRunMode(profile,form.v2_mode);
        form.classList.toggle('ab-v2-profile',profile?.channel==='dev_v2');
        showQuota();
        form.v2_policy.value=options.dev_v2.bridge_schema?'full_trace_aware_attention_planner':'autonomous';
        // Remote is where people come to step in when the robot asks, so it starts interactive with help on.
        if(root.dataset.remote==='1'){
          if([...form.v2_mode.options].some(o=>o.value==='interactive'))form.v2_mode.value='interactive';
          if([...form.v2_policy.options].some(o=>o.value==='reactive_help'))form.v2_policy.value='reactive_help';
        }
        syncPolicyCards(form);
        // Every task starts from the official budget; later edits (a lowered budget) are the user's and stay until the task changes.
        form.max_attempts.value=limits.defaultVersions??limits.versions;form.wall_seconds.value=limits.wall;form.help_count.value=limits.help;
        syncSeedOptions();
        // Remote defaults to seed 101: every Remote task has a real run solved on it, while 102 failed its scene contract on the qifei host (11-08).
        const firstSeed=frankaMode?String(options.dev_v2.franka.seed):root.dataset.remote==='1'?'101':'102';
        if([...(form.seed.options||[])].some(o=>o.value===firstSeed))form.seed.value=firstSeed;
        form.attempt_wall_seconds.value = profile?.attempt_wall_seconds ?? '';
        form.querySelector('#ab-launch-message').textContent = '';
        updatePreview();
      }
      function syncArm() {
        const profiles = taskProfiles().filter(p => p.robot === form.robot_model.value);
        fillOptions(form.execution_arm,[...new Set(profiles.map(p => p.execution_arm))],arm => armNames[arm] || arm,
          arm => !profiles.some(p => p.execution_arm === arm && p.enabled));
        syncProfile();
      }
      function syncTask() {
        const profiles = taskProfiles();
        fillOptions(form.robot_model,[...new Set(profiles.map(p => p.robot))],model => model,
          model => !profiles.some(p => p.robot === model && p.enabled));
        syncArm();
      }
      function syncBenchmark() {
        const previous=form.task_id.value;
        form.task_id.innerHTML=fixtureTaskOptions(newRunProfiles(devProfiles.filter(p=>p.suite===form.benchmark.value),sourceProfile));
        if([...form.task_id.options].some(o=>o.value===previous))form.task_id.value=previous;
        syncTask();
        renderTaskPicker(true);
      }
      // Task picker: cards drive the hidden Task select and the Seed select, which stay the form's values.
      // 11-25 (user): a fresh Franka New run starts on the Easy bundle; fork, Run again and a linked configuration do not offer bundles.
      const bundleOffer=frankaMode&&!forkStart&&!repeat&&!linkedConfiguration;
      const picker={tab:'all',query:'',manifest:null,html:'',bundle:null};
      const bundleDone=new Map();  // task -> the created run, kept across presses of Start 5 runs
      const chosenBundle=()=>bundleOffer&&picker.bundle?TASK_BUNDLES.find(b=>b.id===picker.bundle)||null:null;
      const bundleProfiles=bundle=>bundle.tasks.map(t=>devProfiles.find(p=>p.task_id===t));
      function cardSeeds(value) {
        if(frankaMode)return [Number(form.seed.value)];
        const matching=devProfiles.filter(p=>p.suite===form.benchmark.value&&fixtureTaskKey(p)===value);
        const profile=matching.find(p=>p.enabled)||matching[0];
        if(!profile)return [];
        const v2=profile.channel==='dev_v2',enabled=(profile.seed_options||[]).filter(row=>row.enabled).map(row=>row.seed);
        const remote=remoteSeeds(profile,profile.rules_profile?enabled:v2?(options?.dev_v2?.tasks?.find(t=>t.task_id===profile.task_id)?.seeds||[]):[]);
        if(remote?.length)return remote;
        const fixed=presetSeed(profile);
        if(fixed!==null)return [fixed];
        if(profile.rules_profile)return enabled;
        return v2?(options?.dev_v2?.tasks?.find(t=>t.task_id===profile.task_id)?.seeds||Array.from({length:25},(_,i)=>101+i)):[profile.seed??101];
      }
      function pickerCards() {
        const opts=[...form.task_id.options].map(o=>({value:o.value,label:o.textContent,group:o.parentElement?.tagName==='OPTGROUP'?o.parentElement.label:'',seeds:cardSeeds(o.value)}));
        if(frankaMode)for(const opt of opts){const p=devProfiles.find(p=>p.task_id===opt.value);opt.family=p?.family;opt.family_label=p?.family_label;}
        return taskPickerCards(opts,picker.manifest);
      }
      function renderTaskPicker(toolbar=false) {
        if(forkStart)return;
        const box=form.querySelector('[data-task-picker]');
        if(!box)return;
        const cards=pickerCards();
        // 11-25 (user: "just bundles, atomic, ... without the all"): Franka opens on Bundles when bundles are offered,
        // otherwise on the chosen task's own tab.
        if(frankaMode&&picker.tab==='all'&&cards.length){
          picker.tab=bundleOffer&&picker.bundle?'bundles':familyTab(cards.find(c=>c.value===form.task_id.value)?.family||cards[0].family);toolbar=true;
        }
        if(toolbar||!box.querySelector('[data-task-search]')){
          box.querySelector('[data-task-toolbar]').innerHTML=taskPickerToolbarHtml(cards,picker.tab,bundleOffer?taskPickerBundles(cards,'all','').length:0,frankaMode);
          box.querySelector('[data-task-search]').value=picker.query;
        } else box.querySelectorAll('[data-task-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.taskTab===picker.tab)));
        const seed=Number(form.seed.value);
        const visible=cards.filter(c=>taskPickerMatches(c,picker.tab,picker.query));  // 11-11 (user): only the tab's own tasks
        const bundles=bundleOffer?taskPickerBundles(cards,picker.tab,picker.query):[];
        const listedBundle=bundles.find(b=>b.id===picker.bundle);
        const showSeed=c=>c.value===form.task_id.value&&c.seeds.includes(seed)?seed:(c.seeds.find(s=>c.pictures.has(s))??c.seeds[0]??null);
        picker.rest=listedBundle?`bundle:${listedBundle.id}`:(visible.find(c=>c.value===form.task_id.value)||visible[0])?.value||form.task_id.value;  // shown when the pointer leaves the list
        const pointedBundle=bundles.find(b=>`bundle:${b.id}`===picker.preview)||(!visible.some(c=>c.value===picker.preview)&&listedBundle)||null;
        const previewed=visible.find(c=>c.value===picker.preview)||visible.find(c=>c.value===form.task_id.value)||visible[0];
        picker.showSeed=showSeed;
        const seedOptions=[...(form.seed.options||[])].filter(o=>!o.disabled).map(o=>Number(o.value));
        // Remote: the seed is fixed per task, so there is nothing to choose and no seed chips.
        const chips=frankaMode||root.dataset.remote==='1'&&seedOptions.length<=1?'':taskSeedChipsHtml(seedOptions,form.seed.value,form.seed.disabled);
        picker.chips=chips;
        const html=visible.length||bundles.length?`<div class="tp-list" role="radiogroup" aria-label="Task">${taskListGroupsHtml(visible,form.task_id.value,bundles,picker.bundle)}</div><div class="tp-preview" data-task-preview aria-live="polite">${pointedBundle?bundlePreviewHtml(pointedBundle,cards,showSeed):previewed?taskPreviewHtml(previewed,showSeed(previewed),previewed.value===form.task_id.value?picker.chips:''):''}</div>`
          :'<p class="tp-empty">No task matches. Clear the search or choose All.</p>';
        if(html+chips===picker.html)return;
        picker.html=html+chips;
        const grid=box.querySelector('[data-task-cards]'),focused=document.activeElement?.closest?.('[data-task-card],[data-task-seed]');
        const refocus=focused&&box.contains(focused)?(focused.dataset.taskCard!=null?`[data-task-card="${CSS.escape(focused.dataset.taskCard)}"]`:`[data-task-seed="${CSS.escape(focused.dataset.taskSeed)}"]`):null;
        grid.innerHTML=html;
        box.querySelector('[data-task-seeds]').innerHTML='';  // the chips live inside the chosen task's preview
        // A picture that fails to load becomes a text card with the reason, never a broken image.
        grid.querySelectorAll('[data-tp-img]').forEach(img=>img.addEventListener('error',()=>{
          const holder=img.closest('.tp-pic');if(!holder)return;
          holder.classList.add('tp-nopic');holder.querySelector('svg')?.remove();
          const note=document.createElement('span');note.textContent=`Picture could not load (${img.getAttribute('src')})`;img.replaceWith(note);
        },{once:true}));
        if(refocus)box.querySelector(refocus)?.focus();
        steadyTaskPreview(visible,showSeed,bundles.map(b=>bundlePreviewHtml(b,cards,showSeed)));
      }
      // 11-10 flicker fix: preload each listed task's pictures and keep the preview column as tall as the tallest
      // listed task's card, so pointing at another task never moves the list. 11-11 (user): the card itself fits
      // its own text (no empty box under a short task); on a phone (one column) nothing is reserved.
      function steadyTaskPreview(visible,showSeed,extra=[]) {
        const box=form.querySelector('[data-task-preview]');if(!box||!box.clientWidth)return;  // hidden form: nothing to measure
        const pages=[...extra,...visible.map(c=>taskPreviewHtml(c,showSeed(c),c.value===form.task_id.value?picker.chips||'':''))];
        pages.forEach(html=>taskPictureSources(html).forEach(loadTaskPicture));
        const measure=document.createElement('div');
        measure.style.cssText=`position:absolute;visibility:hidden;pointer-events:none;left:-10000px;top:0;width:${box.clientWidth}px`;
        measure.innerHTML=pages.map(html=>html.replace(/<img [^>]*>/g,'')).join('');
        box.style.removeProperty('--tp-preview-min');box.appendChild(measure);
        const tallest=Math.max(0,...[...measure.querySelectorAll('.tp-body')].map(b=>b.offsetHeight));
        measure.remove();
        const card=box.querySelector('[data-task-preview-card]'),body=card?.querySelector('.tp-body');
        if(tallest&&card&&body)box.style.setProperty('--tp-preview-min',`${card.offsetHeight-body.offsetHeight+tallest}px`);
      }
      // 11-11 (user): a family tab lists only its own tasks; the chosen task is no longer kept in the list. When
      // the tab does not hold the chosen task, its first task becomes the chosen one, so the highlighted row, the
      // preview and what will run agree. A search only filters (typing never changes the choice: each letter
      // would pick a different task); while the chosen task is filtered out, the first match is previewed.
      function pickFirstListed() {
        const listed=pickerCards().filter(c=>taskPickerMatches(c,picker.tab,picker.query));
        if(listed.length&&!listed.some(c=>c.value===form.task_id.value)){
          form.task_id.value=listed[0].value;
          form.task_id.dispatchEvent(new Event('change',{bubbles:true}));
        }
        renderTaskPicker();
      }
      form.querySelector('[data-task-picker]')?.addEventListener('click',event=>{
        const card=event.target.closest('[data-task-card]'),tab=event.target.closest('[data-task-tab]'),chip=event.target.closest('[data-task-seed]');
        const bundleItem=event.target.closest('[data-task-bundle]');
        if(bundleItem){
          // The bundle's first task becomes the form's task, so everything that follows the task keeps working.
          const bundle=TASK_BUNDLES.find(b=>b.id===bundleItem.dataset.taskBundle);if(!bundle)return;
          picker.bundle=bundle.id;picker.html='';
          if(form.task_id.value!==bundle.tasks[0]){form.task_id.value=bundle.tasks[0];form.task_id.dispatchEvent(new Event('change',{bubbles:true}));}
          else updatePreview();
        } else if(card&&(form.task_id.value!==card.dataset.taskCard||picker.bundle)){
          const same=form.task_id.value===card.dataset.taskCard;
          picker.bundle=null;picker.html='';
          form.task_id.value=card.dataset.taskCard;
          if(same)updatePreview();else form.task_id.dispatchEvent(new Event('change',{bubbles:true}));
        } else if(tab){
          const t=tab.dataset.taskTab,cleared=t!=='all'&&t!=='bundles'&&!!picker.bundle;
          if(cleared){picker.bundle=null;picker.html='';}
          picker.tab=t;
          // The Bundles tab chooses the Easy bundle when no bundle is chosen yet.
          if(t==='bundles'&&!picker.bundle){
            const b=TASK_BUNDLES[0];picker.bundle=b.id;picker.html='';
            if(form.task_id.value!==b.tasks[0]){form.task_id.value=b.tasks[0];form.task_id.dispatchEvent(new Event('change',{bubbles:true}));}else updatePreview();
            renderTaskPicker();
          } else {pickFirstListed();if(cleared)updatePreview();}
        }
        else if(chip&&!chip.disabled&&form.seed.value!==chip.dataset.taskSeed){
          form.seed.value=chip.dataset.taskSeed;
          form.seed.dispatchEvent(new Event('change',{bubbles:true}));
        }
      });
      // Pointing at (or tabbing to) a task previews it; leaving the list returns to the chosen task.
      const previewTask=value=>{
        const box=form.querySelector('[data-task-preview]');if(!box||!picker.manifest&&!frankaMode)return;
        const cards=pickerCards(),bundle=String(value).startsWith('bundle:')?TASK_BUNDLES.find(b=>`bundle:${b.id}`===value):null;
        const card=bundle?null:cards.find(c=>c.value===value);if(!card&&!bundle)return;
        picker.preview=value;  // set first, so a slower earlier request never swaps in after this one
        if(box.firstElementChild?.dataset.taskPreviewCard===value)return;
        const html=bundle?bundlePreviewHtml(bundle,cards,picker.showSeed||(()=>null)):taskPreviewHtml(card,picker.showSeed?picker.showSeed(card):null,value===form.task_id.value?picker.chips||'':'');
        const swap=()=>{if(picker.preview===value&&box.isConnected)box.innerHTML=html;};
        // Keep the current card until the new pictures are decoded; a failed picture still swaps (its error card shows).
        Promise.all(taskPictureSources(html).map(loadTaskPicture)).then(swap);
      };
      const pointedItem=event=>event.target.closest?.('.tp-item[data-task-card],.tp-item[data-task-bundle]');
      const itemValue=item=>item.dataset.taskBundle?`bundle:${item.dataset.taskBundle}`:item.dataset.taskCard;
      form.querySelector('[data-task-picker]')?.addEventListener('pointerover',event=>{const item=pointedItem(event);if(item)previewTask(itemValue(item));});
      form.querySelector('[data-task-picker]')?.addEventListener('focusin',event=>{const item=pointedItem(event);if(item)previewTask(itemValue(item));});
      form.querySelector('[data-task-picker]')?.addEventListener('pointerleave',()=>{picker.preview=null;previewTask(picker.rest||form.task_id.value);});
      // 11-10 (user, design C): pointing at a step shows only that step on the picture.
      const showStep=(card,k)=>{
        if(!card)return;if(k)card.dataset.step=k;else delete card.dataset.step;
        card.querySelectorAll('[data-tp-mark]').forEach(g=>g.classList.toggle('is-on',g.dataset.tpMark===k));
        card.querySelectorAll('[data-tp-step]').forEach(e=>e.classList.toggle('is-on',e.dataset.tpStep===k));
      };
      form.querySelector('[data-task-picker]')?.addEventListener('pointerover',event=>{const step=event.target.closest?.('[data-tp-step]');if(step)showStep(step.closest('.tp-preview-card'),step.dataset.tpStep);});
      form.querySelector('[data-task-picker]')?.addEventListener('pointerout',event=>{
        const step=event.target.closest?.('[data-tp-step]');if(!step||event.relatedTarget?.closest?.('[data-tp-step]'))return;
        showStep(step.closest('.tp-preview-card'),null);
      });
      // 11-10 (user): leaving a task row shows the chosen task again at once, unless the pointer went to another row.
      form.querySelector('[data-task-picker]')?.addEventListener('pointerout',event=>{
        const from=event.target.closest?.('.tp-item[data-task-card],.tp-item[data-task-bundle]');if(!from)return;
        const to=event.relatedTarget?.closest?.('.tp-item[data-task-card],.tp-item[data-task-bundle]');if(to===from||to)return;
        picker.preview=null;previewTask(picker.rest||form.task_id.value);
      });
      form.querySelector('[data-task-picker]')?.addEventListener('input',event=>{
        if(!event.target.matches('[data-task-search]'))return;
        event.stopPropagation();  // Typing a search is not a configuration change.
        picker.query=event.target.value;renderTaskPicker();
      });
      form.querySelector('[data-task-picker]')?.addEventListener('keydown',event=>{
        // Arrow keys move between cards like a radio group; Enter/Space press the focused button.
        const card=event.target.closest?.('[data-task-card],[data-task-bundle]');
        if(!card||!['ArrowRight','ArrowDown','ArrowLeft','ArrowUp'].includes(event.key))return;
        const all=[...form.querySelectorAll('.tp-item[data-task-card],.tp-item[data-task-bundle]')],i=all.indexOf(card);
        const next=all[(i+(event.key==='ArrowRight'||event.key==='ArrowDown'?1:-1)+all.length)%all.length];
        if(next){event.preventDefault();next.focus();}
      });
      (frankaMode?loadFrankaTaskPickerManifest():loadTaskPickerManifest()).then(manifest=>{picker.manifest=manifest;picker.html='';renderTaskPicker(true);
        if(forkStart||frankaMode)return;
        // 11-10 (user): one seed control. The picker's seed chips drive the form's seed select, so the old
        // "Scene seed" dropdown is hidden (it still submits) and its note moves under the chips.
        const seedField=form.seed.closest('label'),note=form.querySelector('[data-seed-note]'),box=form.querySelector('[data-task-picker]');
        if(seedField)seedField.hidden=true;
        if(note&&box){note.classList.add('tp-seed-note');box.append(note);}
      }).catch(error=>{
        const box=form.querySelector('[data-task-picker-error]');
        if(box){box.hidden=false;box.textContent=`Task pictures could not load: ${error?.message||String(error)}. Tasks are listed as text.`;}
      });
      fillOptions(form.benchmark,[...new Set(devProfiles.map(p=>p.suite))],suite=>benchmarkNames[suite]||suite);
      syncBenchmark();
      if (sourceProfile) {
        form.benchmark.value = sourceProfile.suite;
        syncBenchmark();
        form.task_id.value = fixtureTaskKey(sourceProfile);
        syncTask();
        form.robot_model.value = sourceProfile.robot;
        syncArm();
        form.execution_arm.value = sourceProfile.execution_arm;
        syncProfile();
        if(frankaMode||[...(form.seed.options||[])].some(option=>Number(option.value)===source.seed))form.seed.value=String(source.seed);
      }
      if(bundleOffer){
        const easy=TASK_BUNDLES[0];
        if(bundleProfiles(easy).every(Boolean)){picker.bundle=easy.id;picker.tab='bundles';picker.html='';form.task_id.value=easy.tasks[0];syncTask();renderTaskPicker(true);}
      }
      if(repeat && sourceProfile) {
        const set=(name,value)=>{if(value!=null)form[name].value=String(value);};
        const pick=(name,value)=>{if([...form[name].options].some(option=>option.value===value))form[name].value=value;};
        set('v2_mode',repeat.mode);
        syncSeedOptions();
        if(frankaMode||[...(form.seed.options||[])].some(option=>Number(option.value)===repeat.seed))set('seed',repeat.seed);
        pick('v2_policy',repeat.policy);
        set('model_source',repeat.modelSource);
        if(repeat.modelSource==='parcc')keys.labSource('parcc',{dev:repeat.devModel,eval:repeat.evalModel,advisor:repeat.advisorModel});
        else {pick('dev_model',repeat.devModel);pick('eval_model',repeat.evalModel);pick('advisor_model',repeat.advisorModel);}
        set('help_count',repeat.help);
        if(repeat.agentLimits){set('max_attempts',repeat.agentLimits.versions);set('wall_seconds',repeat.agentLimits.wall_seconds);}
        set('goal_id',repeat.goalId);set('name_suffix',repeat.nameSuffix);
        updatePreview();showQuota();
      }
      form.benchmark.addEventListener('change',syncBenchmark);
      if(forkStart){fork=forkPanel(form,{...forkStart,source,profile:sourceProfile,reason:sourceUnavailable},updatePreview);updatePreview();}
      form.task_id.addEventListener('change',syncTask);
      form.robot_model.addEventListener('change',syncArm);
      form.execution_arm.addEventListener('change',syncProfile);
      bindSliders(form);
      syncPolicyCards(form);
      // 11-29 ("You or the agent, anytime"): a person writes to the robot, so the run cannot be "AI only" (a frozen comparison
      // nobody steps into). Picking Anytime moves Who answers help to "You first, then AI"; picking AI only moves an Anytime
      // run back to "Agent asks when stuck".
      const pickHelp=value=>{const r=form.querySelector(`[name="help_mode"][value="${value}"]`);if(r&&!r.checked){r.checked=true;syncHelpMode(form,'help');}};
      form.addEventListener('change',event=>{
        if(event.target.name==='help_mode'&&event.target.value==='ai'&&form.v2_policy.value==='shared_help'&&[...form.v2_policy.options].some(o=>o.value==='agent_initiated_help')){
          form.v2_policy.value='agent_initiated_help';syncPolicyCards(form);form.v2_policy.dispatchEvent(new Event('change',{bubbles:true}));return;}
        if(!event.target.matches('[data-policy-card]'))return;
        form.v2_policy.value=event.target.value;
        if(event.target.value==='shared_help')pickHelp('human_first');
        syncPolicyCards(form);
        form.v2_policy.dispatchEvent(new Event('change',{bubbles:true}));
      });
      form.querySelector('[data-random-scene-seed]')?.addEventListener('click',()=>{
        form.seed.value=String(randomSceneSeed());
        form.seed.dispatchEvent(new Event('input',{bubbles:true}));
        form.seed.dispatchEvent(new Event('change',{bubbles:true}));
      });
      form.addEventListener('input',updatePreview);
      form.addEventListener('change',updatePreview);
      form.model_source.addEventListener('change',showQuota);
      form.addEventListener('ab-keys-change',showQuota);
      // The browser fires input, then change, for one choice. The form's own input listener repaints this row from the
      // radios, so the choice has to reach the radios in the input phase (the select's listener runs before the form's);
      // otherwise drawSource writes the old value back before change is ever seen. Both events apply it, once.
      const chooseSource=event=>{
        const value=event.target.value,radio=name=>form.querySelector(`[data-keys-mode][value="${name}"]`);
        if(value==='codex'||value==='parcc'){
          if(form.model_source.value!==value){form.model_source.value=value;form.model_source.dispatchEvent(new Event('change',{bubbles:true}));}
          const lab=radio('lab');
          if(lab&&!lab.checked){lab.checked=true;lab.dispatchEvent(new Event('change',{bubbles:true}));}
        }else{
          const pick=radio(value);
          if(pick&&!pick.disabled&&!pick.checked){pick.checked=true;pick.dispatchEvent(new Event('change',{bubbles:true}));}
        }
        showQuota();
      };
      form.querySelector('[data-keys-source]').addEventListener('input',chooseSource);
      form.querySelector('[data-keys-source]').addEventListener('change',chooseSource);
      form.v2_mode.addEventListener('change',()=>{
        syncHelpMode(form,'mode');
        syncSeedOptions();
        updatePreview();
      });
      form.addEventListener('change',event=>{if(event.target.name==='help_mode')syncHelpMode(form,'help');});
      syncHelpMode(form,'mode');
      for(const button of form.querySelectorAll('[data-start-no],[data-start-yes]')){
        button.addEventListener('click',()=>{form.v2_start.value=button.hasAttribute('data-start-yes')?'yes':'no';});
      }
      form.addEventListener('submit',async event => {
        event.preventDefault();
        // Only an explicit Create only submission may skip starting; Remote hides that action.
        const start=window.Lobby.enabled||!event.submitter?.hasAttribute('data-start-no');
        form.v2_start.value=start?'yes':'no';
        const profile = selectedProfile();
        if (submitting || !profile?.enabled || !form.reportValidity()) return;
        submitting = true;
        updatePreview();
        // Creating a run checks the task, the scene and the models first, which can take several seconds.
        const startButton=form.querySelector('[data-start-yes]'),startLabel=startButton?.textContent;
        if(startButton)startButton.textContent='Starting…';
        const bundle=chosenBundle();
        form.querySelector('#ab-launch-message').textContent=bundle?`Starting the ${bundle.name}. Each run checks its task, its scene and the models; this can take up to a minute per run.`:'Starting your run. Checking the task, the scene and the models; this can take up to a minute.';
        const starting=launchStartAnimation(launchDialog);
        try {
          if(!budget.valid)throw new Error(Object.values(budget.errors)[0]);
          let selection={request_key:requestKey,tasks:[profile.task_id],seeds:[Number(form.seed.value)],policies:[form.v2_policy.value],mode:form.v2_mode.value,
            help_budget:Number(form.help_count.value),goal_key:form.goal_id.value};
          if(frankaMode)selection.embodiment='franka';
          if(!frankaMode&&profile.rules_profile)selection.rules_profile=profile.rules_profile;
          selection=agentLaunchSelection(selection,{limits:budget.limits,devModel:form.dev_model.value,evalModel:form.eval_model.value,advisorModel:form.advisor_model?.value,channel:profile.channel,tier:options?.dev_v2?.budget_tier});
          if(fork){
            if(!fork.ready())throw new Error('A check failed for this submission; see Checks.');
            selection.fork=fork.request();
          }
          // 11-21 (user): the Arm motion choice is gone; every new run uses long moves.
          selection.arm_motion='long';
          const helpMode=form.querySelector('[name="help_mode"]:checked')?.value;
          if(helpMode&&selection.dev_mode==='agent')selection.help_mode=selection.mode==='interactive'?helpMode:'ai';
          const provider=keys.selection();if(provider)selection.agent_provider=provider;
          if(form.name_suffix.value.trim()&&options?.dev_v2?.bridge_schema!=='main-dev-v3')selection.name_suffix=form.name_suffix.value.trim();
          const demo=window.Lobby.enabled&&window.Lobby.snap?.demo;
          const send=async chosen=>{
            if(demo){
              const made=await Lobby.send('/api/lobby/runs',{task_key:chosen.tasks[0],strategy:'reactive_help',dev_source:Lobby.devSource(provider,form.model_source.value),share_replies:true});
              if(!made.ok)throw new Error(Lobby.errorText(made.value));
              return {demo:true,experiment_id:made.value.experiment_id};
            }
            const response = await controlFetch('/api/dev-v2/experiments',{method:'POST',headers:{'Content-Type':'application/json','X-Attention-Token':root.dataset.controlToken || ''},body:JSON.stringify({selection:chosen,start})});
            const result = await response.json();
            if (!response.ok) throw new Error(providerErrorText(result)||`HTTP ${response.status}`);
            return result;
          };
          let result;
          if(bundle){
            const foot=()=>launchDialog.querySelector('.ab-start-foot span');
            const runs=bundleRunRequests(selection,bundle,requestKey,bundleDone);
            try {
              await startBundleRuns(runs,{done:bundleDone,send,progress:run=>{
                const text=`${start?'Starting':'Creating'} run ${run.position} of ${bundle.tasks.length}: ${taskName(run.task)}…`;
                form.querySelector('#ab-launch-message').textContent=text;if(foot())foot().textContent=text;
              }});
            } catch(error) {
              const started=bundle.tasks.filter(t=>bundleDone.has(t)),failed=bundle.tasks.find(t=>!bundleDone.has(t));
              const list=started.map(t=>`${bundle.tasks.indexOf(t)+1} (${taskName(t)})`).join(', ');
              const left=bundle.tasks.length-started.length;
              throw new Error(`${started.length?`Runs ${list} ${start?'started':'were created'}. `:''}Run ${bundle.tasks.indexOf(failed)+1} (${taskName(failed)}) did not ${start?'start':'get created'}: ${String(error?.message||error).replace(/\.?$/,'.')} Press the button again to ${start?'start':'create'} the other ${left} run${left===1?'':'s'}; the runs above are not started twice.`,{cause:'bundle'});
            }
            result=bundleDone.get(bundle.tasks[0]);
            toast(start?`Started the ${bundle.name}: ${bundle.tasks.length} runs. Runs wait in line when all run slots are taken.`:`Created the ${bundle.name}: ${bundle.tasks.length} runs.`,'info');
          } else result=await send(selection);
          if(result.demo){keys.clearSecrets();await starting.ready();starting.stop();launchDialog.close();lastRendered='';await refresh().then(()=>Lobby.open(result.experiment_id));return;}
          keys.clearSecrets();
          await starting.ready();
          // Remote: the new run is drawn only once the lobby knows it, or 02 offers no Stop to someone already in line.
          if(window.Lobby.enabled)await Lobby.refresh();
          selectedDev = 'v2-'+result.cells[0].key;
          linkedSource = null;
          linkedConfiguration = null;
          pendingLaunch = null;
          stored('attention.pending-launch',pendingLaunch);
          selectedRun = null;
          const url = new URL(location.href);
          url.searchParams.delete('run');
          url.searchParams.set('dev',selectedDev);
          url.hash=`exp=${result.experiment_id}`;
          history.replaceState(null,'',url);
          starting.stop();
          launchDialog.close();
          lastRendered = '';
          await refresh();
        } catch (error) {
          starting.stop();  // the error text below must be readable
          submitting = false;
          form.querySelector('#ab-launch-message').textContent = launchCreationError(error);
          if(startButton)startButton.textContent=startLabel;
          updatePreview();
        }
      });
      launchDialog.showModal();
    }));
  }

  // 11-12 (user picked "E"): while a run is being created the whole screen shows the cover's large type, one word at a
  // time. The server checks task, scene and models in one request and reports no steps, so the words only take turns;
  // READY is shown once the request has really succeeded. The clock is real elapsed time.
  function launchStartAnimation(dialog) {
    const layer=document.createElement('div');
    layer.className='ab-start-anim';layer.setAttribute('role','status');layer.setAttribute('aria-label','Starting your run');
    layer.innerHTML='<div class="ab-start-pre" aria-hidden="true">CHECKING THE</div><div class="ab-start-word" aria-hidden="true"></div><div class="ab-start-rule" aria-hidden="true"><i></i></div><div class="ab-start-foot"><span>Starting your run · this can take up to a minute</span><b data-start-clock>00:00</b></div>';
    dialog.append(layer);
    const word=layer.querySelector('.ab-start-word'),pre=layer.querySelector('.ab-start-pre'),clock=layer.querySelector('[data-start-clock]'),began=Date.now();
    const show=(text,ready)=>{word.innerHTML=[...text].map((ch,i)=>`<span style="--i:${i}">${ch}</span>`).join('');layer.dataset.ready=ready?'1':'0';if(ready)pre.textContent='YOUR RUN IS';};
    const words=['TASK','SCENE','MODELS'];let index=0;show(words[0],false);
    const turn=setInterval(()=>{index=(index+1)%words.length;show(words[index],false);},2600);
    const tick=setInterval(()=>{const s=Math.floor((Date.now()-began)/1000);clock.textContent=`${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`;},500);
    const stop=()=>{clearInterval(turn);clearInterval(tick);layer.remove();};
    return {stop,ready:()=>{clearInterval(turn);show('READY',true);return new Promise(done=>setTimeout(done,650));}};
  }

  function sessionKey(session) {
    return `${session.session_id || ''}|${session.agent_id || ''}`;
  }

  function hasHint(session) {
    return (session.log || []).some(item => item && typeof item === 'object' && item.role === 'user');
  }

  function mergeSessions() {
    const byKey = new Map();
    sessionHistory.forEach(item => byKey.set(sessionKey(item), item));
    const activeGraph = (graphOverride || orchestrator?.graph) === orchestrator?.graph;
    (activeGraph ? orchestrator?.live_sessions || [] : []).forEach(item => {
      if (item.in_progress || !byKey.has(sessionKey(item))) byKey.set(sessionKey(item), item);
    });
    sessions = [...byKey.values()].sort((a, b) => {
      const aTime = typeof a.timestamp === 'number' ? a.timestamp * 1000 : Date.parse(a.timestamp || '') || 0;
      const bTime = typeof b.timestamp === 'number' ? b.timestamp * 1000 : Date.parse(b.timestamp || '') || 0;
      return bTime - aTime;
    });
  }

  function filteredSessions() {
    return sessions.filter(session => {
      if (runFilter === 'current') {
        if (orchestrator?.run_id && session.run_id) {
          if (session.run_id !== orchestrator.run_id) return false;
        } else if (!session.in_progress) return false;
      }
      if (sessionFilter === 'hint') return hasHint(session);
      return sessionFilter === 'all' || session.agent_type === sessionFilter;
    });
  }

  function sessionPanel() {
    const graph = graphOverride || orchestrator?.graph || '';
    const filtered = filteredSessions();
    const groups = new Map();
    filtered.forEach(session => {
      const target = session.target || 'default';
      if (!groups.has(target)) groups.set(target, []);
      groups.get(target).push(session);
    });
    const status = orchestrator ? `GRAPH ${graph} · ${filtered.length} / ${sessions.length} SESSIONS${orchestratorError ? ' · ' + orchestratorError : ''}` : orchestratorError;
    return `<section class="panel ab-sessions" id="ab-sessions"><div class="panel-title"><h3>Agent sessions</h3><span>${esc(status)}</span></div>
      <p class="minor">Developer sessions are available to operators and are excluded from AdvisorProxy request evidence. Historical Human Hints do not automatically become Attention inbox requests.</p>
      <form class="ab-graph-form" id="ab-graph-form"><label>SKILL GRAPH <input name="graph" value="${esc(graph)}" pattern="[A-Za-z0-9][A-Za-z0-9_-]*" maxlength="128" aria-label="Skill graph name"></label><button type="submit">View graph</button></form>
      <div class="ab-session-toolbar" aria-label="Session filters">
        ${['all', 'dev', 'evaluator', 'hint'].map(type => `<button type="button" data-session-filter="${type}" aria-pressed="${sessionFilter === type}">${{all:'All',dev:'Dev',evaluator:'Evaluator',hint:'Has Hint'}[type]}</button>`).join('')}
        <span class="ab-filter-divider"></span>
        ${['current', 'all'].map(type => `<button type="button" data-run-filter="${type}" aria-pressed="${runFilter === type}">${type === 'current' ? 'Current Run' : 'All History'}</button>`).join('')}
      </div><p class="minor">Current Run shows active sessions when the Orchestrator provides no run_id. The Skill DAG follows the selected Orchestrator graph.</p>
      <div class="ab-session-groups">${[...groups.keys()].sort().map(target => `<div class="ab-session-group"><h4>${esc(target)} <small>${groups.get(target).length} sessions</small></h4><div class="ab-session-grid">${groups.get(target).map(session => {
        const index = sessions.indexOf(session);
        const cost = Number(session.cost_usd || 0).toFixed(3);
        return `<button class="ab-session-card" type="button" data-session-index="${index}"><span class="card-top"><span class="label">${esc(String(session.agent_type || 'agent').toUpperCase())} · #${String(index + 1).padStart(2, '0')}</span>${session.in_progress ? chip(session.status || 'running') : hasHint(session) ? '<span class="status-chip answered">HINT</span>' : ''}</span><strong>${esc(session.skill || 'Unknown skill')}</strong><span class="minor">${esc(session.num_turns || 0)} turns · $${cost} · ${esc(dateTime(session.timestamp))}</span></button>`;
      }).join('')}</div></div>`).join('') || `<p class="live-empty-copy">${orchestrator ? 'No sessions match these filters.' : esc(orchestratorError)}</p>`}</div></section>`;
  }

  function openSession(index) {
    const session = sessions[index];
    if (!session) return;
    const log = (session.log || []).map(item => typeof item === 'string' ? {role:'agent',text:item} : item || {});
    const linkedSkill = (graphOverride || orchestrator?.graph) === orchestrator?.graph &&
      (orchestrator?.entries || []).some(entry => entry.name === session.skill);
    sessionDialog.innerHTML = `<div class="ab-session-modal"><div class="panel-title"><h3>${esc(session.skill || 'Agent session')}</h3><button type="button" data-close-session aria-label="Close session">✕</button></div>
      <p class="minor">${esc(String(session.agent_type || 'agent').toUpperCase())} · ${esc(session.target || 'default')} · ${esc(dateTime(session.timestamp))} · ${esc(session.num_turns || log.length)} turns · $${Number(session.cost_usd || 0).toFixed(4)}</p>
      <p class="minor">SESSION ${esc(session.session_id)} · AGENT ${esc(session.agent_id)} ${hasHint(session) ? '· HUMAN HINT' : ''}</p>
      ${linkedSkill ? '<button type="button" class="ab-session-dag-link" data-open-dag-from-session>View Skill DAG nodes & dependencies ↗</button>' : ''}
      <div class="ab-conversation">${log.map(message => `<div class="ab-message ${message.role === 'user' ? 'human' : ''}"><span class="label">${message.role === 'user' ? '★ HUMAN HINT' : esc(String(message.role || 'AGENT').toUpperCase())}</span><pre>${esc(message.text || '')}</pre></div>`).join('') || '<p class="minor">No messages yet.</p>'}</div></div>`;
    sessionDialog.querySelector('[data-open-dag-from-session]')?.addEventListener('click', () => {
      selectedSkill = session.skill;
      sessionDialog.close();
      if (currentSnapshot) render(currentSnapshot);
      else renderNoRuns();
      view.querySelector('.work-detail')?.scrollIntoView({block:'nearest'});
    });
    if (!sessionDialog.open) sessionDialog.showModal();
  }

  function dagPanel() {
    const entries = orchestrator?.entries || [];
    if (!entries.length) return `<section class="panel work-detail"><div class="panel-title"><h3>Work source detail</h3><span>SKILL DAG</span></div><p class="live-empty-copy">${esc(orchestratorError || 'No Skill DAG nodes in the current graph.')}</p></section>`;
    const selected = entries.find(entry => entry.name === selectedSkill) ||
      entries.find(entry => entry.name === orchestrator?.agents?.[0]?.skill) || entries[0];
    const downstream = entries.filter(entry => (entry.dependencies || []).includes(selected.name));
    const done = new Set(entries.filter(entry => entry.status === 'done').map(entry => entry.name));
    const active = new Set((orchestrator.agents || []).filter(agent => ['starting', 'running'].includes(agent.status)).map(agent => agent.skill));
    const ready = entries.filter(entry => ['planned', 'failed'].includes(entry.status) &&
      (entry.dependencies || []).every(dep => done.has(dep)) && !active.has(entry.name));
    const activeGraph = !graphOverride || graphOverride === orchestrator.graph;
    const linked = selected.attentionbench_last_run;
    const inStore = linked && runs.some(item => item.run_id === linked.run_id);
    const attentionLink = !linked ? '' : `<p class="minor">AttentionBench · ${linked.native_success ? 'Native success' : 'Native failure'} · ${inStore ? `<a href="/ui/?run=${encodeURIComponent(linked.run_id)}">Open run ${esc(linked.run_id)}</a>` : 'This run is not in the current UI store'}</p>`;
    return `<section class="panel work-detail"><div class="panel-title"><h3>Skill DAG · ${esc(orchestrator.graph)}</h3><span>${entries.length} NODES · ORCHESTRATOR</span></div>
      <div class="ab-dag-dispatch"><span class="label">${orchestrator.autonomous_mode ? 'AUTO DISPATCH ACTIVE' : 'AUTO DISPATCH INACTIVE'} · ${ready.length} READY</span>
        <button type="button" data-dag-dispatch ${activeGraph ? '' : 'disabled'}>${orchestrator.autonomous_mode ? 'Dispatch ready nodes' : 'Start automatic dispatch'}</button></div>
      ${!activeGraph ? '<p class="minor">Viewing a historical graph. Switch to the active Orchestrator graph to dispatch nodes.</p>' : ''}
      ${dagActionMessage ? `<p class="minor" role="status">${esc(dagActionMessage)}</p>` : ''}
      <div class="ab-dag-nodes">${entries.map(entry => `<button type="button" data-dag-skill="${esc(entry.name)}" aria-pressed="${selected.name === entry.name}"><b>${esc(entry.name)}</b>${chip(entry.status || 'planned')}</button>`).join('')}</div>
      <div class="ab-dag-detail"><span class="label">SELECTED NODE · ${esc(selected.name)}</span><p>${esc(displayDescription(selected.description, 'No description provided'))}</p><p>${['planned', 'failed'].includes(selected.status) ? (selected.dependencies || []).every(dep => done.has(dep)) ? 'Dependencies satisfied; awaiting dispatch.' : `Waiting for dependencies: ${esc((selected.dependencies || []).filter(dep => !done.has(dep)).join(' · '))}` : 'The Orchestrator manages this node and downstream dispatch.'}</p>${attentionLink}<div class="dag-chain"><span class="dag-node">DEPENDENCIES<b>${(selected.dependencies || []).map(esc).join(' · ') || 'None'}</b></span><span class="dag-arrow">→</span><span class="dag-node current">${esc(selected.name)}<b>${esc(selected.status || 'planned')}</b></span><span class="dag-arrow">→</span><span class="dag-node">DOWNSTREAM<b>${downstream.map(entry => esc(entry.name)).join(' · ') || 'None'}</b></span></div></div></section>`;
  }

  function number(value, suffix = '') {
    if (value == null) return '—';
    const rounded = Math.round(Number(value) * 10) / 10;
    return `${rounded}${suffix}`;
  }

  function pct(value, limit) {
    return limit > 0 ? Math.max(0, Math.min(100, Number(value || 0) / limit * 100)) : 0;
  }

  function stateClass(status) {
    return ['running', 'pending', 'answered', 'queued'].includes(status) ? status :
      ['failed', 'cancelled', 'timeout', 'blocked'].includes(status) ? 'blocked' : 'queued';
  }

  function chip(status, text) {
    const value = String(status ?? 'unknown');
    return `<span class="status-chip ${stateClass(value)}">${esc(text ?? value.toUpperCase())}</span>`;
  }

  function budgetCard(name, value, unit, primary = false) {
    const used = value?.used == null ? null : Number(value.used);
    const reserved = value?.reserved;
    const remaining = Number(value?.remaining || 0);
    const limit = Number(value?.limit || 0);
    return `<div class="budget ${primary ? 'primary' : ''}" data-zero="${limit === 0}" data-used="${used > 0}"><span class="label">${esc(name)}</span>
      <strong>${esc(number(used))} <small>/ ${esc(number(limit))}${esc(unit)}</small></strong>
      <div class="budget-track" role="img" aria-label="Used ${esc(number(used))}, Reserved ${reserved == null ? 'Not tracked' : esc(number(reserved))}, Remaining ${esc(number(remaining))}">
        <span class="used" style="width:${pct(used, limit)}%"></span>
        ${reserved == null ? '' : `<span class="reserved" style="width:${pct(reserved, limit)}%"></span>`}
        <span class="free" style="width:${pct(remaining, limit)}%"></span></div>
      <div class="budget-legend"><span><i></i>Used<b>${esc(number(used))}</b></span><span><i></i>Reserved<b>${reserved == null ? 'Not tracked' : esc(number(reserved))}</b></span><span><i></i>Remaining<b>${esc(number(remaining))}</b></span></div></div>`;
  }

  function budgetHistory(snapshot) {
    const events = snapshot.budget_events || [];
    const reason = value => ({run_terminal:'Run ended', request_closed:'Help request closed'}[value] || 'Reservation released');
    const latest = events.at(-1);
    const summary = latest ? `${reason(latest.payload?.reason)} · Assistance credits released: ${latest.payload?.credits ?? 'Not recorded'}` : 'No reservation release records yet';
    const heading = `<span class="ab-budget-icon" aria-hidden="true">↺</span><span class="ab-budget-copy"><strong>Credit records</strong><small>${esc(summary)}</small></span>`;
    if (!events.length) return `<section class="panel ab-budget-history" data-budget-events><div class="ab-budget-summary">${heading}</div></section>`;
    return `<details class="panel ab-budget-history" data-budget-events data-budget-history data-budget-run="${esc(snapshot.run.run_id)}">
      <summary class="ab-budget-summary">${heading}<span class="ab-budget-count">${events.length} records</span><span class="ab-budget-expand">View details <i aria-hidden="true">⌄</i></span></summary>
      <div class="ab-budget-records"><p class="ab-budget-note">Unused reserved credits return to the available balance. Used credits stay the same.</p>
        ${[...events].reverse().map(event => `<article class="ab-budget-record"><div class="ab-budget-record-head"><strong>Assistance credits released: ${esc(event.payload?.credits)}</strong><span>${esc(reason(event.payload?.reason))}</span></div>
          <dl><dt>Event sequence</dt><dd>${esc(event.sequence)}</dd><dt>Event type</dt><dd><code>${esc(event.event_type)}</code></dd><dt>Reservation ID</dt><dd><code>${esc(event.payload?.reservation_id)}</code></dd><dt>Original reason</dt><dd><code>${esc(event.payload?.reason)}</code></dd></dl></article>`).join('')}
      </div></details>`;
  }

  function diagnosticInline(text) {
    // Escape model output token by token. HTML and links remain plain text;
    // only these fixed presentation tags can be emitted.
    return (String(text).match(/`[^`\n]+`|\*\*[^*\n]+\*\*|[^`*]+|[`*]/g) || []).map(token =>
      token.startsWith('`') && token.length > 1 ? `<code>${esc(token.slice(1, -1))}</code>` :
      token.startsWith('**') && token.endsWith('**') && token.length > 4 ? `<strong>${diagnosticInline(token.slice(2, -2))}</strong>` : esc(token)).join('');
  }

  function diagnosticMarkdown(text) {
    const headings = {};
    const blocks = [], paragraph = [], items = [], code = [];
    let listTag = 'ul', fenced = false;
    const flushParagraph = () => { if (paragraph.length) blocks.push(`<p>${diagnosticInline(paragraph.splice(0).join(' '))}</p>`); };
    const flushList = () => { if (items.length) blocks.push(`<${listTag}>${items.splice(0).map(item => `<li>${diagnosticInline(item)}</li>`).join('')}</${listTag}>`); };
    for (const line of String(text).replaceAll('\r\n', '\n').split('\n')) {
      if (/^\s*```/.test(line)) {
        flushParagraph(); flushList();
        if (fenced) { blocks.push(`<pre><code>${esc(code.splice(0).join('\n'))}</code></pre>`); }
        fenced = !fenced; continue;
      }
      if (fenced) { code.push(line); continue; }
      if (!line.trim()) { flushParagraph(); flushList(); continue; }
      const heading = line.match(/^\*\*([^*]+):\*\*\s*(.*)$/) || line.match(/^#{1,6}\s+(.+)$/);
      if (heading) {
        flushParagraph(); flushList();
        blocks.push(`<h4>${esc(headings[heading[1]] || heading[1])}</h4>`);
        if (heading[2]) paragraph.push(heading[2]);
        continue;
      }
      const item = line.match(/^\s*(?:([-*])|\d+[.)])\s+(.+)$/);
      if (item) {
        flushParagraph();
        const tag = item[1] ? 'ul' : 'ol';
        if (tag !== listTag) flushList();
        listTag = tag; items.push(item[2]);
      } else { flushList(); paragraph.push(line); }
    }
    flushParagraph(); flushList();
    if (code.length) blocks.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`);
    return blocks.join('');
  }

  function diagnosticStatus(status) {
    return {native_only:'Native evaluation only', completed:'Diagnostic complete', pending:'Awaiting diagnosis', failed:'Diagnostic failed', evidence_invalid:'Evidence verification failed', unavailable:'No diagnosis available'}[status] || status || 'No diagnosis available';
  }
  function shortStopReason(snapshot) {
    const result = snapshot.eval || {}, native = result.native_success;
    const reason = String(result.stopped_reason || '');
    return reason.startsWith('advisor_error:')
      ? /credential unavailable|credentials? (?:missing|unavailable)/i.test(reason) ? 'Automatic assistance unavailable · Advisor credentials unavailable'
        : /valid Advisor JSON|not valid JSON|invalid JSON/i.test(reason) ? 'Invalid Advisor reply format' : 'Advisor call failed'
      : ({max_attempts:'Maximum submissions reached', whole_case_deadline:'Run timed out', emergency_interrupt:'Ended following an emergency stop request',
          interrupt_too_late:'Execution ended before the stop request arrived', resource_blocked:'Insufficient resources', advisor_token_budget_exhausted:'Insufficient tokens for automatic assistance',
          sdk_call_budget_exhausted:'Action call budget exhausted', human_request_cancelled:'Human cancelled the help request', approval_not_granted:'Request was not approved',
          independent_safety_stop:'Independent safety check requested a stop', independent_safety_interrupt:'Independent safety check requested an interrupt',
          attempt_executor_failed:'Executor did not complete this submission', formal_attempt_incomplete_or_evaluator_unavailable:'Execution or native outcome evidence incomplete'}[reason]
        || (reason ? reason.split('\n')[0].slice(0,120) : native === true ? 'Task completed' : isTerminal(snapshot) ? 'Stop reason not recorded' : 'Stop reason not recorded yet'));
  }
  function evalPanel(snapshot) {
    if (snapshot.dev_session) {
      const s = snapshot.dev_session, outcomes = Object.entries(snapshot.eval.native_outcomes || {});
      return `<section class="panel ab-eval-panel" data-eval-panel><div class="panel-title"><h3>Dev session result</h3>${chip(s.state,label(s.state))}</div><p>${esc(s.reason||'Iterations continue within the remaining budget.')}</p><div class="ab-eval-overview">${outcomes.map(([id,outcome])=>`<div class="ab-eval-result" data-native="${outcome.native_success?'success':'failure'}"><span class="label">Submission ${snapshot.attempts.find(a=>a.attempt_id===id).index+1}</span><strong>${outcome.native_success?'Native task successful':'Native task unsuccessful'}</strong><small>Independent native evaluation</small></div>`).join('')||'<p>Native outcome awaiting verification.</p>'}</div><p class="minor">Policy generation and execution are separate from native task success.</p></section>`;
    }
    const result = snapshot.eval || {};
    const native = result.native_success;
    const status = result.status || 'unavailable';
    const reason = String(result.stopped_reason || '');
    const shortReason = shortStopReason(snapshot);
    const attempts = result.attempt_ids || [];
    return `<section class="panel ab-eval-panel" data-eval-panel><div class="panel-title"><h3>Final run outcome</h3>${chip(status === 'evidence_invalid' ? 'failed' : status, diagnosticStatus(status))}</div>
      <div class="ab-eval-overview"><div class="ab-eval-result" data-native="${native === true ? 'success' : native === false ? 'failure' : 'unknown'}"><span class="label">Native Task Outcome</span><strong>${native === true ? 'Task successful' : native === false ? 'Task unsuccessful' : 'Outcome awaiting verification'}</strong><small>${native == null ? 'Awaiting valid native outcome evidence' : 'From verified native task evidence'}</small></div>
        <div class="ab-eval-stop"><span class="label">Stop reason</span><strong>${esc(shortReason)}</strong><small>${attempts.length ? `Full error in the details below` : 'Awaiting execution result artifacts'}</small></div></div>
      <details class="ab-eval-details" data-eval-details data-eval-run="${esc(snapshot.run.run_id)}"><summary>Full Eval diagnosis & verification details <span>Configuration SHA · execution IDs · original errors & diagnosis</span></summary>      <div class="ab-eval-diagnostic"><div class="ab-eval-diagnostic-head"><h4>Diagnosis</h4><span>${esc(result.model || 'Model not recorded')}</span></div>
        <div class="ab-diagnosis-body" data-eval-diagnosis>${result.diagnosis ? diagnosticMarkdown(result.diagnosis) : `<p${result.error ? ' class="ab-eval-error"' : ''}>${esc(result.error || 'Awaiting diagnostic receipt')}</p>`}</div></div>
<dl><dt>Run ID</dt><dd><code>${esc(result.run_id || snapshot.run.run_id)}</code></dd><dt>Stop reason</dt><dd><code>${esc(reason || 'Not recorded')}</code></dd><dt>Configuration SHA</dt><dd><code>${esc(result.approved_config_sha256 || 'Unverified')}</code></dd><dt>Execution IDs</dt><dd>${attempts.map(id => `<code>${esc(id)}</code>`).join('<br>') || 'Awaiting artifacts'}</dd></dl>
        <div class="ab-eval-source"><span class="label">Original diagnosis</span><pre>${esc(result.diagnosis || result.error || 'Awaiting diagnostic receipt')}</pre></div></details>
    </section>`;
  }

  function requestType(request) {
    return {hint:'Help request',approval:'Approval',interrupt:'Interrupt confirmation'}[request.request_type] || 'Request';
  }
  function requestState(request) {
    if (request.state === 'pending' && request.mode === 'live_human_first' && replyExpired(request)) return 'Timed out';
    return {pending:'Awaiting reply',answered:'Answered',fallback:'Handled by system',cancelled:'Cancelled',expired:'Timed out',timed_out:'Timed out'}[request.state] || 'Status unconfirmed';
  }
  function requestAttempt(snapshot, request) {
    const attempt = snapshot.attempts.find(a => a.attempt_id === request.attempt_id);
    return attempt ? `Submission ${attempt.index + 1}` : 'No associated submission';
  }
  function requestReason(request, trace) {
    const raw = String(request.reason || trace?.failure?.message || '').trim();
    const reasons = {
      request_after_each_failure:'Previous submission unsuccessful',
      budget_matched_random_slot:'Guidance requested after this submission',
      repeated_grounded_failure:'Consecutive submissions unsuccessful',
      cause_unknown_after_inspection:'Failure cause still unclear',
      same_failure_after_code_change:'Same problem after the change',
      unchanged_repeated_failure:'Same problem occurred again',
      repeated_failure_code_unknown:'Same problem occurred again',
      cause_unresolved:'Failure cause unresolved',
      irreversible_action_requires_approval:'Your approval is required',
      trace_safety_interrupt:'Safety check requested an interrupt',
      trace_safety_stop:'Safety check requested a stop',
      independent_safety_stop:'Safety check requested a stop'
    };
    if (Object.hasOwn(reasons,raw)) return reasons[raw];
    if (/^retry_threshold_\d+_reached$/.test(raw)) return 'Retry threshold reached; your guidance is needed';
    // Unknown machine identifiers are kept in evidence details. Never invent
    // a failure or a safety conclusion from an unfamiliar reason code.
    if (!raw || /^[a-z][a-z0-9]*(?:[_:.-][a-z0-9]+)+$/i.test(raw)) return 'Your decision is needed';
    return raw;
  }
  function requestPriority(request) {
    return request.priority === 'critical' ? 'Urgent' : request.priority === 'high' ? 'High priority' : '';
  }
  function requestRow(snapshot, request) {
    const id = String(request.request_id);
    const active = id === selectedRequest;
    const priority = requestPriority(request);
    const hint = request.state === 'pending' ? null : recordedHint(snapshot,request);
    const preview = hint ? Array.from(hint.text).slice(0,80).join('') + (Array.from(hint.text).length > 80 ? '…' : '') : null;
    return `<button class="inboxitem" data-live-request="${esc(id)}" aria-pressed="${active}" type="button">
      <span class="card-top"><span class="request-id">${esc(requestAttempt(snapshot,request))} · ${esc(requestType(request))}</span>${chip(request.state,requestState(request))}</span>
      <strong>${hint ? `<span class="ab-history-hint-source">${esc(hint.title)}</span>${esc(preview)}` : esc(requestReason(request,snapshot.traces[request.trace_id]))}</strong>
      <span class="inbox-meta">${priority ? `<span data-request-priority>${esc(priority)}</span>` : ''}${request.deadline_at == null ? '' : `<span>Deadline ${esc(dateTime(request.deadline_at))}</span>`}</span></button>`;
  }


  function latestExecutionId(snapshot, attempt) {
    // An absent attempt must never match an absent station binding.
    if (!attempt?.attempt_id) return null;
    const execution = snapshot.station.latest_execution;
    if (execution?.attempt_id === attempt.attempt_id) return execution.execution_id;
    return Object.values(snapshot.traces).find(trace => trace?.attempt_id === attempt.attempt_id)?.execution_id;
  }

  // 11-23 (user: a paused run's replay jumped to the waiting screen): a replay the user chose stays chosen. If one refresh
  // does not list it (a try or scene list rebuilt, a replay file not read yet), the last copy seen is used instead of
  // falling back to the live / waiting stage. Only an id never seen on this page still falls back.
  function keepSelectedReplay(snapshot, runId, selectable, selected) {
    // Kept on the function itself: the attempts, tries and scenes this page has shown for each run, with their traces.
    const all = keepSelectedReplay.seen || (keepSelectedReplay.seen = new Map());
    let seen = all.get(runId);
    if (!seen) all.set(runId, seen = new Map());
    const traces = Object.values(snapshot.traces || {});
    for (const a of selectable) seen.set(a.attempt_id, {attempt: a, traces: traces.filter(t => t.attempt_id === a.attempt_id)});
    if (selected === 'live' || selectable.some(a => a.attempt_id === selected) || !seen.has(selected)) return false;
    const kept = seen.get(selected);
    selectable.push(kept.attempt);
    snapshot.traces = snapshot.traces || {};
    for (const t of kept.traces) if (!traces.some(x => x.trace_id === t.trace_id)) snapshot.traces[t.trace_id] = t;
    return true;
  }
  function executionViewer(snapshot) {
    const run = snapshot.run;
    // An Agent run lists its tries and attempts in the order they happened.
    const happened = new Map((snapshot.agent?.tries||[]).map(t => [t.submitted?`a${t.attempt-1}`:`t${t.number}`,t.number]));
    const place = a => happened.get(a.try_number?`t${a.try_number}`:`a${a.index}`) ?? a.index;
    const attempts = [...snapshot.attempts,...(snapshot.try_attempts||[])].sort((a, b) => place(a) - place(b));
    const latest = attempts.at(-1);
    const selectable = [...attempts, ...(snapshot.scene_attempts||[])];
    const liveTry = Boolean(snapshot.agent && snapshot.station.camera_url);
    const key = `attention.history:${run.run_id}`;
    const explicitView = stored(key);
    let selected = explicitView || 'live';
    keepSelectedReplay(snapshot, run.run_id, selectable, selected);
    if (selected !== 'live' && !selectable.some(a => a.attempt_id === selected)) {
      // 11-25 (owner): a picked replay that is gone does not drop the view to live; the no-replay panel (with Back to live) says so.
      if (!DEBUG_VIEW && snapshot.agent && !isTerminal(snapshot) && !noReplayFor(snapshot)) noReplayFor.shown = {runId: run.run_id, n: '', kind: 'selection', title: 'Selected recording', why: 'It is no longer listed for this run'};
      selected = 'live';
    }
    // 11-10 run page: an ended run opens on the attempt that decided it, not on the starting scene.
    if (!DEBUG_VIEW && selected === 'live' && isTerminal(snapshot)) {
      const real = attempts.filter(a => !a.try_number);
      const decided = real.find(a => snapshot.eval?.native_outcomes?.[a.attempt_id]?.native_success === true || a.status === 'succeeded') || real.at(-1);
      if (decided) selected = decided.attempt_id;
    }
    const latestRecorded = Object.values(snapshot.traces).find(t => t.attempt_id === latest?.attempt_id && (t.evidence || []).some(e => e.media_url && (e.mime_type?.startsWith('video/') || e.mime_type?.startsWith('image/') && ['camera_initial','recording_frame'].includes(e.kind))));
    // Between tries the current view holds the last frame; a saved try is one click away on its tab.
    const phase = snapshot.dev_v2?.lifecycle?.phase;
    const holding = Boolean(snapshot.agent && !isTerminal(snapshot) && phase && phase !== 'sdk' && selected === 'live');
    const currentReplay = !holding && !liveTry && run.suite === 'robocasa365' && selected === 'live' && (latest?.ended_at != null || latest?.execution_complete) && latestRecorded && (!snapshot.station.camera_attempt_id || snapshot.station.camera_attempt_id === latest.attempt_id);
    const attempt = selectable.find(a => a.attempt_id === selected) || (currentReplay || (!holding && !liveTry && !DEBUG_VIEW && explicitView !== 'live' && (latest?.ended_at != null || latest?.execution_complete)) ? latest : null);
    const trace = currentReplay ? latestRecorded : Object.values(snapshot.traces).find(t => t.attempt_id === attempt?.attempt_id);
    const media = (trace?.evidence || []).filter(e => e.media_url);
    const allVideos=media.filter(e=>e.mime_type?.startsWith('video/'));
    const images = media.filter(e => !e.mime_type?.startsWith('video/'));
    const recordingViews=trace?.recording?.views;
    const viewOptions=attempt ? recordingViews : snapshot.station.camera_views;
    const wantedView=cameraChoice(snapshot);
    const videoForView=view=>allVideos.find(e=>!recordingViews || e.kind===(view==='external'?'advisor_replay':`advisor_replay_${view}`));
    const imageForView=view=>images.find(e=>e.mime_type?.startsWith('image/') && e.kind===(view==='external'?'recording_frame':`recording_frame_${view}`)) || images.find(e=>e.mime_type?.startsWith('image/') && e.kind===(view==='external'?'camera_initial':`camera_initial_${view}`));
    const chosenView=(currentReplay && !viewOptions || viewOptions && (!viewOptions[wantedView] || currentReplay && !videoForView(wantedView) && !imageForView(wantedView))) ? 'external' : wantedView;
    const videos=recordingViews ? allVideos.filter(e=>e.kind===(chosenView==='external'?'advisor_replay':`advisor_replay_${chosenView}`)) : allVideos;
    const viewPicker=viewOptions ? `<div class="ab-camera-views" role="group" aria-label="Camera view">${Object.entries(viewOptions).map(([key,row])=>`<button type="button" data-camera-view="${esc(key)}" aria-pressed="${key===chosenView}">${esc(row.name)}</button>`).join('')}</div><p class="minor" data-camera-name>${esc(viewOptions[chosenView]?.name||'Camera not recorded')} · native ${esc(viewOptions[chosenView]?.source_width||viewOptions[chosenView]?.width||'Unknown')} × ${esc(viewOptions[chosenView]?.source_height||viewOptions[chosenView]?.height||'Unknown')}</p>` : '';

    const startingImage=currentReplay && imageForView(chosenView);
    const startingVideo=currentReplay && !startingImage && (videos[0] || videoForView('external'));
    const startingStill=!currentReplay ? '' : startingImage
      ? `<figure class="op-video" data-starting-scene><img src="${esc(startingImage.media_url)}" alt="Starting scene for Submission ${esc(attempt.index+1)}"></figure>`
      : startingVideo ? `<figure class="op-video" data-starting-scene><video data-starting-video playsinline preload="metadata" src="${esc(startingVideo.media_url)}" aria-label="Starting scene for Submission ${esc(attempt.index+1)}"></video></figure>` : '';
    // Dev v2 live/frame can return terminal 404; it is not saved evidence.
    if (attempt && !snapshot.station.camera_monitor_v2 && !images.length && snapshot.station.camera_attempt_id === attempt.attempt_id && cameraStation(snapshot).camera_url) images.push({kind:'camera_saved', media_url:cameraStation(snapshot).camera_url});
    const pending = actionableRequests(snapshot)[0];
    const active = run.status === 'running' && !pending && snapshot.station.interrupt?.state !== 'stopped' && (latest?.status === 'running' || (snapshot.station.camera_attempt_id && !attempts.some(a => a.attempt_id === snapshot.station.camera_attempt_id)));
    const stationState = stopText(snapshot) || (run.status !== 'running' ? 'Run ended' : pending ? 'Awaiting human reply' : active ? 'Running' : 'Waiting for the next execution');
    const streaming = !attempt && snapshot.station.camera_preview_url && (active || snapshot.station.camera_monitor_v2);
    const cameraLabel = snapshot.station.camera_monitor_terminal ? 'Last frame · non-live' : streaming ? 'PUBLIC RGB · live preview' : active ? 'Public RGB · image preview' : 'Saved frame · not an execution recording';
    const cameraSuite = run.suite === 'robocasa365' ? 'RoboCasa365' : run.suite === 'robocasa' ? 'RoboCasa' : run.suite === 'robosuite' ? 'Robosuite' : 'Simulator';
    const currentViewText = snapshot.station.camera_monitor_terminal ? 'Current view · last frame (non-live). ' : streaming ? 'Current view · public RGB during execution, with actual frame age. '
      : active && cameraStation(snapshot).camera_url ? 'Current view · public RGB preview. Frame age is unavailable. '
      : active ? 'Current view · execution camera. '
      : cameraStation(snapshot).camera_url ? 'Current view · saved static frame. '
      : 'No execution image is available yet. ';
    const recordingHelp = run.suite === 'robosuite'
      ? 'Legacy runs without recordings provide their original trace. New human test runs save camera sample replays.'
      : 'Replays are shown only when a recording is available. Otherwise, review saved images and the action timeline.';
    const latestExecution = latestExecutionId(snapshot, latest);
    const recording = trace?.recording;
    const flipStaticRows = run.suite === 'robocasa365' && recording?.source !== 'official_simulator_display_rgb_after_each_control_step';
    const native = snapshot.eval?.native_outcomes?.[attempt?.attempt_id];
    const nativeText = native?.evaluated === true ? (native.native_success === true ? 'Native task successful' : 'Native task unsuccessful') : isTerminal(snapshot) ? 'No native outcome recorded' : 'Native outcome awaiting verification';
    const nextAttempt=attempt&&attempts.find(a=>a.index===attempt.index+1);
    const switchMarkers=currentReplay ? '' : (snapshot.attention_control?.segments||[]).filter(s=>attempt&&(s.attempt_id===attempt.attempt_id||(!s.attempt_id&&s.generation>0&&s.effective_at>=attempt.started_at&&(!nextAttempt||s.effective_at<nextAttempt.started_at)))).map(s=>{
      let target=s.trace_seconds!=null?replayTarget({timestamp:s.trace_seconds,timestamp_basis:'relative'},recording,videos.length>0):{seconds:null};
      const timing=recording?.replay_timing;if(timing&&s.trace_seconds!=null){const index=timing.frame_trace_seconds.findIndex(t=>t>=s.trace_seconds);target={...target,seconds:index<0?null:timing.frame_video_seconds[index]+0.000001};}
      const clock=s.trace_seconds!=null?replayTime(s.trace_seconds):'Attention decision · no recorded frame';
      return `<button type="button" data-policy-switch-marker data-policy-marker-seconds="${target.seconds??''}" ${target.seconds==null?'disabled':''}>Attention policy → ${esc(policyTitle(s.policy_id))} · ${esc(clock)}<small>${esc(dateTime(s.effective_at))} · ${esc(s.boundary_kind)}</small></button>`;
    }).join('');
    const eventView = (trace?.events || []).map((e, i) => {
      const target = replayTarget(e, recording, videos.length > 0 && !currentReplay);
      const timed = e.timestamp_basis === 'relative' && Number.isFinite(e.timestamp) && e.timestamp >= 0;
      const eventStatus = e.event_type === 'skill.started' ? 'started' : e.status;
      const time = timed ? `+${e.timestamp.toFixed(2)}s` : `Time not recorded · #${e.sequence ?? i}`;
      return `<details data-history-event><summary data-replay-event="${i}" ${target.seconds == null ? '' : `data-replay-seconds="${target.seconds}" data-replay-mode="${target.mode}"`} title="${esc(target.seconds == null ? target.reason : `${traceTime(e, i)} · Click to seek${target.mode === 'sample' ? 'sample frame' : 'replay (approximate for legacy recordings)'}`)}"><time>${target.seconds == null ? esc(time) : `<a href="#ab-history-replay" data-replay-link>${esc(time)} <span aria-hidden="true">↗</span></a>`}</time><span class="ab-trace-state" data-state="${esc(eventStatus)}">${esc(eventStatus)}</span><b class="ab-trace-operation">${esc(e.operation || e.event_type)}</b>${e.arguments?.participating_arms?.length?`<small data-event-arms>${esc(e.arguments.participating_arms.map(a=>a[0].toUpperCase()+a.slice(1)).join(" + "))}${e.arguments.coordination_group?` · Group ${esc(e.arguments.coordination_group)}`:""}</small>`:""}</summary><pre>${esc(JSON.stringify(e.arguments || {}, null, 2))}</pre></details>`;
    }).join('');
    return `${DEBUG_VIEW ? `<section class="panel ab-execution-viewer" data-core-region="execution" data-execution-viewer data-replay-attempt="${esc(attempt?.attempt_id || '')}">
      <div class="panel-title"><h3>Execution & History</h3>${chip(active ? 'running' : pending ? 'pending' : run.status, stationState)}</div>
      <nav class="ab-history-tabs" aria-label="Execution view selection"><button type="button" data-history-select="live" aria-pressed="${selected === 'live'}">Current view</button>${attempts.map(a => `<button type="button" data-history-select="${esc(a.attempt_id)}" aria-pressed="${a.attempt_id === selected}">Submission ${esc(a.index + 1)} · ${esc(attemptLabel(a.status))}</button>`).join('')}</nav>
      ${attempt ? `<div class="ab-history-heading"><strong>${currentReplay ? 'Starting scene' : videos.length ? 'History replay' : 'Execution history'} · Submission ${esc(attempt.index + 1)}</strong><b>${esc(nativeText)}</b>${recording?.truncated ? '<span class="ab-history-failure">Recording limit reached; later frames were not recorded</span>' : ''}</div>` : cameraStation(snapshot).camera_url ? `<p class="minor ab-current-view-caption">${esc(currentViewText)}</p>` : ''}
      ${viewPicker}<div class="ab-viewer-layout"><div class="ab-viewer-media">
      ${currentReplay ? `<p class="minor" data-current-replay-note>${(run.status==='running'||Lobby.isActive({lobby:snapshot.lobby}))?'Waiting for the next submission. This is the starting scene it will begin from.':'The run has ended. This is the starting scene of the last submission.'}</p><button type="button" class="op-starting-recording" data-history-select="${esc(attempt.attempt_id)}">Watch ${attemptName(attempt)}'s recording</button>${startingStill}` : attempt ? `${videos.length ? videos.map((e, index) => `<figure><video data-history-replay ${index === 0 ? 'id="ab-history-replay"' : ''} data-replay-key="${esc(JSON.stringify([run.run_id,attempt.attempt_id,trace?.trace_id,...(recordingViews?["synchronized_views"]:[e.evidence_id||null,e.sha256||null,e.media_url])]))}" controls playsinline preload="metadata" src="${esc(e.media_url)}" aria-label="Submission ${esc(attempt.index + 1)} execution replay"></video><figcaption>Recorded public RGB samples · drag the playhead; check the trace for actions between samples.</figcaption></figure>`).join('') : `<div class="ab-history-empty"><strong>${recordingViews?`No recording for ${esc(recordingViews[chosenView]?.name||chosenView)}`:'No execution video recorded'}</strong><p>${esc(recording?.reason || recording?.error || 'No video can be recovered for this view. Review saved actions and parameters in the timeline.')}</p></div>`}${images.filter(e => !['camera_initial', 'initial_observation', 'camera_final', 'final_observation'].includes(e.kind)).map(e => `<figure><img data-history-image loading="lazy" ${flipStaticRows ? 'style="transform:scaleY(-1)"' : ''} src="${esc(e.media_url)}" alt="Submission ${esc(attempt.index + 1)} ${esc(e.kind === 'camera_initial' || e.kind === 'initial_observation' ? 'before execution' : e.kind === 'camera_final' || e.kind === 'final_observation' ? 'after execution' : 'evidence') } frame"><figcaption>${esc(e.kind === 'camera_initial' || e.kind === 'initial_observation' ? 'Static frame before execution' : e.kind === 'camera_final' || e.kind === 'final_observation' ? 'Static frame after execution' : e.kind === 'camera_saved' ? 'Saved static frame for this submission · not a video' : label(e.kind))} · <a href="${esc(e.media_url)}" target="_blank" rel="noopener">Open original image</a><span data-media-resolution></span></figcaption></figure>`).join('')}`
        : cameraStation(snapshot).camera_url ? `<div class="ab-station-camera"><img id="ab-camera-frame" ${cameraStation(snapshot).camera_image_transform === 'flip_y' ? 'style="transform:scaleY(-1)"' : ''} ${streaming ? `hidden data-live-stream-key="${esc(previewKey(snapshot))}" data-preview-url="${esc(cameraStation(snapshot).camera_preview_url)}"` : `src="${esc(cameraStation(snapshot).camera_url)}"`} alt="${esc(cameraSuite)} public RGB camera frame"><span>${esc(cameraLabel)}</span></div><div class="ab-camera-caption"><span data-camera-resolution>Reading source resolution…</span>${streaming ? '<span data-preview-freshness role="status" title="Frame age starts when the executor receives public RGB and conservatively includes this download. It does not measure camera exposure time.">Connecting to live preview…</span>' : active ? '<span data-preview-freshness data-state="unavailable">Frame age is unavailable for this camera preview.</span>' : ''}<a href="${esc(cameraStation(snapshot).camera_url)}" target="_blank" rel="noopener">Open original image</a></div>` : `<div class="ab-camera-empty" data-camera-empty data-state="${active ? 'waiting' : 'unavailable'}" role="status" aria-live="polite"><span class="ab-camera-empty-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M8 5.5 9.5 3.5h5L16 5.5h3a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2Z"/><circle cx="12" cy="12.5" r="4"/></svg></span><span class="ab-camera-empty-label">Execution camera</span><strong>${active ? snapshot.dev_session ? 'Execution in progress' : 'Waiting for the execution camera' : 'No camera feed connected'}</strong><p>${esc(snapshot.dev_session ? snapshot.station.preview_state?.error || (active ? 'Simulator initializing. The live preview will appear when the first real camera frame arrives.' : snapshot.dev_session.state==='needs_review' ? 'Execution could not start or requires review. Open the submission execution details for the error.' : 'No camera frame was recorded for this submission. Open execution details for the result.') : active ? 'The live preview will appear when the first frame arrives.' : 'No camera image has been published for this run.')}</p>${active && !snapshot.dev_session ? '<span class="ab-camera-empty-state"><i aria-hidden="true"></i>Waiting for frames</span>' : ''}</div>`}
      </div><aside class="ab-viewer-trace">${attempt ? `<div class="ab-timeline-head"><h4>Action timeline</h4><span class="ab-timing-badge">${videos.length ? recording?.replay_timing ? 'Synchronized samples' : 'Approximate position' : 'No replay'}</span></div><p class="ab-timeline-help">${videos.length ? 'Click a time or action to seek the replay' : 'No replay recorded; expand actions to view parameters'}</p><p class="ab-replay-status" data-replay-status role="status" aria-live="polite">${videos.length ? 'SDK call completion times · authorized trace' : 'Authorized trace'}</p><div class="ab-history-events">${switchMarkers}${eventView || '<p class="minor">No persisted action records yet.</p>'}</div><details class="ab-trace-meta"><summary>Execution details · ${esc(attemptLabel(attempt.status))}</summary><p class="minor ab-history-identity">${esc(trace?.execution_id || 'Execution ID not recorded yet')}</p>${executionFailure(trace)?.message ? `<p class="ab-history-failure">${esc(executionFailure(trace).message)}</p>` : ''}</details>` : `<div class="ab-timeline-head"><h4>Execution history</h4></div><p class="ab-history-intro">Select a submission above to review its replay, actions and outcome.</p><p class="ab-history-note">Your selection is retained across refreshes.</p><p class="ab-history-recording-note">${esc(recordingHelp)}</p>`}</aside></div>
      <details class="ab-viewer-details" data-persist-detail="execution"><summary>Execution & recording details</summary><div class="station-tile"><span>LATEST EXECUTION</span><b>${esc(latestExecution || 'Current submission execution ID not recorded')}</b></div>${attempt ? `<p>${esc(dateTime(attempt.started_at))} → ${attempt.ended_at == null ? 'Not ended yet' : esc(dateTime(attempt.ended_at))}</p>` : ''}${recording?.control_interface_status ? `<p data-execution-status>Control interface: ${esc(recording.control_interface_status)} · Execution: ${esc(recording.execution_status || 'Not recorded')} · Recording: ${esc(recording.status)} · native_success: ${esc(native?.evaluated === true ? String(native.native_success) : 'not evaluated')}</p>` : ''}${recording ? `<p data-recording-summary>Recording ${esc(recording.status || (recording.video_saved ? 'saved' : 'not available'))} · ${esc(recording.reason || '')} · Source ${esc(recording.source_width || 'Not recorded')}×${esc(recording.source_height || 'Not recorded')} · actual capture ${esc(recording.actual_capture_fps==null?"Not recorded":number(recording.actual_capture_fps))} FPS · camera samples ${esc(recording.frame_count ?? 'Unknown')} frames / ${esc(number(recording.sampled_seconds))} s${recording.truncated ? ' · Recording limit reached; later frames were not recorded' : ''}${recording.error ? ` · ${esc(recording.error)}` : ''}</p>` : ''}</details>
      ${snapshot.dev_session?operatorAIReview(snapshot.dev_session.versions.find(v=>v.version===(attempt?.dev_version || snapshot.dev_session.versions.at(-1)?.version))?.evaluator_review,attempt?.dev_version,true):''}</section>` : operatorExecution(snapshot,{free3dFor:button=>freeViewWillShow(button,freeViewStateNow(snapshot)),attempt,selected,currentReplay,startingStill,attempts,trace,recording,videos,images,recordingViews,viewOptions,chosenView,streaming,active,flipStaticRows,cameraSuite,cameraLabel,noReplay:noReplayFor(snapshot)})}`;
  }

  let guidancePreviewTimer = null, guidancePreviewController = null, guidancePreviewGeneration = 0;
  let activeGuidancePreview = null;
  const guidancePreviewCache = new Map();
  function stopGuidancePreview() {
    clearTimeout(guidancePreviewTimer);
    guidancePreviewController?.abort(); guidancePreviewController = null;
    guidancePreviewGeneration++;
  }
  function bindGuidancePreview(snapshot, request, input) {
    const status = view.querySelector('[data-guidance-preview]');
    if (!status) return;
    const show = result => {
      const parameters = Object.entries(result.parameters || {}).map(([key,value]) => `${key}=${value}`).join('; ');
      status.textContent = result.status === 'unsupported'
        ? 'Unsupported controls for OpenArm. The reply remains public text; check the subsequent execution.'
        : parameters
        ? `Recognized parameters: ${parameters}. Format only; this does not confirm action changes.`
        : 'No parameter rule matched. You can still send guidance; it may not change actions.';
    };
    const schedule = () => {
      stopGuidancePreview();
      const content = input.value.trim(), generation = guidancePreviewGeneration;
      if (root.dataset.connection === 'disconnected') { status.textContent = 'Format check unavailable · Disconnected.'; return; }
      if (!content) { status.textContent = 'Enter guidance to check supported formats.'; return; }
      const scope=snapshot.run.robot?.execution_arm==='both'?{arm:view.querySelector('[data-hint-arm]')?.value,phase:view.querySelector('[data-hint-phase]')?.value,attempt_id:request.attempt_id}:null;
      const key = JSON.stringify([snapshot.run.run_id, request.request_id, content,scope]);
      if (guidancePreviewCache.has(key)) { show(guidancePreviewCache.get(key)); return; }
      status.textContent = 'Checking guidance format…';
      const current = () => generation === guidancePreviewGeneration && input.isConnected &&
        status.isConnected && input.value.trim() === content && root.dataset.connection !== 'disconnected' &&
        currentSnapshot?.run.run_id === snapshot.run.run_id &&
        actionableRequests(currentSnapshot).some(item => item.request_id === request.request_id);
      guidancePreviewTimer = setTimeout(async () => {
        const controller = new AbortController(); guidancePreviewController = controller;
        try {
          if (!current()) return;
          const response = await controlFetch(`/api/requests/${encodeURIComponent(request.request_id)}/guidance-preview`, {
            method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(scope?{content,guidance_scope:scope}:{content}), signal:controller.signal,
          });
          const result = await response.json();
          if (!current()) return;
          if (!response.ok || result.run_id !== snapshot.run.run_id || result.request_id !== request.request_id ||
              !['supported','translated','unrecognized','unsupported'].includes(result.status)) throw new Error('Format check unavailable');
          if (guidancePreviewCache.size >= 64) guidancePreviewCache.delete(guidancePreviewCache.keys().next().value);
          guidancePreviewCache.set(key,result); show(result);
        } catch (_) {
          if (current()) status.textContent = 'Format check unavailable. You can still send guidance.';
        } finally {
          if (guidancePreviewController === controller) guidancePreviewController = null;
        }
      },250);
    };
    activeGuidancePreview = {schedule};
    input.addEventListener('input',schedule);
    view.querySelectorAll('[data-hint-arm],[data-hint-phase]').forEach(select=>select.addEventListener('change',schedule));
    schedule();
  }

  function hintFormats(snapshot, request) {
    if(snapshot.dev_session?.locked?.config?.embodiment==='franka')return '<aside class="ab-hint-format" data-hint-format><p>Describe what to do next for the Franka Panda arm or Omron mobile base.</p></aside>';
    const cube = snapshot.run.suite === 'robosuite' && snapshot.run.task_id === 'cube_lift';
    const openarm = snapshot.run.suite === 'robocasa' && snapshot.run.robot?.model === 'OpenArm';
    const supportedSuite = ['robosuite', 'robocasa'].includes(snapshot.run.suite);
    const limits = snapshot.run.robot?.execution_arm==='both' ? 'Left hand / Pickup: grasp_offset_m 0–0.020. Right hand / Handoff: receiving_offset_m 0.025–0.035. Other hand and phase combinations have no parameter rule.' : openarm ? 'grasp_offset_m: 0–0.020; base motion and settling overrides are unavailable'
      : snapshot.run.suite === 'robosuite'
      ? 'grasp_offset_m: 0–0.04; approach_tolerance_m: 0.003–0.020; close_settle_steps: integer 10–40'
      : 'grasp_offset_m: 0.030–0.050; base_forward_m: 0.090–0.125; open_settle_steps: integer 10–30; close_settle_steps: integer 10–40';
    const control = openarm ? 'AB_CONTROL_V1 grasp_offset_m=0.005;'
      : snapshot.run.suite === 'robosuite'
      ? 'AB_CONTROL_V1 grasp_offset_m=0.005;approach_tolerance_m=0.004;close_settle_steps=30;'
      : 'AB_CONTROL_V1 grasp_offset_m=0.045;open_settle_steps=20;close_settle_steps=30;';
    return `<aside class="ab-hint-format" data-hint-format><p id="ab-hint-format">Free-text guidance may not change actions. Check the subsequent execution.</p>
      <p id="ab-guidance-preview" data-guidance-preview role="status" aria-live="polite">Enter guidance to check supported formats.</p>
      ${cube ? '<button type="button" data-hint-preset="en" data-preset-text="Check the grasp height and lower it slightly. Close the gripper and confirm a secure grip before lifting.">Insert example hint</button>' : ''}
      <details class="ab-hint-advanced" data-hint-advanced data-persist-detail="hint-format:${esc(request.request_id)}"><summary>Advanced parameters</summary>
        ${cube ? '<p>This example hint is supported for Lift the cube. Other free text may not change actions.</p>' : '<p>No verified example hint for this task.</p>'}
        ${supportedSuite ? `<button type="button" data-hint-preset="control" data-preset-text="${esc(control)}">Insert parameter example</button><code>${esc(control)}</code><p>Use one marker, no duplicate parameters, and an ASCII semicolon after each value. Ranges: ${esc(limits)}.</p>` : '<p>No evidence of parameter-format support for this execution target.</p>'}
        <p>Examples only fill the draft. Check subsequent execution to confirm any effect on actions.</p></details></aside>`;
  }
  function traceDetail(snapshot, request, active = true, showHint = true) {
    const trace = snapshot.traces[request.trace_id];
    const lifecycle = snapshot.request_lifecycle?.[request.request_id] || [];
    const deferred = lifecycle.some(item => item.event_type === 'request.deferred');
    const canRespond = active && actionableRequests(snapshot).some(r => r.request_id === request.request_id);
    const actions = canRespond ? request.request_type === 'hint'
      ? `<div class="ab-response-form"><label for="ab-hint-content">Your guidance</label><textarea id="ab-hint-content" aria-describedby="ab-hint-format ab-guidance-preview" maxlength="4000" placeholder="Describe the problem you observed and the changes you suggest"></textarea>${hintFormats(snapshot,request)}${snapshot.run.robot?.execution_arm==='both'?`<div data-hint-scope><label>Target hand<select data-hint-arm aria-label="Hint target hand"><option value="left">Left hand</option><option value="right">Right hand</option><option value="both">Both hands</option></select></label><label>Task phase<select data-hint-phase aria-label="Hint task phase"><option value="pickup">Pickup</option><option value="handoff">Handoff</option><option value="placement">Placement</option></select></label><p>Guidance applies to this hand and phase in the next submission.</p></div>`:''}<div class="ab-response-actions"><button class="ab-button-primary" type="button" data-respond="hint">Send guidance</button><button type="button" data-defer-request ${deferred ? 'disabled' : ''}>${deferred ? 'Deferred' : 'Handle later'}</button><button type="button" data-cancel-request>Cancel request</button></div></div>`
      : request.request_type === 'approval'
        ? `<div class="ab-response-form"><div><button class="ab-button-primary" type="button" data-respond="approve">Approve</button><button type="button" data-respond="deny">Deny</button><button type="button" data-defer-request ${deferred ? 'disabled' : ''}>${deferred ? 'Deferred' : 'Handle later'}</button><button type="button" data-cancel-request>Cancel request</button></div></div>`
        : '<div class="ab-response-form"><button type="button" data-respond="interrupt">Confirm interrupt request</button></div>' : '';
    const sameTimeline = stored(`attention.history:${snapshot.run.run_id}`) === trace?.attempt_id;
    const events = (trace?.events || []).slice(-3);
    const offset = (trace?.events?.length || 0) - events.length;
    const videos = (trace?.evidence || []).some(e => e.media_url && e.mime_type?.startsWith('video/'));
    const association=snapshot.response_evidence?.[request.request_id]?.association;
    const related = snapshot.attempts.filter(a => a.attempt_id === request.attempt_id ||
      association?.status==='linked'&&a.attempt_id===association.attempt_id);
    const hypothesis = String(trace?.hypothesis || '').trim();
    const hasHypothesis = hypothesis && !/^(unknown|unavailable|none|未知(?:[（(].*)?|未提供|未记录)$/i.test(hypothesis);
    const question = request.request_type === 'approval' ? 'Review the evidence, then approve or deny.'
      : request.request_type === 'interrupt' ? 'Review the execution evidence and confirm whether to interrupt.' : 'What changes do you suggest for the next submission?';
    const priority = requestPriority(request);
    const technical = `<details class="ab-request-technical" data-request-technical data-persist-detail="request-evidence:${esc(request.request_id)}"><summary>Evidence details</summary>
      <dl><dt>Original request reason</dt><dd>${esc(request.reason || trace?.failure?.message || 'Not recorded')}</dd><dt>Request ID</dt><dd>${esc(request.request_id)}</dd><dt>Submission ID</dt><dd>${esc(request.attempt_id)}</dd><dt>Original priority</dt><dd>${esc(request.priority || 'Not recorded')}</dd></dl>
      <div class="trace">${sameTimeline ? '<p>The full action timeline is open in Execution & History.</p>' : events.map((event, i) => {const index = offset + i; const target = replayTarget(event, trace?.recording, videos); const text = `${esc(traceTime(event, index))} · ${esc(event.operation || event.event_type)} · ${esc(event.status)}`; return `<div>${target.seconds == null ? text : `<a href="#ab-history-replay" data-request-replay="${index}" data-replay-attempt="${esc(trace.attempt_id)}" title="View the replay linked to this submission">${text}</a>`}</div>`;}).join('') || `<p>${esc(trace?.failure?.message || 'No visible actions recorded')}</p>`}</div>
      </details>`;
    const historicalHint = !active && recordedHint(snapshot,request);
    const hintSummary = historicalHint && `<div class="request-card ab-submitted-hint" data-request-hint-summary data-hint-source="${historicalHint.source}"><header><strong>${esc(historicalHint.title)}</strong><span>${esc(requestAttempt(snapshot,request))} · Help request · ${esc(requestState(request))}</span></header><blockquote>${esc(historicalHint.preview)}</blockquote></div>`;
    const summary = historicalHint ? showHint ? submittedHint(snapshot,request,true) : hintSummary : `<div class="request-card"><span class="label">${esc(requestAttempt(snapshot,request))} · ${esc(requestType(request))}${active ? '' : ` · ${esc(requestState(request))}`}</span>${priority ? `<span class="ab-request-priority" data-request-priority>${esc(priority)}</span>` : ''}<h4 data-request-reason>${esc(requestReason(request,trace))}</h4>${active ? `<p class="ab-request-question">${question}</p>` : ''}${hasHypothesis ? `<p class="ab-request-hypothesis" data-request-hypothesis>Current hypothesis: ${esc(hypothesis)}</p>` : ''}${active ? `<p class="ab-countdown" data-reply-countdown data-deadline="${esc(request.deadline_at ?? '')}" data-expired="${replyExpired(request)}" role="status">${esc(countdown(request))}</p>` : ''}</div>`;
    return `<div class="ab-request-context">${summary}
      <div class="evidence-card"><span class="label">Execution evidence</span>${selectedMomentDetails(snapshot,request)}<div class="ab-request-evidence-links">${related.map(a => { const hasReplay = Object.values(snapshot.traces).some(t => t.attempt_id === a.attempt_id && (t.evidence || []).some(e => e.media_url && e.mime_type?.startsWith('video/'))); return `<button type="button" data-history-select="${esc(a.attempt_id)}">View submission ${esc(a.index + 1)}${hasReplay ? ' replay' : ' actions'}</button>`; }).join('')}</div>${!videos ? `<p class="ab-request-gap">${events.length ? 'No video recorded. Expand the evidence to view recorded actions.' : 'No visible actions recorded; the failure location is unknown.'}</p>` : ''}${technical}</div></div>${active || historicalHint || !showHint ? '' : submittedHint(snapshot,request)}${actions}`;
  }
  function feedbackShortcut(snapshot) {
    const node=flowModel(snapshot).nodes.findLast(n=>n.kind==='response');
    if(!node)return '';
    const request=snapshot.requests.find(r=>r.request_id===node.requestId),response=snapshot.responses[request?.response_id];
    return `<button type="button" data-open-flow-node="${esc(node.key)}">${response?.responder==='advisor_proxy'?'System reply':'Reply received'} · View feedback</button>`;
  }
  function recordedHint(snapshot, request) {
    if (!request || request.request_type !== 'hint') return null;
    const response = snapshot.responses[request.response_id];
    const raw = typeof response?.content === 'string' ? response.content.trim() : '';
    if (!raw) return null;
    const source = response.responder === 'human' ? 'human' : response.responder === 'advisor_proxy' ? 'system' : 'unknown';
    const title = {human:'Your guidance',system:'System guidance',unknown:'Guidance · source unconfirmed'}[source];
    let text = raw, structured = false;
    if (source !== 'human') {
      try {
        const value = JSON.parse(raw);
        if (value && typeof value === 'object') {
          structured = true;
          text = ['guidance','diagnosis','caution'].map(key => value[key]).find(part => typeof part === 'string' && part.trim()) || 'Guidance recorded; expand to view the content.';
        }
      } catch (_) { /* Plain reply text is escaped by the caller. */ }
    }
    const characters = Array.from(text), long = characters.length > 140;
    return {response,source,title,text,structured,long,preview:long ? characters.slice(0,140).join('') + '…' : text};
  }
  function submittedHint(snapshot, request, historical = false) {
    if (!request || request.request_type !== 'hint') return '';
    // Drafts and other requests never supply missing recorded hint content.
    const hint = recordedHint(snapshot,request);
    if (!hint) {
      const hasReceipt = submissionReceipts.has(`${snapshot.run.run_id}:${request.request_id}`);
      return request.state === 'answered' || request.state === 'fallback' || request.response_id || hasReceipt
        ? '<p class="ab-hint-content-gap" data-hint-content-gap>No guidance content available</p>' : '';
    }
    return `<article class="ab-submitted-hint" data-request-reply="${esc(request.request_id)}" data-hint-source="${hint.source}"><header><strong>${hint.title}</strong><span>${esc(requestAttempt(snapshot,request))} · Help request${historical ? ` · ${esc(requestState(request))}` : ''}</span></header><blockquote data-hint-preview>${esc(hint.preview)}</blockquote>${hint.long || hint.structured ? `<details data-hint-full data-persist-detail="hint-content:${esc(request.request_id)}"><summary>View full guidance</summary><div data-hint-body>${readableReply(hint.response)}</div></details>` : ''}</article>`;
  }
  function idleGuidance(snapshot) {
    if(snapshot.dev_v2){const advisor=snapshot.dev_v2.jobs.find(j=>j.kind==='advisor'&&j.state==='claimed');return isTerminal(snapshot)?'This session has ended. Recorded assistance is available in Request history.':advisor?`Automatic Advisor is preparing guidance for v${advisor.version}. No human reply is requested.`:'Automatic Advisor assistance follows the selected policy. No human reply is requested.';}
    if (isTerminal(snapshot)) return 'This run has ended. Use New run to start another human-first test.';
    if (snapshot.station.interrupt) return stopText(snapshot) || 'Stopping execution; replies are closed.';
    if (snapshot.run.assistance_mode !== 'live_human_first') return 'Automatic Advisor assistance is enabled. Human replies are disabled for this run.';
    if (snapshot.requests.some(r => r.state === 'pending' && replyExpired(r))) return 'The reply deadline passed. Awaiting runtime handling; this request is closed.';
    if (snapshot.resources.assistance?.limit === 0) return 'Assistance budget is 0. Set a positive budget in New run to enable help requests.';
    if (snapshot.resources.assistance?.remaining <= 0) return 'No assistance credits remain. Use New run with a positive assistance budget.';
    if (feedbackRequest(snapshot)) return 'Waiting for the next help request.';
    return 'Guidance opens when the runtime sends a help request. Watch the execution while you wait.';
  }
  const devGuidancePending=new Set();
  function devGuidancePanel(snapshot){
    const s=snapshot.dev_session,c=snapshot.attention_control,hint=c?.hint;
    const waiting=hint?.state==='pending'&&!c.read_only;
    const key=hint?`${s.session_id}:${hint.request_id}`:'';
    return `${DEBUG_VIEW ? `<section class="panel detail ab-current-request" data-core-region="request" data-state="${waiting?'waiting':'idle'}" aria-label="Current Request & Reply"><div class="panel-title"><h3>Current Request & Reply</h3>${waiting?'<span>Guidance requested</span>':''}</div>
      ${waiting?`<p class="lead">Dev is waiting for your guidance before version ${esc(hint.version)}.</p><p>${esc(label(hint.reason))}</p><p><strong>Public execution feedback:</strong> ${esc(hint.feedback?.public_error||'No specific error was recorded.')}</p><details data-persist-detail="dev-guidance-trace:${esc(hint.request_id)}"><summary>Recorded actions for this request</summary><pre>${esc(JSON.stringify(hint.feedback?.action_trace||[],null,2))}</pre></details><form data-dev-guidance data-request-id="${esc(hint.request_id)}"><label>Guidance for the next submission<textarea name="content" maxlength="2000" required placeholder="Describe a correction to the next submission.">${esc(stored('attention.dev-guidance:'+key)||'')}</textarea></label><div class="ab-run-actions"><button type="submit" value="answer" ${devGuidancePending.has(key)?'disabled':''}>Send guidance & continue</button><button type="submit" value="skip" formnovalidate ${devGuidancePending.has(key)?'disabled':''}>Continue without guidance</button></div><p role="status" data-dev-guidance-message></p></form><p class="minor">Waiting counts towards the session time limit. You can change Attention policy or stop the session.</p>`:`<p class="ab-idle-request">No human reply required</p><p>${s.state==='needs_review'?'Execution outcome requires review. Automatic resumption is disabled.':c?.binding?`Attention: ${esc(policyTitle(c.active_policy))}. Guidance opens when the selected policy requests help after a public execution or code-validation failure.`:'Attention was not recorded for this older Dev session.'}</p>${hint?.content?`<blockquote data-dev-submitted-guidance>${esc(hint.content)}</blockquote>`:''}`}
      ${c?.binding?`<small>Help requests: ${esc(c.hint_count||0)} / ${esc(c.hint_limit)} · Native task outcomes stay in execution history.</small>`:''}</section>` : operatorHelp(snapshot,null)}`;
  }
  function plannerPanel(snapshot) {
    const p=snapshot.dev_v2?.planner;
    if(!p)return '';
    const end=devEndSummary(snapshot.dev_session||{});
    const closed=['completed','failed','stopped','cancelled','needs_review','budget_exhausted'].includes(snapshot.dev_session?.state);
    const rows=p.requests.map(r=>{
      const scope=r.binding.scope||{},v=snapshot.dev_v2.versions.find(v=>v.version===r.version);
      return `<article><h4>${r.request_type==='approval'?'Human action approval':'Advisor guidance'} · ${esc(r.state)} · version ${r.version}</h4>
        <p>${r.request_type==='approval'?`Allow this bounded simulation plan for ${esc(taskName(scope.task_id))}, seed ${esc(scope.seed)}: ${esc((scope.operations||[]).map(op=>op.replaceAll('_',' ').replace('.',' · ')).join(', '))}. Up to ${scope.sdk_calls} SDK calls, ${scope.control_steps} control steps and ${scope.wall_seconds}s. ${esc(r.binding.risk)}`:'Advice is recorded separately from permission to move.'}</p>
        <p>Deadline: ${esc(new Date(r.deadline_epoch*1000).toLocaleString())} · ${r.request_type==='approval'?`Action permission: ${r.state==='consumed'?`Consumed once by ${esc(r.consumed_by)}`:r.state==='approved'?'Approved, not consumed':r.state==='waiting'?'Awaiting human decision; not consumed':`Closed (${esc(r.state)}); not consumed`}`:`Guidance adoption: ${r.adopted===true?'Included in generation input':r.adopted===false?'Not adopted':['waiting','answered'].includes(r.state)?closed?'No generation association recorded (run ended)':'Pending generation association':'Not adopted (request closed)'}`}</p>
        ${r.request_type==='approval'&&r.state==='invalidated'&&r.terminal_reason==='authorization_exhausted'?'<p>Action permission closed · Original authorization or budget exhausted. This action was not executed.</p>':''}
        ${r.request_type==='approval'?`<p>Waiting owner: ${esc(snapshot.dev_v2.lifecycle?.waiting_owner?.pid??'No live owner')}${snapshot.dev_v2.lifecycle?.recovery_available?' · Continue experiment to resume the original wait; its deadline is unchanged.':''}</p>`:''}
        ${r.request_type==='approval'&&r.state==='waiting'?`<label>Independent human capability<input type="password" autocomplete="off" data-planner-capability="${esc(r.request_id)}"></label><button data-planner-decision="${esc(r.request_id)}" data-approved="true">Approve this action</button><button data-planner-decision="${esc(r.request_id)}" data-approved="false">Reject this action</button>`:''}
        <details data-persist-detail="planner-${esc(r.request_id)}"><summary>Source and exact permission binding</summary><pre>${esc(v?.source_text||'Source unavailable')}</pre><pre>${esc(JSON.stringify(r,null,2))}</pre></details></article>`;
    }).join('');
    return `<div data-planner-panel data-planner-details><h4>Action permissions and work while waiting</h4>${end.review?'<p>Review required · Unresolved work and any unknown paid holds remain recorded.</p>':''}${rows||'<p>No action approval requested yet.</p>'}
      ${p.work.map(w=>`<p>${esc(w.kind)} preparation: ${esc(w.state)} · ${w.actual_seconds!=null?`${esc(w.actual_seconds)}s`:closed?'Not settled · Review required':'pending'}. ${esc(w.dependency)} ${w.result?`<a href="${esc(devFile(snapshot.dev_session,w.result.uri))}" target="_blank" rel="noopener">Read actual work</a>`:''}</p>`).join('')}
      </div>`;
  }
  function bindPlanner(snapshot) {
    view.querySelectorAll('[data-planner-decision]').forEach(b=>b.addEventListener('click',async()=>{
      const r=snapshot.dev_v2.planner.requests.find(r=>r.request_id===b.dataset.plannerDecision);
      const input=[...view.querySelectorAll('[data-planner-capability]')].find(i=>i.dataset.plannerCapability===r.request_id);
      b.disabled=true;
      try {
        const response=await controlFetch(`/api/dev-v2/experiments/${snapshot.dev_v2.experiment_id}/approvals/${r.request_id}/decision`,{method:'POST',headers:{'Content-Type':'application/json','X-Attention-Human-Token':input.value},body:JSON.stringify({binding:r.binding,approved:b.dataset.approved==='true',response_id:crypto.randomUUID()})});
        input.value='';const result=await response.json();if(!response.ok)throw Error(result.error||response.status);
        lastRendered='';await refresh();
      } catch(error) {view.querySelector('#ab-live-message').textContent=error.message;b.disabled=false;}
    }));
  }
  // Attention mechanism presentation: server permissions and persisted records.
  // The server decides what may still be done with a request (permitted_actions). A server or
  // record that predates the field keeps the controls it always had; actions added later, such as
  // ignoring a request, are only ever shown when the server says they exist.
  const LEGACY_REQUEST_ACTIONS = new Set(['respond_hint','approve_or_deny','confirm_interrupt','defer','cancel']);
  function requestAllowed(request, action) {
    if (!request) return false;
    if (!Array.isArray(request.permitted_actions)) return LEGACY_REQUEST_ACTIONS.has(action);
    return request.permitted_actions.includes(action);
  }
  function requestMechanismDetails(snapshot, chosen) {
    const rows = snapshot.request_timeline?.requests || [];
    return `<div data-attention-requests>${(snapshot.requests || []).map(request => {
      const explanation=request.explanation || {}, timeline=rows.find(row=>row.request_id===request.request_id);
      const disposition=snapshot.request_dispositions?.[request.request_id]?.disposition || timeline?.disposition;
      const active=chosen?.request_id===request.request_id;
      return `<details data-persist-detail="mechanism:${esc(request.request_id)}"><summary>${esc(requestType(request))} · ${esc(request.state)}${disposition?` · Reply ${esc(disposition)}`:''}</summary>
        <p>${esc(explanation.why || request.reason || 'Reason not recorded')}</p>
        <p>Priority: ${esc(request.priority || 'Not recorded')} · Deadline: ${request.deadline_at==null?'None':esc(dateTime(request.deadline_at))}</p>
        ${explanation.assistance_requested?`<p>${esc(explanation.assistance_requested)}</p>`:''}${explanation.while_waiting?`<p>${esc(explanation.while_waiting)}</p>`:''}
        ${explanation.agent_hypothesis?`<p>Hypothesis: ${esc(explanation.agent_hypothesis)}</p>`:''}
        ${timeline?`<p>Response latency: ${timeline.response_latency_seconds==null?'No reply recorded':`${esc(number(timeline.response_latency_seconds))} s`}</p><ol>${timeline.transitions.map(item=>`<li>${esc(item.state)} · ${item.at==null?'Time unrecorded':esc(dateTime(item.at))}</li>`).join('')}</ol>${timeline.used_response?`<p>Reply used: ${esc(timeline.used_response.content)}</p>`:''}${timeline.execution_links.map(item=>`<p>Guided execution: ${esc(item.execution_id)}</p>`).join('')}`:''}
        ${active?`<div class="op-controls">${requestAllowed(request,'defer')?'<button type="button" data-defer-request>Handle later</button>':''}${requestAllowed(request,'ignore')?'<button type="button" data-ignore-request>Ignore · use Advisor fallback</button>':''}${requestAllowed(request,'cancel')?'<button type="button" data-cancel-request>Cancel request</button>':''}</div>`:''}</details>`;
    }).join('')}</div>`;
  }
  function attentionRunContext(snapshot) {
    const lock=snapshot.lock, work=snapshot.autonomous_work;
    const workState=work?.state || work?.status || (work?.blocked?.length?'blocked':work?.continuing_while_waiting?.length?'continuing while waiting':work?.running?.length?'running':'idle');
    return `${lock?`<details data-run-lock data-persist-detail="run-lock"><summary>Locked run conditions</summary><p>Policy switchable: ${esc(String(lock.policy_switchable))} · Ranking eligible: ${esc(String(lock.ranking_eligible))}</p><pre>${esc(JSON.stringify(lock.conditions || lock,null,2))}</pre></details>`:''}${work?`<p data-autonomous-work>Autonomous work: ${esc(workState)}${work.reason?` · ${esc(work.reason)}`:''}${work.blocked_by?` · ${esc(typeof work.blocked_by==='string'?work.blocked_by:JSON.stringify(work.blocked_by))}`:''}</p>${(work.blocked || []).map(item=>`<p>Blocked: ${esc(item.kind)} · ${esc(item.reason || item.waiting_for || item.depends_on || 'Details unavailable')}</p>`).join('')}`:''}`;
  }
  function resourceContext(snapshot) {
    return `<div data-resource-reservations>${Object.entries(snapshot.resources || {}).map(([name,value])=>`<p>${esc(label(name))} reserved: ${value.reserved==null?'Not tracked':esc(number(value.reserved))}${name==='gpu_seconds'?` · GPU used: ${value.used==null?'Not tracked':esc(number(value.used))+' s'} · ${value.budgeted===false?'No budget set':'Budgeted'}<br><small>${esc(value.coverage || 'GPU coverage unavailable')}</small>`:''}</p>`).join('')}</div>`;
  }
  function bindAttentionPanels(snapshot,chosen) {
    const region=view.querySelector('[data-core-region="request"]');
    if(region && !snapshot.dev_session) {
      // Folded while idle so the request region stays compact; open when someone has to act.
      const waiting=actionableRequests(snapshot).length>0;
      // A sibling after the region, not inside it: the idle request region has a height budget.
      region.insertAdjacentHTML('afterend',`<details class="panel ab-attention-mechanism" data-attention-mechanism data-persist-detail="attention-mechanism:${esc(snapshot.run.run_id)}"${waiting?' open':''}><summary>Evidence and explanations</summary>${requestMechanismDetails(snapshot,chosen)}</details>`);
    }
    if(!snapshot.dev_session) {
      view.querySelector('[data-run-settings]')?.insertAdjacentHTML('beforeend',attentionRunContext(snapshot));
      view.querySelector('[data-resource-details]')?.insertAdjacentHTML('beforeend',resourceContext(snapshot));
      const allowed={hint:'respond_hint',approve:'approve_or_deny',deny:'approve_or_deny',interrupt:'confirm_interrupt'};
      view.querySelectorAll('button[data-respond]').forEach(button=>{if(!requestAllowed(chosen,allowed[button.dataset.respond]))button.remove();});
      for(const [selector,action] of [['[data-defer-request]','defer'],['[data-cancel-request]','cancel'],['[data-ignore-request]','ignore']]) {
        [...view.querySelectorAll(selector)].forEach((button,index)=>{if(!requestAllowed(chosen,action)||index>0)button.remove();});
      }
    }
  }
  // End Attention mechanism presentation.

  function bindAgentReply(snapshot){
    const form=view.querySelector('[data-agent-reply]');if(!form)return;
    const execution=form.dataset.executionId,key='attention.agent-reply:'+execution,message=form.querySelector('[data-agent-reply-message]');
    const send=async payload=>{
      form.querySelectorAll('button').forEach(b=>b.disabled=true);
      try{
        const response=await controlFetch(`/api/dev-v2/experiments/${encodeURIComponent(snapshot.dev_v2.experiment_id)}/help-reply`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cell:form.dataset.cell,execution_id:execution,...payload})});
        const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
        stored(key,null);stored('attention.agent-assisted:'+execution,null);lastRendered='';await refresh();
      }catch(error){message.textContent=`Reply not sent: ${DEBUG_VIEW?error.message:plainError(error.message)}`;form.querySelectorAll('button').forEach(b=>b.disabled=false);}
    };
    form.elements.assisted.addEventListener('change',()=>stored('attention.agent-assisted:'+execution,String(form.elements.assisted.checked)));
    const input=form.elements.content,grow=()=>{input.style.height='auto';input.style.height=Math.min(140,input.scrollHeight)+'px';};
    input.addEventListener('input',()=>{stored(key,input.value);grow();});
    input.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();form.requestSubmit();}});
    // 11-28 (DIY hint): a typed hint in the conversation is pinned to the moment its card shows (no marks, no picture).
    const pinned=()=>{const chip=/^e\d{6}$/.test(execution)&&view.querySelector?.(`[data-hint-pinned="${execution}"],[data-feed-wait] [data-hint-open="${execution}"],.c2-dock [data-hint-open="${execution}"]`),f=chip&&typeof helpFrame==='function'&&helpFrame(execution);return f?{anchor:{practice:f.tryNo,name:f.name,execution_id:execution,start:f.at,end:f.at,mode:'3d'},marks:[]}:null;};
    form.addEventListener('submit',event=>{event.preventDefault();if(form.reportValidity()){const hint=pinned();send({content:input.value,assisted:form.elements.assisted.checked,...(hint?{hint}:{})});}});
    grow();updateAgentClock();
    form.querySelector('[data-hr-skip]').addEventListener('click',()=>send({skip:true}));
  }
  function bindDevGuidance(snapshot){
    const form=view.querySelector('[data-dev-guidance]');if(!form)return;
    const sid=snapshot.dev_session.session_id,key=`${sid}:${form.dataset.requestId}`;
    form.elements.content.addEventListener('input',()=>stored('attention.dev-guidance:'+key,form.elements.content.value));
    form.addEventListener('submit',async event=>{
      event.preventDefault();const skip=event.submitter?.value==='skip';
      if(devGuidancePending.has(key)||(!skip&&!form.reportValidity()))return;
      devGuidancePending.add(key);form.querySelectorAll('button').forEach(b=>b.disabled=true);
      try{
        const response=await controlFetch(`/api/dev/sessions/${encodeURIComponent(sid)}/attention-guidance`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({request_id:form.dataset.requestId,content:skip?'':form.elements.content.value.trim(),skip})});
        const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
        stored('attention.dev-guidance:'+key,null);lastRendered='';await refresh();
      }catch(error){form.querySelector('[data-dev-guidance-message]').textContent=DEBUG_VIEW ? error.message : plainError(error.message);}
      finally{devGuidancePending.delete(key);form.querySelectorAll('button').forEach(b=>b.disabled=false);}
    });
  }
  function requestPanel(snapshot, chosen) {
    if (snapshot.dev_session && !snapshot.dev_v2) return devGuidancePanel(snapshot);
    const history = snapshot.requests.filter(request => !actionableRequests(snapshot).some(r => r.request_id === request.request_id));
    const historical = history.find(request => request.request_id === selectedRequest);
    const expired = snapshot.requests.find(r => r.state === 'pending' && r.mode === 'live_human_first' && replyExpired(r));
    const otherPending = actionableRequests(snapshot).filter(r => r.request_id !== chosen?.request_id);
    const feedback = chosen ? null : feedbackRequest(snapshot);
    const reply = submittedHint(snapshot,feedback);
    return `${DEBUG_VIEW ? `<section class="panel detail ab-current-request" data-core-region="request" data-state="${chosen ? 'active' : 'idle'}" aria-label="Current Request & Reply"><div class="panel-title"><h3>Current Request & Reply</h3>${chosen ? chip('pending', 'Awaiting your decision') : ''}</div>${chosen ? `${otherPending.length ? `<nav aria-label="Other pending requests">${otherPending.map(r => requestRow(snapshot,r)).join('')}</nav>` : ''}${traceDetail(snapshot, chosen)}` : `<div class="ab-idle-row"><p class="ab-idle-request">No action required</p>${feedbackShortcut(snapshot)}</div><p class="ab-idle-guidance" data-idle-guidance>${esc(idleGuidance(snapshot))}</p>${expired ? `<p data-reply-countdown data-deadline="${esc(expired.deadline_at)}" data-expired="true">${esc(countdown(expired))}</p>` : ''}`}${reply}
      ${history.length ? `<details class="ab-request-history" data-request-history data-persist-detail="requests"><summary>Request history · ${history.length} </summary><div class="inbox-list">${history.map(r => requestRow(snapshot,r)).join('')}</div>${historical ? traceDetail(snapshot, historical, false, Boolean(chosen) || feedback?.request_id !== historical.request_id) : '<p class="minor">Select a historical request to view its evidence.</p>'}</details>` : ''}</section>` : operatorHelp(snapshot,chosen)}`;
  }
  function mdLite(html) {
    return DEBUG_VIEW?html:html.replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>').replace(/`([^`]+)`/g,'$1');
  }
  function readableReply(response) {
    return mdLite(readableReplyRaw(response));
  }
  function readableReplyRaw(response) {
    if(!response?.content)return '';
    if(response.responder==='human')return `<p>${esc(response.content)}</p>`;
    try {
      const value=JSON.parse(response.content);
      if(value&&typeof value==='object'&&!Array.isArray(value)) {
        const parts=[['guidance','Guidance'],['diagnosis','Explanation'],['caution','Caution']].filter(([key])=>typeof value[key]==='string');
        if(parts.length)return parts.map(([key,title])=>`<div class="ab-reply-part"><b>${title}</b><p>${esc(value[key])}</p></div>`).join('');
      }
    }catch(_){ /* Original text remains safe and accessible. */ }
    return `<p>${esc(response.content)}</p>`;
  }
  function observationPanel(snapshot, request) {
    const evidence=snapshot.response_evidence?.[request.request_id];
    const response=snapshot.responses[request.response_id];
    const receipt=submissionReceipts.get(`${snapshot.run.run_id}:${request.request_id}`);
    const submitted=evidence?.submission?.response_id||response?.response_id||receipt?.response_id;
    const hasSubmission=submitted||receipt||request.state==='answered';
    const linked=evidence?.association?.status==='linked'&&snapshot.attempts.find(a=>a.attempt_id===evidence.association.attempt_id);
    const comparison=evidence?.control_comparison;
    const controls=comparison?.status==='visible_commands_differ'?'Visible commands changed':comparison?.status==='visible_commands_unchanged'?'Visible commands unchanged':'Insufficient evidence';
    const native=evidence?.native_outcome;
    const compilation=snapshot.response_uses?.[request.request_id]?.guidance_compilation;
    return `<div class="ab-feedback-layers" data-adoption-evidence><article data-feedback-layer="submission"><h4>Submission</h4><strong>${hasSubmission?'Sent · Received':'Submission unconfirmed'}</strong>${response?.content?`<details data-persist-detail="reply:${esc(request.request_id)}"><summary>View reply</summary>${readableReply(response)}</details>`:''}</article>
      <article data-feedback-layer="association"><h4>Execution Association</h4><strong>${linked?`Linked to submission ${linked.index+1}`:'Not associated · Unconfirmed'}</strong>${linked?`<button type="button" data-node-replay="${esc(linked.attempt_id)}">View replay</button>`:''}</article>
      <article data-feedback-layer="control"><h4>Action Changes</h4><strong>${esc(controls)}</strong><small>Actual action changes unconfirmed</small>${compilation?`<details data-guidance-compilation><summary>Guidance processing record</summary><p>Original: ${esc(compilation.original)}</p><p>Passed to policy: ${esc(compilation.compiled)}</p><p>Parsed parameters: ${esc(JSON.stringify(compilation.parameters))} · Rule ${esc(compilation.rule||'No match')}</p><p>The example hint and legacy Chinese preset are supported only for Lift the cube. Other free text may not change actions. Compare parsed parameters with actual commands.</p></details>`:''}<details><summary>Command comparison details</summary><pre>${esc(JSON.stringify({before:comparison?.before||[],after:comparison?.after||[],trace_digests:evidence?.trace_digests||{}},null,2))}</pre></details></article>
      <article data-feedback-layer="native"><h4>Native Task Outcome</h4><strong>${native?.status==='verified'&&typeof native.value==='boolean'?native.value?'Task successful':'Task unsuccessful':'Unconfirmed · outcome pending'}</strong></article></div><p class="ab-evidence-limit">Whether this reply caused action changes still needs verification.</p>`;
  }
  function feedbackRequest(snapshot) {
    const hasFeedback = r => r.state === 'answered' || r.state === 'fallback' || r.response_id ||
      snapshot.response_evidence?.[r.request_id] || snapshot.response_uses?.[r.request_id] || submissionReceipts.has(`${snapshot.run.run_id}:${r.request_id}`);
    return snapshot.requests.find(r => r.request_id === selectedRequest && hasFeedback(r)) ||
      [...snapshot.requests].sort((a,b) => b.created_at - a.created_at).find(hasFeedback);
  }
  // Operator presentation: no changes to evidence, decisions or request payloads.
  const WAIT_RING_CIRCUMFERENCE=2*Math.PI*9;
  function waitCountdown(deadline,now,totalSeconds) {
    const end=typeof deadline==='string'?Date.parse(deadline):Number(deadline)*1000;
    if(!Number.isFinite(end))return null;
    const remaining=Math.max(0,Math.ceil((end-now)/1000)),total=Math.max(1,Number(totalSeconds)||remaining||1);
    return {remaining,late:remaining>0&&remaining<=30,ended:remaining===0,gone:now>=end+5000,
      dashoffset:WAIT_RING_CIRCUMFERENCE*(1-Math.min(1,remaining/total))};
  }
  function waitingRequest(snapshot) {
    const approval=snapshot?.dev_v2?.planner?.requests?.find(r=>r.request_type==='approval'&&r.state==='waiting'&&r.deadline_epoch!=null);
    if(approval)return {deadline:approval.deadline_epoch,created:approval.created_at};
    // Benchmark AdvisorProxy requests have no human reply window.
    if(snapshot?.dev_v2)return null;
    const request=(snapshot?.requests||[]).find(r=>r.state==='pending'&&r.deadline_at!=null&&r.mode==='live_human_first');
    return request?{deadline:request.deadline_at,created:request.created_at}:null;
  }
  function resourceRows(snapshot) {
    const resources=snapshot.resources,s=snapshot.dev_session;
    if(snapshot.agent){
      // 11-24 (user): Remote help has no cap; the harness's stand-in budget (UNLIMITED_HELP) shows as "no limit".
      const unlimitedHelp=key=>key==='help'&&Number(a.limits[key])>=1000;  // dev_agent_ledger.UNLIMITED_HELP
      const a=snapshot.agent,resource=key=>({used:a.counts[key]??0,limit:unlimitedHelp(key)?null:a.limits[key],unlimited:(['moving_executions','read_only_probes'].includes(key)&&a.limits[key]===null)||unlimitedHelp(key)});
      return [['formal_versions','Versions',resource('formal_versions')],['executions','Practices',resource('moving_executions')],['probes','Probes',resource('read_only_probes')],['help_count','Help',resource('help')],['eval_calls','Eval',{used:a.counts.eval_runs??0,limit:a.limits.formal_versions}],['wall_seconds','Total time',resources.wall_seconds,true]];
    }
    const attempts=s?resources.executions:{used:snapshot.attempts.length,limit:snapshot.task_plan?.max_attempts ?? launches.find(l=>l.run_id===snapshot.run.run_id)?.locked?.max_attempts};
    return [['executions','Submissions',attempts],['eval_calls','Reviews requested',snapshot.dev_eval_enabled?resources.eval_calls:null],['help_count','Help requests',resources.help_count || resources.assistance || (snapshot.attention_control?.hint_limit != null?{used:snapshot.attention_control.hint_count,limit:snapshot.attention_control.hint_limit}:null)],['help_wait_seconds','Waiting for replies',s?resources.help_wait_seconds:null,true],['model_calls','AI plan rewrites',s?(resources.model_calls || resources.dev_calls):null],['execution_seconds','Robot run time',resources.execution_seconds,true],['wall_seconds','Total time',resources.wall_seconds || (!s?{used:null,limit:null}:null),true]];
  }
  // ---- operator polish helpers ----
  function epoch(value) {if(value==null||value==='')return null;if(typeof value==='number')return value>1e12?value/1000:value;const t=Date.parse(value);return Number.isNaN(t)?null:t/1000;}
  function humanDuration(seconds) {const v=Math.max(0,Math.round(Number(seconds)||0));return v<60?`${v} s`:v<3600?`${Math.round(v/60)} min`:`${Math.round(v/360)/10} h`;}
  function relativeTime(value,fallback='') {
    const at=epoch(value);if(at==null)return fallback;
    const diff=Date.now()/1000-at;
    if(diff<45)return 'just now';if(diff<3600)return `${Math.max(1,Math.round(diff/60))} min ago`;
    if(diff<86400)return `${Math.round(diff/3600)} h ago`;if(diff<86400*14){const days=Math.round(diff/86400);return `${days} day${days===1?'':'s'} ago`;}
    return fallback||new Date(at*1000).toLocaleDateString('en-US',{month:'short',day:'numeric'});
  }
  function recordTone(r) {
    if(r.lobby)return window.Lobby.tone(r);
    const status=String(r.status||'');
    if(recordIsActive(r))return Number(r.pending_hints||0)>0?'waiting':'running';
    if(status==='needs_review')return /infrastructure|dispatch unknown|outcome_unknown/i.test(String(r.reason||''))?'failed':'waiting';
    if(['failed','condition_invalid','timed_out','budget_exhausted'].includes(status)||r.all_attempts_failed)return 'failed';
    if(r.agent&&!recordIsActive(r))return r.agent_solved?'success':'failed';
    if(status==='succeeded')return 'success';
    return 'idle';
  }
  function sidebarMatches(r) {
    // 11-11 (user): the flat list has no status filter any more, so a status picked earlier (still saved in this
    // browser) must not hide runs there; the grouped/debug list keeps its status chips.
    if(!DEBUG_VIEW&&runListMode==='flat')return true;
    const tone=recordTone(r);
    return sidebarFilter==='all'||(sidebarFilter==='queued'&&tone==='queued')||(sidebarFilter==='running'&&tone==='running')||(sidebarFilter==='needs'&&tone==='waiting')||(sidebarFilter==='failed'&&tone==='failed')||(sidebarFilter==='succeeded'&&tone==='success');
  }
  function sidebarFilters(records) {
    const count=key=>key==='all'?records.length:records.filter(r=>({running:'running',queued:'queued',needs:'waiting',failed:'failed',succeeded:'success'})[key]===recordTone(r)).length;
    const items=[['all','All'],['running','Running'],['needs','Needs you'],...(window.Lobby?.enabled?[['queued','Queued']]:[]),['failed','Failed'],['succeeded',window.Lobby?.enabled?'Solved':'Succeeded']];
    return `<div class="op-filter" role="group" aria-label="Filter runs">${items.map(([key,name])=>`<button type="button" data-op-filter="${key}" aria-pressed="${sidebarFilter===key}">${name}<i>${count(key)}</i></button>`).join('')}</div>`;
  }
  // The backend could not dispatch/finish the execution: not something the robot did wrong.
  function systemFailure(snapshot) {
    const s=snapshot.dev_session;
    if(!s)return false;
    return /infrastructure|dispatch unknown|outcome_unknown/i.test(String(s.reason||''));
  }
  function neverStarted(snapshot) {
    return systemFailure(snapshot) && !Number(snapshot.resources?.executions?.used ?? snapshot.dev_session?.used?.executions ?? 0);
  }
  function operatorState(snapshot) {
    const last=operatorLast(snapshot),outcome=snapshot.eval?.native_outcomes?.[last?.attempt_id];
    const success=(outcome?.evaluated===true&&outcome.native_success===true)||snapshot.eval?.native_success===true;
    const phase=snapshot.dev_v2?.lifecycle?.phase;
    if(snapshot.run.status==='condition_invalid')return 'condition_invalid';
    if(snapshot.run.status==='needs_review')return 'review';
    if(snapshot.run.status==='not_started')return 'not_started';
    if(snapshot.run.status==='cancelled'||snapshot.run.status==='stopped')return 'cancelled';
    if(snapshot.run.status==='failed'||snapshot.run.status==='timed_out')return 'failed';
    return phase && !['sdk','terminal'].includes(phase) ? phase : success?'success':isTerminal(snapshot)?'failed':operatorWaiting(snapshot)?'waiting':'running';
  }
  let toastTimer=null;
  function toast(message,tone='info') {
    let el=document.querySelector('.op-toast');
    if(!el){el=document.createElement('div');el.className='op-toast';el.setAttribute('role','status');el.setAttribute('aria-live','polite');root.append(el);}
    el.textContent=message;el.dataset.tone=tone;el.dataset.show='true';
    clearTimeout(toastTimer);toastTimer=setTimeout(()=>{el.dataset.show='false';},3200);
  }
  // Frames are published once per simulator control step. While the planner thinks (often 20-60 s) the simulator is
  // not stepped, the robot does not move and no new picture exists: that is not a broken feed, so say so.
  function stalePictureCopy(phase, age) {
    const wait = age == null ? '' : ` · ${Math.round(age)} s`;
    if (phase === 'planner_prepare') return `The robot is planning its next move. The picture stays still until it moves${wait}`;
    if (phase === 'env_create') return `Setting up the simulator${wait}`;
    if (phase === 'sdk_running' || phase === 'execute') return `Waiting for the next picture from the robot${wait}`;
    return `Waiting for the next picture${wait}`;
  }
  function operatorPolicyChoice(id) {
    return ({autonomous:['Never asks for help','The robot works on its own.'],
      demo_first:['Starts from a human demo','Watches a human demonstration of this task first, then works alone.'],
      reactive_help:['Asks for help after each failed submission','An advisor reviews every failure and suggests a fix.'],
      retry_k_then_ask:['Asks after repeated failures','Asks only after several failures in a row.'],
      budget_matched_random_escalation:['Asks at random moments','A test control that spends the same help budget at random.'],
      trace_aware_hint_only:['Asks using what the robot just did','Picks the hint from the robot\'s recent actions.'],
      full_trace_aware_attention_planner:['Plans help from the full action history','Uses everything the robot did; stops if it needs an approval.']})[id] || [label(id),''];
  }
  function operatorPolicyPanel({c,run,readOnly,pending,request,local,selectedDev}) {
    const ids=(c?.binding?.allowed_policies||(selectedDev?[]:['autonomous','reactive_help','trace_aware_hint_only','full_trace_aware_attention_planner','retry_k_then_ask']));
    const requested=local?.state==='Requested'?local.policy_id:request?.state==='Pending'?request.policy_id:null;
    const intro=readOnly?'This help strategy is read-only for this record.':requested?`Change requested: ${operatorPolicyChoice(requested)[0]}. It takes effect from the next submission, once the robot reaches a safe point.`:'You can change this while the run is going. A change takes effect from the next submission.';
    const items=ids.map(id=>{
      const [title,text]=operatorPolicyChoice(id),current=c?.active_policy===id,wanted=requested===id;
      const chip=current?(requested&&!wanted?'Current':'Current'):wanted?'Requested':'';
      return `<button type="button" role="radio" aria-checked="${current||wanted}" data-attention-policy="${esc(id)}" aria-pressed="${current}" data-state="${current?'Active':wanted?'Requested':'Available'}" ${readOnly||pending||current?'disabled':''}><i class="op-radio" aria-hidden="true"></i><span class="op-pol-text"><b>${esc(title)}</b><small>${esc(text)}</small></span>${chip?`<em class="op-pol-chip" data-chip="${current?'current':'requested'}">${chip}</em>`:''}</button>`;
    }).join('');
    return `<section class="ab-policy-controller op-policy" data-policy-controller data-run="${esc(run?.run_id||'')}" aria-label="Help strategy"><p class="op-policy-intro" data-state="${readOnly?'ended':requested?'requested':'open'}">${esc(intro)}</p><div class="ab-policy-cards op-policy-list" role="radiogroup" aria-label="Help strategy">${items}</div>${request?.state==='Pending'?'<button type="button" data-cancel-policy>Cancel pending switch</button>':''}${request?`<p data-policy-request hidden>${esc(request.state)} · ${esc(policyTitle(request.policy_id))}</p>`:''}${/unconfirmed|could not|failed/i.test(sidebarMessage)?`<p role="status" data-sidebar-message>${esc(sidebarMessage)}</p>`:''}</section>`;
  }
  function operatorHeading(number, title, question) {
    return `<div class="panel-title op-heading"><span class="op-number">${number}</span><h3>${title}</h3><span>${question}</span></div>`;
  }
  function plainAction(operation, debug = DEBUG_VIEW, parameters = null, previousWidth = null) {
    if (debug) return String(operation || 'Robot action');
    // Single-arm Franka names; keep the existing OpenArm labels below unchanged.
    const franka={'arm.move_joints':'Moved the arm to a pose','sensors.get_joint_positions':"Read the robot's position",'sensors.get_eef_pose':"Read the robot's position",'sensors.get_gripper_width':'Checked gripper width','sensors.get_base_pose':'Checked base position','sensors.get_camera_frame':'Looked with the camera'};
    if(franka[operation])return franka[operation];
    if(operation==='gripper.move_to'){
      const grip=frankaGripperCommand(operation,parameters,previousWidth);
      return {close:'Closed the gripper',open:'Opened the gripper'}[grip.operation]||'Moved the gripper';
    }
    const bare={find_objects:'Looked for the objects',segment_camera_3d:'Looked with the camera',segment_camera:'Looked with the camera',to_world:'Converted a camera point to the world',get_observation:'Checked arm position',pixel_to_world:'Located a point in the camera image',move_to_position:'Moved the arm to a target',move_delta:'Moved the arm a small step',move_normalized:'Moved the base',plan_to_position:'Planned the arm path',open:'Opened the gripper',close:'Closed the gripper',run_policy:'Ran the robot plan'};
    if (bare[operation]) return bare[operation];
    const exact = {'sensors.find_objects':'Looked for the objects','yolo.segment_camera_3d':'Looked with the camera','yolo.segment_camera':'Looked with the camera','yolo.to_world':'Converted a camera point to the world','sensors.get_observation':'Checked arm position','sensors.pixel_to_world':'Located a point in the camera image','base.move_delta':'Moved the base','base.move_normalized':'Moved the base','base.get_state':'Checked base position','base.get_full_state':'Checked base position'};
    if (exact[operation]) return exact[operation];
    const match = String(operation || '').match(/^(?:(left|right)_)?(gripper|arm)\.(open|close|move_delta|move_to_position|move_to_pose|plan_to_position)$/);
    if (!match) return 'Robot action';
    const side = match[1] ? match[1] + ' ' : '';
    const actions = {open:`Opened ${side}gripper`,close:`Closed ${side}gripper`,move_delta:`Moved ${side}arm a small step`,move_to_position:`Moved ${side}arm to a target`,move_to_pose:`Moved ${side}arm to a target`,plan_to_position:`Planned ${side}arm path`};
    return ((match[2] === 'gripper' && ['open','close'].includes(match[3])) || (match[2] === 'arm' && !['open','close'].includes(match[3]))) ? actions[match[3]] : 'Robot action';
  }
  function frankaGripperCommand(operation, parameters, previousWidth = null) {
    if(!/^gripper\.(open|close|move_to)$/.test(String(operation||'')))return null;
    const op=operation.split('.').at(-1);
    if(op!=='move_to')return {operation:op,width:op==='open'?.08:0};
    const width=parameters?.args?.[0]??parameters?.kwargs?.width;
    if(typeof width!=='number'||!Number.isFinite(width)||width<0||width>.08)return {operation:op,width:null};
    // Prefer direction after a successful command; without history use the aperture midpoint.
    const direction=previousWidth!==null&&width!==previousWidth?(width<previousWidth?'close':'open'):(width<=.04?'close':'open');
    return {operation:direction,width};
  }
  function plainEvent(event, previousWidth = null) {
    const op=event?.operation||event?.event_type, type=String(event?.event_type||'');
    if (DEBUG_VIEW) return String(op || 'Robot action');
    const skill={left_motion:'Moved the left arm',right_motion:'Moved the right arm',synchronous_motion:'Moved both arms together',left_gripper_open_close:'Operated the left gripper',right_gripper_open_close:'Operated the right gripper'};
    if (skill[op]) return skill[op];
    if (op==='run_policy') return event.status==='failed'?'The robot plan stopped':/finished/.test(type)?'Finished the robot plan':'Started the robot plan';
    if (type==='sdk.bimanual_control') return op==='state'?'Checked both arms':'Moved both arms';
    if (type==='sdk.gripper_command' && op==='grasp') return 'Grasped with the gripper';
    if (type==='sdk.arm_command' && op==='move_joints') return 'Moved the arm';
    const qualified=event?.embodiment==='franka'&&event.source&&!String(op||'').includes('.')?`${event.source}.${op}`:op;
    return plainAction(qualified,DEBUG_VIEW,event?.arguments,previousWidth);
  }
  function plainError(error) {
    let text = String(error || '').trim();
    while (/^(RuntimeError|ValueError|Exception):\s*/i.test(text)) text = text.replace(/^(RuntimeError|ValueError|Exception):\s*/i,'').trim();
    const map = [
      [/joint tracking exceeds|mrad/i,'the arm moved too abruptly, so the safety controller halted it'],
      [/PlanningRejected|rejected by curobo|read_only_arm_plan_rejected|continuous_command_validation_rejected|official_ik_non_success|ik_non_success|goal_joint_margin_below_execution_limit|base_path_rejected|planning_rejected/i,'the motion planner refused the move (out of reach or would collide)'],
      [/slipped|grasp lost during/i,'the item slipped out of the gripper'],
      [/not uniquely visible|is required/i,"the robot couldn't clearly see the item"],
      [/infrastructure|dispatch unknown|outcome_unknown/i,"a system problem stopped it (not the robot's fault)"],
      [/finished but the task goal was not verified/i,'the robot finished its moves, but the task was not completed'],
      [/timeout|timed out/i,'the action took too long'],
      [/budget|limit/i,'it ran out of its allowed budget'],
    ];
    for (const [pattern,copy] of map) if (pattern.test(text)) return copy;
    // A short English sentence is the only permitted verbatim fallback.
    return text.length < 120 && /[A-Za-z]/.test(text) && /^[\x20-\x7e]+$/.test(text) && !/[_{}(\\/]|\b[a-z][a-z\d]*\.[a-z][a-z\d]*/i.test(text) && !/\b[0-9a-f]{12,}\b|SHA256|authorization|api.?key|token|password|secret|traceback|bearer/i.test(text) ? text : 'the robot hit an execution error';
  }
  function operatorTime(seconds) {
    const value = Math.max(0, Math.round(Number(seconds) || 0));
    return `${Math.floor(value / 60)}:${String(value % 60).padStart(2,'0')}`;
  }
  function operatorPolicy(snapshot) {
    const id = snapshot.attention_control?.active_policy || snapshot.run.policy_id;
    const config = snapshot.attention_control?.binding || snapshot.dev_session?.locked?.config || {};
    const retry = config.retry_k ?? config.policy_config?.retry_k ?? config.policy_parameters?.retry_k ?? snapshot.task_plan?.retry_k;
    return ({autonomous:'Never asks for help',demo_first:'Starts from a human demo',reactive_help:'Ask for help after each failed submission',retry_k_then_ask:retry == null ? 'Ask for help after repeated failures' : `Ask for help after ${retry} failures in a row`,budget_matched_random_escalation:'Asks for help at random moments (test control)',trace_aware_hint_only:'Asks for help using what the robot just did',full_trace_aware_attention_planner:'Plans help using the full action history'})[id] || 'Recorded help strategy';
  }
  // Work in progress keeps the moving bar every running status shows; a wait for a person or the robot keeps the waiting tone.
  const LIFECYCLE_TONE={model:'running',advisor:'running',sdk:'running',preparing:'running',approval:'waiting',robot_wait:'waiting'};
  function operatorLifecycleCopy(snapshot) {
    const l=snapshot.dev_v2?.lifecycle;
    if(!l)return null;
    const scope=(l.scope||[]).map(row=>`${taskDisplayName({task_id:row.task_id,suite:'robocasa365'})} (seed ${row.seed})`).join('; ');
    const rows={
      prepared:['○ PREPARED / NOT STARTED','Prepared / Not started',`This experiment is prepared. No model or robot work has started. Start schedules all ${l.scope_count} cells: ${scope}. Specific motion still requires separate human approval.`],
      queued:['○ QUEUED / NEXT ROUND','Queued / Next round',l.scheduler_active?'Waiting for the scheduler to reach this cell or the next round. No model or SDK job is active in this cell.':'Waiting for explicit continuation. No model or SDK job is active in this cell.'],
      model:['● MODEL WORKING','Model working',"The AI is writing the robot's plan. The robot is not executing it."],
      advisor:['● WAITING FOR ADVISOR','Waiting for Advisor','The Advisor is preparing guidance. The robot is not executing.'],
      approval:['⚠ WAITING FOR HUMAN APPROVAL','Needs human approval',l.recovery_available?'The scheduler stopped during this approval wait. Continue experiment to resume the same request and original deadline. A separate human decision is still required in section 04.':'A specific robot action is waiting for a separate human decision in section 04. No motion is authorized by starting the experiment.'],
      preparing:['○ PREPARING PUBLIC WORK','Preparing public work','The scheduler is preparing public inputs or checking notes. No SDK execution is active.'],
      review:['⚠ NEEDS REVIEW','Needs review','Work or ownership is unresolved. Review the persistent records before continuing; no automatic retry is available.'],
      sdk:['● SDK RUNNING','SDK running','A claimed SDK execution has a live owner.'],
      // Remote time-share: this Try is ready and waits its turn; the clock is stopped meanwhile.
      robot_wait:['○ WAITING FOR THE ROBOT',l.robot_ahead>0?`Waiting for the robot · ${l.robot_ahead} ahead`:'Waiting for the robot',"Waiting time doesn't count toward this run."],
      terminal:['○ ENDED','Ended','This run has ended. Recorded work and replies remain available.']
    };
    // A shared run that has just started has no recorded work yet: say so plainly instead of the 'prepared' wording.
    // 11-12 user: a run that was paused and resumed also passes through 'prepared'; it already has tries, so it is
    // picking up where it left off, not starting its first attempt.
    const hasWork=(snapshot.try_attempts?.length||0)+(snapshot.attempts?.length||0)+(snapshot.dev_session?.versions?.length||0)>0;
    if(snapshot.lobby&&['queued','running','waiting_human'].includes(snapshot.lobby.state)&&l.phase==='prepared'){
      if(snapshot.lobby.state==='queued')return {title:'● RUNNING',short:'Waiting in line',text:'The robot has not started this run yet. It runs one task at a time.'};
      return hasWork
        ? {title:'● RUNNING',short:'Resuming',text:'The run is picking up where it left off. The next practice appears here once it starts.'}
        : {title:'● RUNNING',short:'Starting the first submission',text:'The robot is getting ready for the first submission. The scene appears here once it starts.'};
    }
    const row=rows[l.phase];return row?{title:row[0],short:row[1],text:row[2]}:null;
  }
  function operatorPageTitle(snapshot,name) {
    const terminalTitle={condition_invalid:'⚠ Condition invalid',needs_review:'⚠ Needs review',cancelled:'○ Cancelled',stopped:'○ Stopped',not_started:'○ Not started',
      failed:'✕ Failed',timed_out:'✕ Timed out',budget_exhausted:'✕ Budget reached'}[snapshot.run.status];
    // 11-20: a first native success on its own scene counts the run as solved, whatever ended it
    if(terminalTitle&&(snapshot.rawCell?.first_success||snapshot.dev_v2?.first_success)&&['failed','timed_out','budget_exhausted'].includes(snapshot.run.status))return `✓ Solved · ${name} · HAIL`;
    if(terminalTitle)return `${terminalTitle} · ${name} · HAIL`;
    const pauseTitle={paused:'⏸ Paused',pausing:'● Pausing'}[snapshot.dev_v2?.run_controls?.state];
    if(pauseTitle)return `${pauseTitle} · ${name} · HAIL`;
    const copy=operatorLifecycleCopy(snapshot);
    const end=snapshot.dev_session&&devEndSummary(snapshot.dev_session);
    if(end?.key==='action_approval')return `${end.title} · ${name} · HAIL`;
    return `${copy?.short || ({waiting:'⚠ Needs you',running:'● Running',failed:'✕ Failed',success:'✓ Done'})[operatorState(snapshot)]} · ${name} · HAIL`;
  }
  function confirmEndRun(rc) {
    // Stop is permanent; say so, and warn when an in-flight AI call would be cut off.
    return new Promise(resolve => {
      const dialog=document.createElement('dialog');dialog.className='ab-session-dialog';dialog.dataset.endRunDialog='';
      dialog.setAttribute('aria-label','End this run permanently');
      const step=rc.current_step,aiCall=step&&!/on the robot/.test(step);
      const warning=!step?'':aiCall?`The AI is ${step} right now. Ending now cuts that call off and its result is lost.`:`Right now the run is ${step}. Ending now stops that step.`;
      // 11-22 user: styled in shell.css ([data-end-run-dialog]) so light and dark both follow the shell tokens.
      dialog.innerHTML=`<form method="dialog"><h2>End this run permanently?</h2><p>An ended run cannot be resumed. To continue later, use Pause instead.</p>${warning?`<p data-end-run-warning>${esc(warning)}</p>`:''}<div data-end-run-actions><button value="keep" autofocus>Keep running</button><button value="end" data-end-run-confirm>End run</button></div></form>`;
      dialog.addEventListener('close',()=>{resolve(dialog.returnValue==='end');dialog.remove();},{once:true});
      root.appendChild(dialog);dialog.showModal();
    });
  }
  function devStartButton(snapshot) {
    // 11-22 (user): managers may Pause / Resume real runs; the gateway keeps starts and help replies owner-only.
    if(snapshot.lobby&&!(snapshot.lobby.real&&(snapshot.lobby.mine||snapshot.lobby.manage)))return '';
    const l=snapshot.dev_v2?.lifecycle;
    // A running agent run has a lifecycle with no Start button of its own: it uses the run controls below.
    if(l&&l.start_label&&!snapshot.lobby)return `<button type="button" data-dev-resume ${l.can_start?'':'disabled'}>${esc(l.start_label)}</button><small>Schedules the existing experiment · all ${l.scope_count} cells</small>`;
    const rc=snapshot.dev_v2?.run_controls;
    if(snapshot.lobby&&!(rc?.can_pause||rc?.can_resume||rc?.can_keep_running))return '';
    if(rc){
      // Pause waits for the current step; Resume while pausing means "keep running".
      const pause=rc.can_pause?'<button type="button" data-dev-pause>⏸ Pause</button>':'';
      // Why Resume is unavailable lives in its tooltip; the row stays one line (the banner above already explains the stop).
      const why=!rc.can_resume&&rc.resume_blocked_reason?` title="${esc(rc.resume_blocked_reason)}"`:'';
      const resume=rc.can_keep_running?'<button type="button" data-dev-resume>Keep running</button>':`<button type="button"${why} data-dev-resume ${rc.can_resume?'':'disabled'}>▶ Resume</button>`;
      const note=rc.pause_detail || (rc.state==='pausing'?`Pausing · the current step${rc.current_step?` (${rc.current_step})`:''} will finish first`:rc.state==='paused'?"Paused · the run's time budget is not counting":'');
      return pause+resume+(note?`<small data-run-control-note="${esc(rc.state||'')}">${esc(note)}</small>`:'');
    }
    const s=snapshot.dev_session;
    return s?`<button type="button" data-dev-resume ${(snapshot.dev_v2?s.state==='not_started':['ready','stopped'].includes(s.state))?'':'disabled'}>Resume</button>`:'';
  }
  function operatorSettings(snapshot) {
    const run = snapshot.run, config = snapshot.dev_session?.locked?.config || {};
    const base = run.robot_configuration?.base || run.base || {};
    const mobile = config.embodiment==='franka' || ['mobile_base_joint_drive','mujoco_joint_driven_planar_base','official_hybrid_mobile_base'].includes(base.capability) || config.base_mode === 'mobile';
    const arm = run.robot?.execution_arm || config.execution_arm;
    const arms = {both:'both arms',left:'left arm',right:'right arm',single:'single arm'}[arm];
    const robot = String(run.robot?.model || config.robot || (run.suite==='robosuite'?'Simulated robot arm':'Robot')).replace('OpenArm365','OpenArm').replace('PandaOmron','Franka Panda · Omron base');
    const benchmark = {robocasa365:'RoboCasa365',robocasa:'RoboCasa',robosuite:'Robosuite'}[run.suite] || 'Simulator';
    const kitchen = {robocasa365:'RoboCasa365 kitchen',robocasa:'RoboCasa kitchen',robosuite:'Robosuite'}[run.suite] || 'Benchmark not recorded';
    const simulator = run.execution_target === 'simulation' || run.execution_target?.endsWith('_sim');
    const model = String(snapshot.dev_session?.model || run.developer_model || '').split('/').at(-1);
    const policy = snapshot.attention_control?.active_policy || run.policy_id;
    const history = stored(`attention.history:${run.run_id}`);
    const changeable = snapshot.attention_control && !snapshot.attention_control.read_only && !isTerminal(snapshot) && (!history || history === 'live');
    const field = (title,main,sub='',wide=false,extra='') => `<div class="op-field${wide?' op-wide':''}${title==='Task'?' op-task':''}"><span>${title}</span><b>${esc(main)}</b>${sub?`<small>${esc(sub)}</small>`:''}${extra}</div>`;
    return `<section class="panel ab-run-settings" data-run-settings data-settings-run="${esc(run.run_id)}" aria-label="Task setup">${operatorHeading('01','TASK SETUP','')}<div class="op-fields">
      ${field('Task',taskTitle(run),(snapshot.task_plan?.definition?.description && snapshot.task_plan.definition.description !== taskTitle(run)) ? snapshot.task_plan.definition.description : kitchen,true)}
      ${field('Robot',`${robot}${arms?' · '+arms:''}`,mobile?'Base can move':'Base stays in place')}
      ${field('Where it runs',simulator?`${benchmark} simulator`:'Real robot',run.seed == null?'Scene seed not recorded':`Scene seed ${run.seed}`)}
      ${field('Help strategy',policyTitle(policy),`${operatorPolicy(snapshot)} · ${snapshot.dev_v2 || (snapshot.dev_session && !snapshot.attention_control?.binding) || run.assistance_mode !== 'live_human_first' ? 'an automatic advisor answers' : 'a person answers'}`,true,changeable?'<details class="op-strategy" data-persist-detail="operator-strategy"><summary>Change</summary><div data-policy-host></div></details>':'')}
      ${field('Dev agent',snapshot.dev_session?(model&&!/^formal-|-policy$/.test(model)?model:'AI-written plan'):'Fixed plan',snapshot.dev_session?'AI rewrites its plan after each submission':'Uses an approved fixed plan')}
      ${snapshot.dev_eval_enabled?(textOnlyReviews(snapshot).length?field('Eval agent','GLM · text only','Qwen was unavailable, so recordings were not reviewed visually').replace('class="op-field','class="op-field op-warn'):field('Eval agent',config.model_source==='codex'?'gpt-6-astra':'Qwen',"Reviews the recording and camera views")):field('Eval agent',"Simulator's own task check",'Success is decided by the simulator, not by an AI model')}</div></section>`;
  }
  function operatorWaiting(snapshot) {
    const control = snapshot.attention_control;
    return snapshot.dev_session ? control?.hint?.state === 'pending' && !control.read_only : actionableRequests(snapshot).length > 0;
  }
  function operatorLast(snapshot) {
    return [...snapshot.attempts].sort((a,b)=>a.index-b.index).at(-1);
  }
  function operatorFailureTime(trace, hasVideo = true) {
    const failure = executionFailure(trace);
    const event = (trace?.events || []).findLast(e=>e.status === 'failed') || (failure && (trace?.events || []).at(-1));
    if (!event) return null;
    const target = replayTarget(event,trace?.recording,hasVideo);
    if (hasVideo) return target.seconds;
    return event.timestamp_basis === 'relative' && Number.isFinite(event.timestamp) ? event.timestamp : null;
  }
  function operatorEndReason(snapshot, maximum) {
    const s = snapshot.dev_session;
    const key = s ? devEndSummary(s).key : snapshot.eval?.stopped_reason;
    const reason = String(s?.reason || snapshot.eval?.stopped_reason || '');
    const end=s&&devEndSummary(s);
    if(end?.key==='action_approval')return end.explanation+(end.review?'; review required for unresolved work':'');
    // Remote time-share: the run stopped itself; a failed state must not read as a system problem or a cancel.
    if(key==='repeated_rejection'||key==='no_progress_turns'||key==='tokens_before_first_version'||key==='tokens_without_version'||key==='token_total_cap'||key==='dollar_cap')return 'it stopped itself: '+end.short+' — '+end.explanation;
    if(key==='no_progress')return 'it stopped itself: no new practice, submission or help request for 2 hours (nobody cancelled it, and it was not a system problem)';
    if (['executions','model_calls','dev_calls','max_attempts'].includes(key)) return `it used all ${maximum} allowed submissions`;
    if (/help|assistance/.test(key || '')) return 'it used all help requests';
    if (/tokens|AI/.test(key || '')) return 'it ran out of AI budget';
    if (/wall|deadline|seconds/.test(key || '') || /wall|deadline/.test(reason)) return 'it ran out of time';
    if (['stopped','cancelled'].includes(s?.state || snapshot.run.status) || /interrupt|cancel|stopped/.test(reason)) return 'someone stopped it';
    if (/input_bound_exceeded/.test(reason)) return "the AI's input for the next version got too long (a system limit, not the robot's fault)";
    if (s?.state === 'failed' || /executor_failed|service|system error|infrastructure|dispatch unknown|outcome_unknown/.test(reason)) return "of a system problem (not the robot's fault)";
    if (s?.state === 'needs_review' || /needs_review|incomplete|unavailable/.test(reason)) return 'the result needs a human check';
    if (/budget|limit/.test(reason)) return 'it ran out of its allowed budget';
    if (maximum && snapshot.attempts.length >= maximum) return `it used all ${maximum} allowed submissions`;
    return 'the run ended';
  }
  function modelCallReview(snapshot) {
    if(snapshot.run.status!=='needs_review'||!snapshot.dev_v2?.jobs?.some(job=>
      job.state==='needs_review'&&['model','advisor','eval'].includes(job.kind)))return null;
    const interrupted=snapshot.dev_v2.run_controls?.interrupted_by_stop;
    if(interrupted)return {message:`You ended this run with Stop while the AI was ${interrupted.step}. That call was cut off, so this run cannot continue. Start a new run to retry.`,
      reason:'Ended by you · not a timeout'};
    const raw=String(snapshot.dev_v2.reason||'');
    const model=raw.match(/\b(?:parcc\/[A-Za-z0-9._-]+|gpt-[A-Za-z0-9._-]+)\b/i)?.[0];
    const outcome=/timed?\s*out|TimeoutError|deadline/i.test(raw)?'timed out':/fail|error/i.test(raw)?'failed':'outcome is unknown';
    return {message:'This run stopped because a model call failed or timed out (details below). It cannot continue by itself, so no reply is needed. Start a new run to retry.',
      reason:model?`${model} ${outcome}`:`Model call ${outcome}`};
  }
  function operatorOutcome(snapshot) {
    {const shared=Lobby.outcomeHtml(snapshot);if(shared)return shared;}
    const rc=snapshot.dev_v2?.run_controls;
    // 11-18 (user, ui改动 02): Paused / Pausing show as a tag beside the title (with Resume), not as a status line here.
    if(rc?.state==='paused'||rc?.state==='pausing')return '';
    const status=snapshot.run.status,reason=String(snapshot.dev_session?.reason||snapshot.eval?.stopped_reason||'');
    const modelReview=modelCallReview(snapshot);
    if(['condition_invalid','needs_review','cancelled','stopped','not_started'].includes(status)) {
      const detail=status==='condition_invalid' ? /scene_contract_mismatch/i.test(reason) ? 'Invalid run: the scene did not match the registered scene.'
        : /eval_vision_unavailable|unparseable_answer/i.test(reason) ? 'Invalid run: the automatic reviewer could not read the recording.'
        : 'Invalid run: the required execution conditions could not be verified.'
        : status==='needs_review' ? fatalStopMessage(snapshot)
          : status==='not_started'?'Not started: this task ended before any execution began.'
          : status==='cancelled'?'Stopped: this run was cancelled.':'Stopped: this run was stopped.';
      const title={condition_invalid:'⚠ CONDITION INVALID',needs_review:'⚠ NEEDS REVIEW',cancelled:'○ CANCELLED',stopped:'○ STOPPED',not_started:'○ NOT STARTED'}[status];
      return `<div class="op-outcome ${status}" data-operator-outcome="${status}" role="status"><strong>${title}</strong><div><p>${esc(modelReview?.message||detail)}</p>${modelReview?.reason?`<p>${esc(modelReview.reason)}</p>`:''}</div></div>`;
    }
    const lifecycle=snapshot.dev_v2?.lifecycle,copyState=operatorLifecycleCopy(snapshot);
    const end=snapshot.dev_session&&devEndSummary(snapshot.dev_session),permissionStopped=end?.key==='action_approval';
    if(copyState && !['sdk','terminal'].includes(lifecycle.phase))return `<div class="op-outcome${LIFECYCLE_TONE[lifecycle.phase]?' '+LIFECYCLE_TONE[lifecycle.phase]:''}" data-operator-outcome="${esc(lifecycle.phase)}" role="status"><strong>${copyState.title}</strong><div>${permissionStopped?`<p>Action permission closed · ${esc(end.explanation)}. This action was not executed.</p>`:''}<p>${esc(copyState.text)}</p></div></div>`;
    const last = operatorLast(snapshot), trace = Object.values(snapshot.traces || {}).find(t=>t.attempt_id === last?.attempt_id);
    const k = last ? last.index + 1 : 0;
    const maximum = snapshot.agent?.limits?.formal_versions ?? snapshot.dev_session?.budget?.executions ?? snapshot.task_plan?.max_attempts ?? launches.find(l=>l.run_id === snapshot.run.run_id)?.locked?.max_attempts ?? snapshot.attempts.length;
    const outcome = snapshot.eval?.native_outcomes?.[last?.attempt_id];
    const success = (outcome?.evaluated === true && outcome.native_success === true) || snapshot.eval?.native_success === true;
    const waiting = operatorWaiting(snapshot), terminal = isTerminal(snapshot);
    const state = success ? 'success' : terminal ? 'failed' : waiting ? 'waiting' : 'running';
    const system = state==='failed' && systemFailure(snapshot);
    const title = system ? '⚠ SYSTEM PROBLEM' : {success:'✓ COMPLETED',failed:'✕ NOT COMPLETED',waiting:'● WAITING FOR YOU',running:'● RUNNING'}[state];
    const failureText = executionFailure(trace)?.message || snapshot.attention_control?.hint?.feedback?.public_error;
    const failure = !failureText && trace && outcome?.evaluated === true && outcome.native_success === false ? 'the robot finished its plan, but the task was not completed' : plainError(failureText);
    const time = operatorFailureTime(trace,(trace?.evidence || []).some(e=>e.media_url && e.mime_type?.startsWith('video/')));
    const copy = permissionStopped ? (end.authorization_exhausted?'Action permission closed · Original authorization or budget exhausted. This action was not executed.':'The run ended at the action approval gate. This action was not executed.') : system ? (neverStarted(snapshot) ? "The robot never started because of a system problem. This is not the robot's fault." : "The run stopped because of a system problem. This is not the robot's fault.") : success ? `Completed on submission ${k} of ${maximum}.` : terminal ? k ? `All ${k} submissions failed. In the last submission ${failure}${time == null ? '' : ` at ${operatorTime(time)}`}.` : 'This run ended without a recorded submission.' : waiting ? `Submission ${k} failed. The robot is paused and asking for help, so please reply in section 04.` : (() => {
      const jobs=snapshot.dev_session?.jobs || [], next=Math.min(k + 1,maximum);
      if (last?.status === 'running' || !snapshot.dev_session) return `Submission ${last?.status === 'running' ? k : next} of ${maximum} is running.`;
      if (jobs.some(j=>j.state==='claimed' && j.kind==='advisor')) return `Submission ${k} did not succeed. The advisor is preparing guidance before submission ${next}.`;
      if (jobs.some(j=>j.state==='claimed' && j.kind==='model')) return k ? `Submission ${k} did not succeed. The AI is rewriting the robot's plan for submission ${next}.` : "The AI is writing the robot's plan.";
      return `Submission ${k ? next : 1} of ${maximum} is starting.`;
    })();
    const pending = snapshot.attention_control?.hint || actionableRequests(snapshot)[0];
    const startedAt=snapshot.run.started_at || snapshot.dev_session?.created_at,endedAt=snapshot.run.ended_at || snapshot.dev_session?.ended_at;
    const endReason=operatorEndReason(snapshot,maximum),took=epoch(startedAt)!=null&&epoch(endedAt)!=null?` · took ${humanDuration(epoch(endedAt)-epoch(startedAt))}`:'';
    const sub = system ? `Started ${dateTime(startedAt)} · please tell the research team` : terminal ? `${endReason==='the run ended'?'Ended':`Ended because ${endReason}`}${startedAt==null?'':` · started ${dateTime(startedAt)}`}${took}` : waiting ? `${Math.max(0,maximum-k)} submission(s) left${pending?.created_at == null ? '' : ` · paused for ${operatorTime(Date.now()/1000-pending.created_at)}`}` : '';
    const lowered=snapshot.agent?.reduced_budget;
    // 11-13 user: Remote runs have no time limit (agent.wall_limit is null), so the line names no hours there.
    const timed=snapshot.agent?.wall_limit!=null;
    const reducedLine=lowered?`<p class="op-reduced" data-reduced-budget><b>Reduced budget</b> · ${esc(lowered.versions)} of ${esc(lowered.default_versions)} versions${timed?` · ${esc(lowered.wall_seconds/3600)} of ${esc(lowered.default_wall_seconds/3600)} hours`:' · no time limit'} · not directly comparable with the official 10-version results</p>`:'';
    const blind=(snapshot.agent?.text_only_roles||[]).map(role=>role==='eval'?'Eval':'Advisor');
    const blindLine=blind.length?`<p class="op-reduced" data-text-only-roles><b>No images</b> · ${esc(blind.join(' and '))} did not see images in this run, so ${blind.length>1?'they':'it'} worked from text alone.</p>`:'';
    // 11-18 (user, ui改动 02): a plain success repeats the title's Solved tag; only its budget / no-image flags stay.
    if(state==='success'&&!system&&!permissionStopped)return reducedLine||blindLine?`<div class="op-outcome-flags">${reducedLine}${blindLine}</div>`:'';
    return `<div class="op-outcome ${state}${system?' system':''}" data-operator-outcome="${state}" role="status"><strong>${title}</strong><div><p>${esc(copy)}</p>${sub?`<p>${esc(sub)}</p>`:''}${reducedLine}${blindLine}</div></div>`;
  }
  function operatorFlow(snapshot) {
    const nodes=[];
    for (const attempt of [...snapshot.attempts].sort((a,b)=>a.index-b.index)) {
      const success = snapshot.eval?.native_outcomes?.[attempt.attempt_id]?.native_success === true || attempt.status === 'succeeded';
      const copy = success ? '✓ Succeeded' : attempt.status === 'running' ? '● Running' : neverStarted(snapshot) ? '⚠ Not started' : '✕ Failed';
      nodes.push(`<button type="button" class="op-node ${success?'success':attempt.status==='running'?'running':'failed'}" data-operator-attempt="${esc(attempt.attempt_id)}"><small>${copy}</small><b>Submission ${attempt.index+1}</b></button>`);
      const requests = snapshot.requests.filter(r=>r.attempt_id === attempt.attempt_id);
      for (const request of requests) nodes.push(`<button type="button" class="op-node" data-operator-help><small>${snapshot.responses?.[request.response_id]?'✓ Answered':request.state==='pending'?'● Waiting for reply':requestState(request)}</small><b>Asked for help</b></button>`);
      if (!requests.length && operatorWaiting(snapshot) && attempt === operatorLast(snapshot)) nodes.push('<button type="button" class="op-node waiting" data-operator-help><small>● Waiting for reply</small><b>Asked for help</b></button>');
    }
    if (isTerminal(snapshot)) nodes.push(`<div class="op-node ended"><small>Ended</small><b>${snapshot.eval?.native_success === true?'Completed':systemFailure(snapshot)?'System problem':'Not completed'}</b></div>`);
    else if (operatorLast(snapshot)?.status !== 'running' && snapshot.attempts.length < (snapshot.dev_session?.budget?.executions ?? snapshot.task_plan?.max_attempts ?? 0)) nodes.push('<div class="op-node next"><small>Next</small><b>Submission '+(snapshot.attempts.length+1)+'</b></div>');
    return `<div class="op-flow" data-task-flow aria-label="Task progress">${nodes.join('<span class="op-arrow" aria-hidden="true"></span>')}</div>`;
  }
  function unvalidatedMemoryTag(snapshot) {
    // Plan 0d: a run that read a note not trusted for its scene is flagged and excluded from results.
    if (snapshot?.memory?.dev_v2?.unvalidated_used !== true) return '';
    const tip='This run read a note that has not been validated. Excluded from results.';
    return `<p class="op-memory-flag-row"><span class="op-memory-flag" data-unvalidated-memory title="${tip}" aria-label="Used unvalidated memory. ${tip}">Used unvalidated memory</span></p>`;
  }
  function memoryScopeNotice(snapshot) {
    const scope=snapshot?.memory?.dev_v2?.scope;
    if(scope?.level!=='reference_only')return '';
    const text=scope.reason==='scene_contract_missing'?'Memory unavailable — this seed has no scene contract':'Memory: reference only — this seed has no scene contract';
    return `<p class="op-memory-flag-row" data-memory-reference-only role="status"><span class="op-memory-flag">${text}</span></p>`;
  }
  // 11-22 (user): only the successful manager action and short time are public.
  function managerControlNote(snapshot) {
    // Shown only while the run is still where that action left it: once the owner resumes, "Paused by manager" goes.
    const m=snapshot.lobby?.managed,st=snapshot.lobby?.state,label={pause:'Paused',resume:'Resumed',stop:'Stopped'}[m?.action];
    if(!label||!({pause:['paused'],resume:['running','queued','waiting_human'],stop:['cancelled']}[m.action]||[]).includes(st))return '';
    return label?`<small data-managed-by="${esc(m.action)}">${label} by manager · ${esc(relativeTime(m.at))}</small>`:'';
  }
  function operatorOverview(snapshot) {
    const terminal = isTerminal(snapshot), s = snapshot.dev_session;
    // 11-22 (user): owners and managers may stop a queued run through the same End run dialog.
    const canStop = (snapshot.lobby?.mine || snapshot.lobby?.manage) && snapshot.lobby.state === 'queued' ? true : snapshot.dev_v2?.lifecycle ? snapshot.dev_v2.lifecycle.can_stop : s ? !terminal && s.state !== 'stopping' : snapshot.run.status === 'running' && ['robocasa_sim','robosuite_sim','robocasa365_sim'].includes(snapshot.run.execution_target) && !snapshot.station.interrupt;
    return `<section class="panel ab-run-overview" data-core-region="status" data-run-overview="${esc(snapshot.run.run_id)}" data-expanded="true" data-tone="${operatorState(snapshot)}" aria-label="Status and progress">${operatorHeading('02','STATUS &amp; PROGRESS','')}${operatorOutcome(snapshot)}${unvalidatedMemoryTag(snapshot)}${memoryScopeNotice(snapshot)}${attentionEfficiency(snapshot)}<div class="op-controls" data-ended="${isTerminal(snapshot)}">${isTerminal(snapshot)?`<span class="op-controls-sp"></span>${canStop?`<button type="button" class="danger" id="${s?'ab-emergency-interrupt':'ab-cancel-run'}">■ Stop run</button>`:''}${/data-dev-resume(?![^>]*disabled)/.test(devStartButton(snapshot))?devStartButton(snapshot):''}`:`<button type="button" class="danger" id="${s?'ab-emergency-interrupt':'ab-cancel-run'}" ${canStop?'':'disabled'}>■ Stop run</button>${devStartButton(snapshot)}`}${managerControlNote(snapshot)}</div><p data-picture-warning hidden></p></section>`;
  }

  // 11-18 (user, YouTube-style chapters): the seven stages as marks on the seek bar. Same rule as the backend
  // replay_stages(): each SDK action maps to a stage; a stage starts at its first action. A rejected action marks the stop.
  const REPLAY_STAGES=['Find objects','Pre-grasp','Descent','Close','Lift','Carry','Release'];
  function replayChapters(events){
    const first=new Map();let stop=null,closed=false,reached=false,lifted=false,gripperWidth=null;
    (events||[]).forEach((event,index)=>{
      if(['started','running'].includes(event.status))return;
      let op=String(event.operation||'').split('.').at(-1);
      const source=String(event.source||''),result=event.result||{};
      const rejected=['failed','blocked','rejected'].includes(event.status)||(result&&typeof result==='object'&&result.rejected===true);
      const grip=frankaGripperCommand(String(event.operation||'').includes('.')?event.operation:`${source}.${op}`,event.arguments,gripperWidth);
      if(grip){op=grip.operation;if(!rejected&&grip.width!==null)gripperWidth=grip.width;if(op==='move_to')return;}
      const args=event.arguments?.args||[];let stage=null;
      if(op==='find_objects'||op==='segment_camera_3d')stage=0;else if(op==='close')stage=3;else if(op==='open'&&closed)stage=6;
      else if(op.startsWith('move')){
        if(source==='base'){if(closed)stage=5;}
        else if(closed)stage=lifted?5:4;
        else if(op==='move_delta'&&args.length>=3&&typeof args[2]==='number'&&args[2]<0&&reached)stage=2;
        else stage=reached?2:1;
      }
      if(stage==null)return;
      if(!first.has(stage))first.set(stage,index);
      if(rejected){if(stop==null)stop={stage,index};}
      else{if(stage===1)reached=true;if(stage===3)closed=true;if(stage===4)lifted=true;}
    });
    return {starts:[...first].sort((a,b)=>a[1]-b[1]),stop};
  }
  // 11-26 (user: the step list read like an execution log; it should read like the code that was written, with its
  // indentation, but not every detail). A replay of an agent run can show the outline of the code that ran
  // (code_outline.py: functions, loops, ifs, robot calls, the agent's comments and prints; maths folded to one row).
  // Since 11-26 every recorded step names the line of work/main.py behind it (policy_line, policy_stack), so each row
  // shows what its calls did (✓ ×n / ✗ reason) and the row behind the current video moment lights up. Older replays
  // have no line record: they open on Steps, and Code shows the outline without marks. The outline is the owner's
  // (the public site never serves another person's code); when it cannot be read the tabs are not shown.
  // The outline cache hangs off a function (tests copy live.js's functions, not its top-level values).
  function codeOutlinesMap(){return codeOutlinesMap.cache||(codeOutlinesMap.cache=new Map());}
  function codeOutlineUrl(snapshot,trace){
    // Some renders (a camera switch) carry a snapshot without files_base; the replay's own media URLs hold the same prefix.
    const media=(trace?.evidence||[]).map(e=>String(e?.media_url||'')).find(u=>u.includes('/agent/files/'));
    const base=snapshot.agent?.files_base||(media?media.slice(0,media.indexOf('/agent/files/')+13):null),id=String(trace?.execution_id||'');
    return base&&/^(e\d+|x\d{4}-[1-9]|v\d{4})$/.test(id)?`${base}code-outline/${id}.json`:null;
  }
  function codeLined(trace){return (trace?.events||[]).some(e=>Number.isInteger(e.policy_line));}
  function codeTabs(snapshot,trace,attempt){
    // 11-26 (user): the code supersedes the step list, so there are no tabs. The step list after it stays hidden while the
    // code is there, and shows again only when the code cannot be read (another person's run on the public site).
    const url=codeOutlineUrl(snapshot,trace);
    if(!url||codeOutlinesMap().get(url)?.state==='none')return '';
    return `<div class="op-code" data-code-src="${esc(url)}" data-trace="${esc(trace.trace_id)}" data-lined="${codeLined(trace)}"><p class="minor">Loading the code…</p></div>`;
  }
  function codeRowOf(rows,line){
    let best=-1;
    rows.forEach((r,i)=>{if(r.line<=line&&line<=r.end&&(best<0||r.depth>rows[best].depth||r.depth===rows[best].depth&&r.line>=rows[best].line))best=i;});
    return best;
  }
  function codeFailed(e){return ['failed','blocked','rejected'].includes(e.status)||e.result?.rejected===true;}
  function codeWhy(e){const r=e.result?.reason||e.error?.message||e.error?.type||e.error;return typeof r==='string'?r:r?JSON.stringify(r):'refused';}
  // 11-26 (user: about ten readable lines of the main flow, real loops kept, nothing to collapse, tracked as the video
  // plays). GLM's pseudo-code when it is ready (code_steps.py: each line names the source ranges it stands for, checked
  // on the server); until then the outline's main-flow rows. A recorded step lights the line whose ranges contain its
  // call stack: from the outermost frame inwards, each frame narrows the lines that still match (a helper used by two
  // lines is told apart by the main-flow line that called it). The loops around the lit line get a lighter mark.
  function codeLines(got){
    if(Array.isArray(got.pseudo)&&got.pseudo.length)return got.pseudo.map(l=>({depth:Number(l.depth)||0,text:l.text,src:l.src||[],kind:/:\s*$/.test(l.text)?'loop':'step',pseudo:true,moves:l.moves!==false,gap:l.gap===true}));
    return (got.rows||[]).map(r=>({depth:Number(r.depth)||0,text:r.text,src:[[r.line,r.end]],kind:r.kind}));
  }
  function codeLineOf(lines,stack){
    let cand=null;
    for(const at of [...stack].reverse()){
      const hit=(cand||lines.map((_,i)=>i)).filter(i=>lines[i].src.some(([a,b])=>a<=at&&at<=b));
      if(hit.length)cand=hit;
    }
    if(!cand)return -1;
    const inner=stack.find(at=>cand.some(i=>lines[i].src.some(([a,b])=>a<=at&&at<=b)));
    const width=i=>Math.min(...lines[i].src.filter(([a,b])=>a<=inner&&inner<=b).map(([a,b])=>b-a));
    return cand.reduce((best,i)=>width(i)<width(best)?i:best,cand[0]);
  }
  // Python-like colour for a pseudo line: the leading keyword (for/repeat/while/if/elif/else/try), "stop"/"return"
  // as an exit, and the trailing ":" of a block.
  function codePseudoHtml(text){
    const m=/^(for each|for|repeat|while|until|if|elif|else if|else|otherwise|try|except|with)\b(.*)$/i.exec(text);
    const exit=t=>esc(t).replace(/\[([^\]\[]{1,40})\]/g,'<span class="op-obj">$1</span>').replace(/\b(stop|return|give up)\b/gi,'<span class="op-kw-exit">$1</span>').replace(/(^|[^\w.#&;-])(\d+(?:\.\d+)?)(?![\w;])/g,'$1<span class="op-num">$2</span>');
    const colon=t=>t.endsWith(':')?exit(t.slice(0,-1))+'<span class="op-kw">:</span>':exit(t);
    // The verb that starts a statement: robot actions in one colour, looking/checking in another.
    const verb=t=>t.replace(/^(\s*)([A-Za-z]+)/,(all,sp,w)=>{const k=codeVerbKind(w);return k?`${sp}<span class="op-verb-${k}">${w}</span>`:all;});
    const stmt=t=>{const at=t.indexOf(': ');return at>0&&at<t.length-2?verb(colon(t.slice(0,at+1)))+' '+verb(colon(t.slice(at+2))):verb(colon(t));};
    return m?`<span class="op-kw">${esc(m[1])}</span>${stmt(m[2])}`:stmt(text);
  }
  function codeVerbKind(word){
    const w=String(word).toLowerCase();
    if(/^(open|close|move|push|pull|lift|lower|raise|turn|rotate|drive|back|grasp|grip|release|place|put|pick|press|slide|insert|nest|carry|stack|pour|drop|withdraw|retreat|approach|align|descend|ascend|reach|hold|regrasp|tilt|swing|nudge|shift|step|bring|transport|lay|set|tuck|twist|flip|hook)$/.test(w))return 'act';
    if(/^(look|scan|find|detect|check|verify|estimate|measure|locate|segment|read|record|observe|confirm|report|survey|inspect|compute|search|see|log|print|wait|test|compare|plan|choose|select)$/.test(w))return 'see';
    return '';
  }
  function codeToolsHtml(tools,events){
    if(!tools||typeof tools!=='object')return '';
    const used=new Map();
    (events||[]).forEach(e=>{const op=String(e?.operation||'');if(!op||['started','running'].includes(e.status))return;const k=op.includes('.')?op:`${e.source}.${op}`;used.set(k,(used.get(k)||0)+1);});  // the page's steps carry 'arm.move_delta'
    const groups=Object.entries(tools).filter(([,ops])=>Array.isArray(ops)&&ops.length);
    if(!groups.length)return '';
    const n=groups.reduce((a,[g,ops])=>a+ops.filter(o=>used.has(`${g}.${o}`)).length,0),all=groups.reduce((a,[,ops])=>a+ops.length,0);
    return `<div class="op-code-tools"><p class="op-code-tools-head">Robot tools <span>${n} of ${all} used in this replay</span></p>${groups.map(([g,ops])=>`<div class="op-code-tools-row"><code class="op-code-tools-group">${esc(g)}.</code><span>${ops.map(o=>{const c=used.get(`${g}.${o}`);return `<code class="op-tool" data-tool="${esc(g)}.${esc(o)}"${c?` data-used title="${esc(g)}.${esc(o)}: called ${c} time${c>1?'s':''}"`:` title="${esc(g)}.${esc(o)}: not called"`}>${esc(o)}${c?`<b>×${c}</b>`:''}</code>`;}).join('')}</span></div>`).join('')}</div>`;
  }
  function codeParents(lines,i){const up=[];let d=lines[i]?.depth??0;for(let k=i-1;k>=0&&d>0;k--)if(lines[k].depth<d){up.push(k);d=lines[k].depth;}return up;}
  function codeFill(box,snapshot){
    const url=box.dataset.codeSrc,trace=snapshot.traces?.[box.dataset.trace],got=codeOutlinesMap().get(url);
    const load=()=>{
      const entry=codeOutlinesMap().get(url)||{state:'loading',tries:0};codeOutlinesMap().set(url,entry);
      fetch(url,{credentials:'same-origin'}).then(r=>r.ok?r.json():Promise.reject(r.status)).then(v=>{
        entry.state='ok';entry.rows=v.rows||[];entry.pseudo=v.pseudo||null;entry.pseudoState=v.pseudo_state||'unavailable';entry.tools=v.tools||null;
      }).catch(()=>{if(entry.state!=='ok')entry.state='none';}).finally(()=>{
        // GLM writes the lines in the background the first time: ask again for a while, then keep the code's own rows.
        if(entry.state==='ok'&&entry.pseudoState==='pending'&&++entry.tries<30)setTimeout(load,3000);
        view.querySelectorAll(`.op-code[data-code-src="${CSS.escape(url)}"]`).forEach(b=>{
          if(entry.state==='none')b.remove();  // the step list after it shows again
          else codeFill(b,currentSnapshot||snapshot);
        });
      });
    };
    if(!got){load();return;}
    if(got.state!=='ok'||!trace)return;
    const lines=codeLines(got),events=trace.events||[],panel=box.closest('[data-execution-viewer]');
    const video=panel?.querySelector('video[data-history-replay]'),hasVideo=Boolean(video);
    const stats=lines.map(()=>null),moments=[],lineTools=lines.map(()=>null);  // the tools each line called
    events.forEach((e,index)=>{
      if(!Number.isInteger(e.policy_line)||['started','running'].includes(e.status))return;
      const stack=[e.policy_line,...(Array.isArray(e.policy_stack)?e.policy_stack.slice(1):[])].filter(Number.isInteger);
      const i=codeLineOf(lines,stack);if(i<0)return;
      const s=stats[i]||(stats[i]={n:0,fail:0,why:''});s.n++;if(codeFailed(e)){s.fail++;s.why=s.why||codeWhy(e);}
      const op=String(e.operation||'');if(op)(lineTools[i]||(lineTools[i]=new Set())).add(op.includes('.')?op:`${e.source}.${op}`);
      const target=hasVideo?operatorReplayTarget(events,index,trace.recording,true):null;
      if(target&&Number.isFinite(target.seconds))moments.push({t:target.seconds,mode:target.mode,index,row:i});
    });
    moments.sort((a,b)=>a.t-b.t);
    const lined=box.dataset.lined==='true';
    const note=!lined?'<p class="op-code-old">Recorded before steps noted their code line: no playback marks.</p>'
      :got.pseudoState==='pending'?'<p class="op-code-old">Writing the short version…</p>':'';
    box.innerHTML=note+lines.map((l,i)=>{
      const s=stats[i],times=s&&s.n>1?` ×${s.n}`:'',seek=s&&moments.some(m=>m.row===i);
      const badge=s?(s.fail?`<b class="op-code-bad" title="${esc(s.why)}">✗${s.fail<s.n?` ${s.fail}/${s.n}`:times}<span>${esc(s.why)}</span></b>`:`<b class="op-code-ok">✓${times}</b>`):'';
      return `<div class="op-code-row" data-k="${esc(l.kind)}"${l.pseudo?' data-pseudo':''}${l.gap&&i?' data-gap':''} data-row="${i}" data-ran="${lined&&l.kind!=='loop'&&l.moves!==false?String(Boolean(s)):'unknown'}" style="--d:${l.depth}"${seek?' role="button" tabindex="0" title="Jump to when this ran"':''}><code title="${esc(l.pseudo?l.text.replace(/[\[\]]/g,''):l.text)}">${l.pseudo?codePseudoHtml(l.text):esc(l.text)}</code>${badge}</div>`;
    }).join('');
    box.insertAdjacentHTML('beforeend',codeToolsHtml(got.tools,events));
    const rowEls=[...box.querySelectorAll('.op-code-row')],toolEls=[...box.querySelectorAll('.op-tool[data-tool]')];
    let pinned=null;  // a clicked line stays lit at its moment (calls made in the same instant would otherwise take over)
    const go=i=>{
      if(!video?.requestReplaySeek)return;
      const now=video.currentTime,list=moments.filter(m=>m.row===i),next=list.find(m=>m.t>now+.1)||list[0];
      if(next){pinned={row:i,t:next.t};video.requestReplaySeek(next.t,next.mode,String(next.index));}
    };
    box.onclick=e=>{const el=e.target.closest('.op-code-row[role="button"]');if(el)go(Number(el.dataset.row));};
    box.onkeydown=e=>{if(e.key!=='Enter'&&e.key!==' ')return;const el=e.target.closest('.op-code-row[role="button"]');if(el){e.preventDefault();go(Number(el.dataset.row));}};
    if(!video||!moments.length)return;
    let last=-1,holdUntil=0;
    const hold=()=>{holdUntil=Date.now()+4000;};
    box.addEventListener('wheel',hold,{passive:true});box.addEventListener('touchmove',hold,{passive:true});
    if(video.followCode){['timeupdate','seeked','loadeddata'].forEach(k=>video.removeEventListener(k,video.followCode));}
    video.followCode=()=>{
      if(!box.isConnected)return;
      const now=video.currentTime;let cur=null;
      for(const m of moments){if(m.t<=now+.05)cur=m;else break;}
      if(pinned&&Math.abs(now-pinned.t)<.08)cur=moments.find(m=>m.row===pinned.row&&m.t===pinned.t)||cur;else pinned=null;
      const via=new Set(cur?codeParents(lines,cur.row):[]);
      rowEls.forEach((el,i)=>{el.dataset.now=String(Boolean(cur)&&cur.row===i);el.dataset.via=String(via.has(i));});
      const live=cur?lineTools[cur.row]:null;  // 11-26 (user): the lit line's tools turn green in the list below
      toolEls.forEach(el=>{el.dataset.live=String(Boolean(live?.has(el.dataset.tool)));});
      if(cur&&cur.row!==last){last=cur.row;
        if(Date.now()>holdUntil&&box.scrollHeight>box.clientHeight){
          const el=rowEls[cur.row],br=box.getBoundingClientRect(),er=el.getBoundingClientRect();
          box.scrollTop=Math.max(0,Math.min(box.scrollTop+(er.top-br.top)-box.clientHeight*.35,box.scrollHeight-box.clientHeight));}}
    };
    ['timeupdate','seeked','loadeddata'].forEach(k=>video.addEventListener(k,video.followCode));
    video.followCode();
  }

  function operatorEvents(trace, hasVideo) {
    const groups=[];
    let gripperWidth=null;
    const events=trace?.events||[];
    events.forEach((event,index)=>{
      if (!DEBUG_VIEW && event.status!=='failed' && (event.status==='started' || event.event_type==='sdk.sensor_read' || /(^|\.)get_observation$/.test(String(event.operation||'')) || (event.event_type==='sdk.bimanual_control' && event.operation==='state'))) return;
      const previous=groups.at(-1), operation=event.operation || event.event_type, text=plainEvent(event,gripperWidth);
      const grip=frankaGripperCommand(String(operation||'').includes('.')?operation:`${event.source}.${operation}`,event.arguments,gripperWidth);
      if(grip&&!['started','running','failed','blocked','rejected'].includes(event.status)&&event.result?.rejected!==true&&grip.width!==null)gripperWidth=grip.width;
      if (previous && previous.text === text && previous.event.status === event.status) previous.count++;
      else groups.push({operation,event,index,count:1,text});
    });
    // A trimmed replay lists each skipped span where it happened; events inside the wait stay above the marker.
    const trimmedView=Boolean(hasVideo&&trace?.trim&&trimMode()==='trimmed'),breaks=trimmedView?[...trace.trim.breaks]:[];
    const pending=event=>{
      // Back-to-back skips with no step between them read as one divider (their seconds added up).
      const rows=[];
      while(breaks.length&&(event==null||event.timestamp_basis==='relative'&&event.timestamp>=breaks[0].trace_end))rows.push(breaks.shift());
      if(!rows.length)return '';
      return operatorSkipRow({...rows[0],orig_end:rows.at(-1).orig_end,skipped_seconds:rows.reduce((t,r)=>t+Number(r.skipped_seconds||0),0),kind:rows.every(r=>r.kind==='still')?'still':'wait'});
    };
    // Chapters for the seek bar, in this replay's own time (trimmed or original).
    let chapters='';
    if(hasVideo){
      const {starts,stop}=replayChapters(events),at=i=>operatorReplayTarget(events,i,trace?.recording,hasVideo).seconds;
      const list=starts.map(([stage,i])=>({label:REPLAY_STAGES[stage],at:at(i)})).filter(c=>Number.isFinite(c.at));
      const stopAt=stop?at(stop.index):null;
      chapters=`<i hidden data-replay-chapters="${esc(JSON.stringify({list,stop:Number.isFinite(stopAt)?{label:REPLAY_STAGES[stop.stage],at:stopAt}:null}))}"></i>`;
    }
    // 11-18 ui改动 (user picked A+B): the list is grouped by the same seven stages as the seek-bar chapters, and each
    // step is a dot on one timeline rail coloured by what it did (move / gripper / look / other).
    const {starts:stageStarts,stop:stageStop}=replayChapters(events),stageAt=new Map();
    for(const [stage,start] of stageStarts){let gi=-1;groups.forEach((g,i)=>{if(g.index<=start)gi=i;});if(gi<0)continue;if(!stageAt.has(gi))stageAt.set(gi,[]);stageAt.get(gi).push(stage);}
    const STAGE_KIND=['find','reach','reach','grip','lift','lift','grip'];
    const stageHead=(gi)=>{const list=stageAt.get(gi);if(!list)return '';const g=groups[gi],t=operatorReplayTarget(events,g.index,trace?.recording,hasVideo).seconds;
      const stopped=stageStop&&list.includes(stageStop.stage);
      return `<div class="op-stage-h" data-kind="${STAGE_KIND[list[0]]}"${stopped?' data-stopped="true"':''}${Number.isFinite(t)?` data-replay-seconds="${t}" role="button" tabindex="0" title="Jump to this stage"`:''}><span>${esc(list.map(k=>REPLAY_STAGES[k]).join(' · '))}${stopped?' · stopped here':''}</span><i></i>${Number.isFinite(t)?`<time>${operatorTime(t)}</time>`:''}</div>`;};
    const stepKind=event=>{const op=String(event.operation||'').split('.').at(-1);if(event.operation==='gripper.move_to'||event.source==='gripper'&&op==='move_to')return 'grip';return op==='find_objects'||/look|observe|camera|segment/.test(op)?'find':op==='close'||op==='open'||/grip/.test(op)?'grip':op.startsWith('move')?'move':'act';};
    return chapters+groups.map(({operation,event,index,count,text},gi)=>pending(event)+stageHead(gi)+(()=>{
      const target=operatorReplayTarget(events,index,trace?.recording,hasVideo);
      const seconds=hasVideo ? target.seconds : (event.timestamp_basis==='relative' && Number.isFinite(event.timestamp) ? event.timestamp : null);
      const failed=event.status==='failed'||event.status==='blocked';
      const approximate=target.mode==='end'?'Near recording end':target.mode==='nearest'?'Near recorded step':'';
      return `<details data-history-event class="op-step${failed?' failed':''}"><summary data-replay-event="${index}" ${target.seconds==null?'':`data-replay-seconds="${target.seconds}" data-replay-mode="${target.mode}"`} title="${esc(approximate||`Seek to recorded time${trimmedView&&event.timestamp_basis==='relative'?` · real ${operatorTime(event.timestamp)}`:''}`)}"><time>${seconds==null?'':`${approximate?'~':''}${operatorTime(seconds)}`}</time><span class="op-rail-dot" data-kind="${stepKind(event)}" data-s="${failed?'fail':event.status==='running'?'run':'ok'}" aria-label="${failed?'Failed':event.status==='running'?'Running':'Done'}">${failed?'✕':''}</span><div><b>${esc(text)}</b>${count>1?`<small>${count} ${/^Checked/.test(text)?'checks':'times'}</small>`:''}${approximate?`<small>${approximate} · approximate seek</small>`:''}${failed?`<small class="op-why">${event.status==='blocked'?'Blocked':'Stopped'}: ${esc(plainError(event.error?.message || (typeof event.error === 'string' ? event.error : null) || executionFailure(trace)?.message))}</small>`:''}</div></summary></details>`;
    })()).join('')+pending(null);
  }
  function loadingOverlay(kind) {
    return `<div class="op-loading" data-op-loading role="status" aria-live="polite"><div class="op-loading-word" aria-hidden="true">LOADING</div><div class="op-loading-text" data-op-loading-text>${kind==='replay'?'Loading replay…':'Starting simulator…'}</div><i class="op-loading-bar" aria-hidden="true"></i><div class="op-loading-hint" data-op-loading-hint hidden></div></div>`;
  }
  // Between tries an Agent run keeps its black stage: the last frame if there is one, and what the AI is doing over it.
  function operatorHeldStage(snapshot,attempts,phase,copy) {
    const latest=attempts.at(-1);
    const saved=(Object.values(snapshot.traces).find(t=>t.attempt_id===latest?.attempt_id)?.evidence||[]).filter(e=>e.media_url);
    const still=saved.find(e=>['camera_final','final_observation'].includes(e.kind))||(isFrankaSession(snapshot.dev_session)?saved.find(e=>e.kind==='recording_frame'):null);
    // A page opened after the try ended has only the recording: its end is that same last frame.
    const recording=saved.find(e=>e.kind==='advisor_replay')||saved.find(e=>e.mime_type?.startsWith('video/'));
    const held=heldFrame(snapshot.run.run_id);
    const src=held?.url||still?.media_url;
    const flip=held?held.transform:snapshot.station.camera_image_transform==='flip_y'?'scaleY(-1)':'';
    const frame=src?`<img data-held-frame decoding="sync" ${flip?`style="transform:${esc(flip)}"`:''} src="${esc(src)}" alt="Last camera frame">`
      :recording?`<video data-held-video data-replay-key="${esc('held:'+recording.media_url)}" muted playsinline preload="metadata" src="${esc(recording.media_url)}" aria-label="Last camera frame"></video>`:'';
    // 11-25 (user): say what is happening now (simulator queue, a check, the review) and the Dev agent's latest words.
    const act=snapshot.rawCell&&typeof LiteModel!=='undefined'&&LiteModel.activityOf?LiteModel.activityOf(snapshot.rawCell):null;
    const now=act?.now&&act.now!=='The Dev agent is working'?act.now:'';
    const title=now||(phase==='model'?'The AI is writing its next step':phase==='eval'?'The Eval agent is reviewing the last practice':copy?.short||'The AI is working on its next step');
    const said=act?.said?`<p class="op-held-said">“${esc(act.said)}”</p>`:'';
    const label=(src||recording)&&latest?`<span class="op-held-label">${isFrankaSession(snapshot.dev_session)&&still?.kind==='recording_frame'?'Recorded frame':'Last frame'} · ${esc(attemptName(latest))}</span>`:'';
    return `<div class="op-stage" data-op-held data-lifecycle="${esc(phase)}">${frame}${label}<div class="op-held-note" role="status"><b>${esc(title)}</b>${said||`<p>${esc(copy?.text||'The robot is not moving.')}</p>`}</div></div>`;
  }
  // 3D view (test): a view-only replay of one attempt drawn in the browser. The frame it opens has no way to send
  // anything to the simulation; it only reads three files of the finished attempt.
  // 11-25 (user: the 3D view was not aligned with the video): the 3D replay has one frame per control step of the robot
  // (free_view_export.py: frame k = physical_sequence k). The page's replay video knows, for each of its frames, the real
  // time (frame_trace_seconds) and, in the original recording, the control step (frame_physical_sequences). So the 3D frame
  // for any video time is found here and sent to the 3D box, which then follows the page's own player instead of its clock.
  const freeViewTraces=new Map();
  function freeViewFrame(trace,t){
    const timing=trace?.recording?.replay_timing,orig=(trace?.originalRecording||trace?.recording)?.replay_timing;
    const v=timing?.frame_video_seconds,tr=timing?.frame_trace_seconds,ot=orig?.frame_trace_seconds;
    if(!Array.isArray(v)||!v.length||!Array.isArray(tr)||tr.length!==v.length||!Array.isArray(ot)||!ot.length||!Number.isFinite(t))return null;
    const seqs=Array.isArray(orig.frame_physical_sequences)&&orig.frame_physical_sequences.length===ot.length?orig.frame_physical_sequences:null;
    const step=i=>{const k=Math.max(0,ot.findLastIndex(x=>x<=tr[i]+.002));return seqs?Number(seqs[k]):k;};
    const n=Math.max(0,v.findLastIndex(x=>x<=t)),s0=step(n);
    if(n+1>=v.length)return s0;
    // between two recorded frames close together the robot moves on smoothly; across a longer gap (planning, a pause
    // cut out or kept) it stays where the video shows it until the next frame
    const gap=v[n+1]-v[n],s1=step(n+1);
    return gap>0&&gap<=0.6&&s1>s0?s0+(s1-s0)*Math.min(1,Math.max(0,(t-v[n])/gap)):s0;
  }
  function freeViewButton(trace) {
    const video=(trace?.evidence||[]).find(e=>/\/agent\/files\/replays\/(?:e\d+|x\d{4}-[1-9])\//.test(e.media_url||''));
    const m=video&&/^(.*\/cells\/[a-f0-9]{64})\/agent\/files\/replays\/(e\d+|x(\d{4})-([1-9]))\//.exec(video.media_url);
    const bundle=m&&(m[3]?`v${m[3]}/scene-${Number(m[4])+1}`:m[2]);
    if(m&&typeof freeViewTraces!=="undefined")freeViewTraces.set(`${m[1]}/agent/files/free-view/${bundle}`,trace);
    return m?`<button type="button" data-free-view="${esc(`${m[1]}/agent/files/free-view/${bundle}`)}" aria-pressed="false" title="Rotate, zoom and pan a 3D replay of this submission. View only.">3D view</button>`:'';
  }
  function liveFreeViewButton(snapshot) {
    // Live 3D of the attempt running now (agent runs only). Same look-only page; it follows the attempt as it runs.
    const station=cameraStation(snapshot);
    const m=snapshot.agent&&station.camera_monitor_v2&&/^(\/api\/dev-v2\/experiments\/devexp-[a-f0-9]{24}\/cells\/[a-f0-9]{64})\/live(?:\?view=[a-z_]+)?$/.exec(station.camera_state_url||'');
    return m?`<button type="button" data-free-view="${esc(`${m[1]}/agent/files/free-view/live`)}" data-free-view-label="" aria-pressed="false" title="Rotate, zoom and pan a live 3D view of the submission running now. View only.">3D view</button>`:'';
  }
  // 11-20 (user: "3D view only full screen is not reasonable"): 3D view is one more camera. It shows in the camera's own
  // box, the same size as the others. The frame lives outside the re-rendered page (moving an iframe reloads it) and is
  // laid over the camera box each frame; it follows the chosen attempt and goes away when another camera is chosen.
  let inlineFree=null;
  // 11-24 (user: clicking a try with no replay only added a note and left the previous try's video / 3D in the viewer): the viewer
  // switches to that try and shows a black panel the size of the video stage saying why there is nothing to watch, on every view tab
  // and in 3D. It stays until another replay (a try, an attempt, a scene, live) is opened. The state lives on noReplayFor itself.
  function noReplayWhy(n){
    const chip=view.querySelector(`.c2-try[data-c2-try="${n}"]`);
    const why=chip?.dataset.c2Why||(currentSnapshot?.agent?.tries||[]).find(t=>String(t.number)===String(n))?.no_video||'';
    // The panel's title already says "No replay"; the line under it is only the reason ("the code stopped before the robot moved").
    const reason=String(why).replace(/^\s*No replay(?: (?:video|was saved)(?: for this (?:try|attempt|practice|submission))?)?\s*[:·.-]?\s*/i,'').trim();
    return reason?reason[0].toUpperCase()+reason.slice(1):'';
  }
  // kind/title/why (11-24): the same panel for an attempt or a scene that has nothing to play ("No replay for this attempt").
  // 11-25 (user): the page says practice and submission, never try or attempt (the kinds stay as data).
  function gapNoun(kind){return ({try:'practice',attempt:'submission'})[kind||'try']||kind;}
  function showNoReplay(n,{kind='try',title='',why=null}={}){
    const runId=currentSnapshot?.run?.run_id;if(!runId)return;
    noReplayFor.shown={runId,n:String(n),kind,title,why:why??noReplayWhy(n)};
    closeInlineFreeView();
    view.querySelectorAll('[data-execution-viewer] video').forEach(v=>{try{v.pause();}catch(_){}});
    render(currentSnapshot);
    view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start',behavior:'smooth'});
  }
  function noReplayFor(snapshot){const shown=noReplayFor.shown;return shown&&shown.runId===snapshot?.run?.run_id?shown:null;}
  function noReplayViewer(snapshot,gap,views){
    // 11-24 (owner: no way back to live from this panel): while the run still has a live view, the same "Back to live" pill a replay
    // carries (same button, so it closes this panel and clears the selected try); an ended run has no live, so nothing is added.
    const backLive=isTerminal(snapshot)?'':`<button type="button" class="op-back-live" data-history-select="live"><i class="op-live-dot on" aria-hidden="true"></i>Back to live</button>`;
    return `<section class="panel ab-execution-viewer" data-core-region="execution" data-execution-viewer data-replay-attempt="" ${(gap.kind||'try')==='try'?`data-no-replay-try="${esc(gap.n)}"`:`data-no-replay="${esc(gap.title)}"`}>${operatorHeading('03','REPLAY &amp; ATTEMPTS','')}${views}<div class="ab-viewer-layout"><div class="ab-viewer-media"><figure class="op-video op-noreplay" data-op-stage="noreplay">${backLive}<div class="op-noreplay-box" role="status"><b>No replay for this ${esc(gapNoun(gap.kind))}</b>${gap.why?`<span>${esc(gap.why)}</span>`:''}</div></figure></div><aside class="ab-viewer-trace"><div class="op-trace-head"><h4>${esc(gap.title||tryTitle(gap.n))}</h4></div><p class="op-hint">This ${esc(gapNoun(gap.kind))} left no recording, so there is nothing to play.</p></aside></div></section>`;
  }
  // 11-23 (user): a replayed try opens on 3D; 11-26 (owner): a try that is running opens on its live 3D too. Only the default changes: a camera
  // picked by hand, or a 3D box closed by hand, switches this off, and a replay whose 3D cannot load goes back to Overview.
  let replay3dAuto=true;
  const free3dFailed=new Set();
  function defaultFreeViewBase(bases,state){
    if(!state.auto||state.chosen||state.open)return null;
    // 11-26 (owner): the running try opens on its live 3D too, like replays ("都默认只放3d view").
    return bases.find(b=>!state.failed.has(b))||null;
  }
  function freeViewStateNow(snapshot){
    // Renderer checks run the markup functions without the page's 3D state: then nothing is pressed for 3D, as before.
    if(typeof inlineFree==='undefined'||typeof replay3dAuto==='undefined'||typeof free3dFailed==='undefined'||typeof cameraChoices==='undefined')return {open:false,auto:false,chosen:false,failed:new Set()};
    return {open:Boolean(inlineFree),auto:replay3dAuto,chosen:cameraChoices.has(cameraContext(snapshot)),failed:free3dFailed};
  }
  // The 3D base the render's keepInlineFreeView / openDefaultFreeView will show for this row's 3D button, or null.
  function freeViewWillShow(buttonHtml,state){
    const base=/data-free-view="([^"]+)"/.exec(buttonHtml||'')?.[1];
    if(!base)return null;
    if(state.open)return base;  // an open 3D box moves to this row's 3D button
    return defaultFreeViewBase([base],{...state,open:false});
  }
  function openDefaultFreeView(snapshot){
    if(noReplayFor(snapshot))return;
    const buttons=[...view.querySelectorAll('[data-free-view]')];
    const base=defaultFreeViewBase(buttons.map(b=>b.dataset.freeView),{auto:replay3dAuto,chosen:cameraChoices.has(cameraContext(snapshot)),open:Boolean(inlineFree),failed:free3dFailed});
    if(!base)return;
    openInlineFreeView(base,attemptLabelNow(buttons.find(b=>b.dataset.freeView===base)));
    inlineFree.auto=true;
  }
  function closeInlineFreeView(){
    if(!inlineFree)return;
    cancelAnimationFrame(inlineFree.raf);inlineFree.frame.remove();window.removeEventListener('message',inlineFree.onMessage);inlineFree=null;
    view.querySelectorAll('[data-free-view]').forEach(b=>b.setAttribute('aria-pressed','false'));
    view.querySelectorAll('[data-camera-view]').forEach(b=>b.removeAttribute('data-free-hidden'));
    view.classList.remove('op-free-on');
  }
  function inlineFreeTarget(){
    return view.querySelector('[data-execution-viewer] figure.op-video:not([data-starting-scene])')||view.querySelector('[data-op-stage="live"]');
  }
  // 11-24 (user: a black flash on every try pick): the 3D box already open is kept and told to load the other bundle;
  // it keeps drawing the old scene until the new one is in, so nothing goes black.
  function swapInlineFreeView(state,base,attempt,title){
    if(!state||state.base===base||!state.frame?.contentWindow)return false;
    state.frame.contentWindow.postMessage({source:'attentionbench-run-page',type:'load',data:base,attempt,title},location.origin);
    state.base=base;
    return true;
  }
  function openInlineFreeView(base,attempt){
    if(noReplayFor(currentSnapshot)){closeInlineFreeView();return;}
    if(inlineFree&&inlineFree.base!==base)swapInlineFreeView(inlineFree,base,attempt,document.querySelector('[data-page-title] h1')?.textContent.replace(/\s+/g,' ').trim()||'');
    if(inlineFree?.base!==base){
      closeInlineFreeView();
      const frame=document.createElement('iframe');
      frame.className='op-free-inline';frame.title='3D replay, look only';frame.setAttribute('sandbox','allow-scripts allow-same-origin');frame.setAttribute('allow','fullscreen');
      const title=document.querySelector('[data-page-title] h1')?.textContent.replace(/\s+/g,' ').trim()||'';
      frame.src=`/ui/free_view.html?embed=1&inline=1&data=${encodeURIComponent(base)}&title=${encodeURIComponent(title)}&attempt=${encodeURIComponent(attempt)}`;
      // The camera tab to press again if this 3D cannot load (the row may already have been drawn with 3D pressed).
      const pressedBefore=[...view.querySelectorAll('[data-camera-view]')].map(b=>[b,String(b.dataset.cameraView===b.parentElement?.dataset.chosenView||b.getAttribute('aria-pressed')==='true')]);
      const onMessage=event=>{
        if(event.origin!==location.origin||event.source!==frame.contentWindow||event.data?.source!=='attentionbench-free-view')return;
        if(event.data.type==='close'){replay3dAuto=false;closeInlineFreeView();}
        // The 3D of a replay we opened ourselves could not load (no bundle, build failed): quietly stay on Overview.
        else if(event.data.type==='failed'&&inlineFree?.frame===frame&&inlineFree.auto){free3dFailed.add(base);free3dFailed.add(inlineFree.base);closeInlineFreeView();pressedBefore.forEach(([b,v])=>b.isConnected&&v!=null&&b.setAttribute('aria-pressed',v));}
      };
      window.addEventListener('message',onMessage);
      document.body.append(frame);
      inlineFree={base,frame,onMessage,raf:0};
      const place=()=>{
        if(!inlineFree||inlineFree.frame!==frame)return;
        const target=inlineFreeTarget(),r=target?.getBoundingClientRect();
        const shown=Boolean(r&&r.width>0&&r.height>0&&target.offsetParent!==null);
        const bar=document.querySelector('.ab-shell-top')?.getBoundingClientRect().bottom||0;
        frame.style.display=shown?'block':'none';
        // 11-25: a finished submission's 3D follows the page's replay video (its player bar stays visible below the 3D)
        const video=inlineFree.base.endsWith('/live')?null:view.querySelector('[data-execution-viewer] video[data-history-replay]');
        const f=video?freeViewFrame(freeViewTraces.get(inlineFree.base),video.currentTime):null;
        if(f!=null&&frame.contentWindow&&(inlineFree.sent==null||Math.abs(inlineFree.sent-f)>.01||inlineFree.sentBase!==inlineFree.base||performance.now()-(inlineFree.sentAt||0)>500)){  // again every 0.5 s: the scene may load after the video stopped
          frame.contentWindow.postMessage({source:'attentionbench-run-page',type:'time',frame:f},location.origin);inlineFree.sent=f;inlineFree.sentBase=inlineFree.base;inlineFree.sentAt=performance.now();}
        if(f==null&&inlineFree.sent!=null){frame.contentWindow?.postMessage({source:'attentionbench-run-page',type:'follow',on:false},location.origin);inlineFree.sent=null;}
        const transport=f!=null?target.querySelector('.ab-replay-transport')?.getBoundingClientRect():null;
        if(shown){
          const h=transport&&transport.top>r.top+40&&transport.top<r.bottom?transport.top-r.top-4:r.height;
          Object.assign(frame.style,{left:`${r.left}px`,top:`${r.top}px`,width:`${r.width}px`,height:`${h}px`});
          // Scrolled under the sticky top bar: cut the covered part off instead of drawing over the bar.
          frame.style.clipPath=r.top<bar?`inset(${bar-r.top}px 0 0 0)`:'none';
        }
        inlineFree.raf=requestAnimationFrame(place);
      };
      place();
    }
    view.classList.add('op-free-on');
    view.querySelectorAll('[data-free-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.freeView===base)));
    view.querySelectorAll('[data-camera-view]').forEach(b=>b.setAttribute('aria-pressed','false'));
  }
  function attemptLabelNow(button){
    return button.dataset.freeViewLabel??(view.querySelector('.ab-history-tabs [aria-pressed="true"],.ab-history-tabs [aria-selected="true"]')?.textContent.trim()||'submission');
  }
  // After each render: keep 3D on if it was on (switching to this attempt's 3D when another attempt is open).
  function keepInlineFreeView(){
    if(!inlineFree)return;
    const buttons=[...view.querySelectorAll('[data-free-view]')];
    const same=buttons.find(b=>b.dataset.freeView===inlineFree.base),next=same||buttons[0];
    if(!next){closeInlineFreeView();return;}
    openInlineFreeView(next.dataset.freeView,attemptLabelNow(next));
  }
  function openFreeView(base,attempt) {
    // Full-window, look-only 3D replay. The page inside draws its own header, controls and waiting screen.
    document.querySelector('[data-free-view-dialog]')?.remove();
    const box=document.createElement('div');
    box.dataset.freeViewDialog='';box.setAttribute('role','dialog');box.setAttribute('aria-modal','true');box.setAttribute('aria-label','3D view');
    box.style.cssText='position:fixed;inset:0;z-index:9000;background:#070907;opacity:0;transition:opacity .25s ease';
    const frame=document.createElement('iframe');
    frame.title='3D replay, look only';frame.setAttribute('sandbox','allow-scripts allow-same-origin');frame.setAttribute('allow','fullscreen');
    frame.style.cssText='display:block;width:100%;height:100%;border:0;background:#070907';
    const title=document.querySelector('[data-page-title] h1')?.textContent.replace(/\s+/g,' ').trim()||'';
    frame.src=`/ui/free_view.html?embed=1&data=${encodeURIComponent(base)}&title=${encodeURIComponent(title)}&attempt=${encodeURIComponent(attempt)}`;
    const back=document.activeElement,scroll=document.documentElement.style.overflow;
    const shut=()=>{box.remove();document.documentElement.style.overflow=scroll;document.removeEventListener('keydown',onKey);window.removeEventListener('message',onMessage);back?.focus?.();};
    const onKey=event=>{if(event.key==='Escape')shut();};
    const onMessage=event=>{if(event.origin===location.origin&&event.source===frame.contentWindow&&event.data?.source==='attentionbench-free-view'&&event.data.type==='close')shut();};
    document.addEventListener('keydown',onKey);window.addEventListener('message',onMessage);
    document.documentElement.style.overflow='hidden';
    box.append(frame);document.body.append(box);requestAnimationFrame(()=>{box.style.opacity='1';});frame.focus();
  }
  function operatorExecution(snapshot, data) {
    const {attempt,selected,currentReplay,startingStill,attempts,trace,recording,videos,images,recordingViews,viewOptions,chosenView,streaming,active,flipStaticRows,cameraSuite,cameraLabel}=data;
    const run=snapshot.run;
    const last=operatorLast(snapshot);
    const liveTrace=Object.values(snapshot.traces || {}).find(t=>t.attempt_id===last?.attempt_id);
    const shownTrace=attempt?trace:liveTrace;
    const failureTime=operatorFailureTime(trace,videos.length>0);
    const trimmedShown=Boolean(attempt&&!currentReplay&&videos.length&&trace?.trim&&trimMode()==='trimmed');
    const trimBar=attempt&&!currentReplay&&videos.length&&trace?.trim?operatorTrimBar(trace.trim):'';
    const failed=attempt && !neverStarted(snapshot) && snapshot.eval?.native_outcomes?.[attempt.attempt_id]?.native_success !== true && ['failed','timed_out'].includes(attempt.status);
    const version=snapshot.dev_session?.versions.find(v=>v.version === ((attempt||last)?.dev_version ?? ((attempt||last)?.index+1)));
    // 11-25 (owner: OVERVIEW blinked black on every switch while 3D was on): the row is drawn with the tab that will end up
    // pressed. Drawing Overview pressed and un-pressing it after the render ran the buttons' background transition.
    const freeButton=viewOptions?(attempt&&!currentReplay?freeViewButton(trace):!attempt?liveFreeViewButton(snapshot):''):'';
    const free3dOn=Boolean(data.free3dFor?.(freeButton));  // executionViewer passes the page's 3D state; direct callers draw no 3D press
    const views=viewOptions?`<div class="ab-camera-views" role="group" aria-label="Camera view" data-chosen-view="${esc(chosenView)}">${Object.entries(viewOptions).map(([key,row])=>`<button type="button" data-camera-view="${esc(key)}" aria-pressed="${!free3dOn&&key===chosenView}">${esc(row.name)}</button>`).join('')}${free3dOn?freeButton.replace('aria-pressed="false"','aria-pressed="true"'):freeButton}</div>`:'';
    // 11-18 (user: no way back to live): the b1 page hides the Live pill row, so a recording of a run still going carries its own way back
    const backLive=attempt&&!isTerminal(snapshot)?`<button type="button" class="op-back-live" data-history-select="live"><i class="op-live-dot on" aria-hidden="true"></i>Back to live</button>`:'';
    const videoHTML=videos.map((e,index)=>`<figure class="op-video" data-op-stage="replay" data-state="loading">${index===0?backLive:''}${failed?`<span class="op-failure-tag">${attemptName(attempt)} · failed${failureTime==null?'':` at ${operatorTime(failureTime)}`}</span>`:''}${loadingOverlay('replay')}<video data-history-replay ${index===0?'id="ab-history-replay"':''} data-replay-key="${esc(JSON.stringify([run.run_id,attempt.attempt_id,trace?.trace_id,...(recordingViews?["synchronized_views"]:[e.evidence_id||null,e.sha256||null,e.media_url]),...(trimmedShown?['trim']:[])]))}" ${trimmedShown?'data-trim-active':''} controls loop playsinline preload="metadata" src="${esc(e.media_url)}" aria-label="${attemptName(attempt)} execution replay" ${failed&&failureTime!=null?`data-operator-failure-seconds="${failureTime}"`:failed?'data-operator-failure-end':''}></video></figure>`).join('');
    const recordedStill=isFrankaSession(snapshot.dev_session)&&images.find(e=>e.mime_type?.startsWith('image/'));
    const stillHTML=recordedStill?`<figure class="op-video" data-recorded-camera><img src="${esc(recordedStill.media_url)}" alt="Franka recorded camera frame"></figure>`:'';
    // Saved still frames are not shown under the replay (user 11-08): the video already shows the attempt.
    const station=cameraStation(snapshot);
    const devJobs=(!isTerminal(snapshot) && snapshot.dev_session?.jobs) || [];
    const lifecycle=snapshot.dev_v2?.lifecycle, lifecycleCopy=operatorLifecycleCopy(snapshot);
    const prep=!lifecycle && !active && !isTerminal(snapshot) && snapshot.dev_session ? (devJobs.some(j=>j.state==='claimed' && j.kind==='model') ? 'model' : devJobs.some(j=>j.state==='claimed' && j.kind==='advisor') ? 'advisor' : 'start') : '';
    const busy=active || Boolean(prep);
    const nowEvent=(liveTrace?.events||[]).filter(e=>e.event_type!=='skill.started').at(-1);
    const prepText={model:"The AI is writing the robot's plan…",advisor:'The advisor is preparing guidance for the next submission…',start:'Getting the robot ready…'}[prep];
    const tryLive=Boolean(snapshot.agent&&station.camera_monitor_v2),tryBetween=Boolean(snapshot.agent&&!tryLive&&!isTerminal(snapshot));
    const nowLine=(snapshot.rawCell&&typeof LiteModel!=='undefined'&&LiteModel.activityOf?LiteModel.activityOf(snapshot.rawCell).now:'')||'';
    const strip=tryLive||tryBetween?`<div class="op-live-strip" data-state="${tryLive?'live':'prep'}"><i class="op-live-dot" aria-hidden="true"></i><b>${tryLive?'LIVE':'WORKING'}</b><span>${tryLive?'The robot is moving':'Between practices · the AI is working on its next step'}</span></div>`:`<div class="op-live-strip" data-state="${active?'live':prep?'prep':'idle'}"><i class="op-live-dot" aria-hidden="true"></i><b>${active?'LIVE':prep?'WORKING':'CURRENT VIEW'}</b><span>${active?`Submission ${(last?.index??0)+1} · Now: <em data-op-now data-events="${nowEvent?1:0}">${esc(nowEvent?plainEvent(nowEvent):'Getting ready')}</em>`:prep?esc(prepText):'The robot is not running right now'}</span>${active&&epoch(last?.started_at)!=null?`<time data-op-since="${epoch(last.started_at)}"></time>`:''}</div>`;
    let live;
    if (lifecycle && lifecycle.phase!=='sdk' && tryBetween) live=`${strip}${operatorHeldStage(snapshot,attempts,lifecycle.phase,lifecycleCopy)}`;
    else if (lifecycle && lifecycle.phase!=='sdk') live=`${strip}<div class="op-idle" data-lifecycle="${esc(lifecycle.phase)}"><b>${esc(lifecycleCopy?.short)}</b><p>${esc(lifecycleCopy?.text)}</p>${lifecycle.phase==='prepared'?'<p>No simulator or camera has been started.</p>':''}</div>`;
    else if (station.camera_url) live=`${strip}<div class="op-stage" data-op-stage="live" data-op-phase="${prep}" data-op-now="${esc(nowLine)}" data-op-ended="${busy||tryLive?'false':'true'}" data-op-key="${esc(previewKey(snapshot))}" data-state="loading"><div class="ab-station-camera"><img id="ab-camera-frame" ${station.camera_image_transform==='flip_y'?'style="transform:scaleY(-1)"':''} ${streaming?`hidden data-live-stream-key="${esc(previewKey(snapshot))}" data-preview-url="${esc(station.camera_preview_url)}"`:`src="${esc(station.camera_url)}"`} alt="${esc(cameraSuite)} camera frame"><span>${esc(cameraLabel)}</span></div>${loadingOverlay('live')}</div>${streaming?'<span data-preview-freshness role="status">Connecting to live preview…</span>':''}`;
    else if (busy) live=`${strip}<div class="op-stage" data-op-stage="live" data-op-phase="${prep}" data-op-now="${esc(nowLine)}" data-state="loading"><div class="ab-camera-empty" data-camera-empty></div>${loadingOverlay('live')}</div>`;
    else live=`${strip}<div class="op-idle" data-camera-empty><b>Nothing is running right now</b><p>${last?'Pick a submission above to watch what the robot did.':'Start a new run to see the robot live.'}</p>${last?`<button type="button" data-operator-attempt="${esc(last.attempt_id)}">Watch the last submission</button>`:''}</div>`;
    const noVideo=neverStarted(snapshot)?'<div class="op-idle"><b>Nothing to replay</b><p>The robot never started, so there is no video and no steps.</p></div>':'<div class="op-idle"><b>No video was recorded for this submission</b><p>The steps on the right still show what the robot did.</p></div>';
    // 11-18 ui改动 (user: "完全不需要了"): the PLAN line is no longer shown above the steps.
    const plan='';
    const heading=!attempt&&active?'What the robot is doing':'What the robot did';
    // 11-18 (user: the two text lines above the picture were ugly; "Watch Try N's recording" removed): one small label on the picture
    const replayNote=currentReplay && selected==='live' && attempt
      ? `<span class="op-start-tag" data-current-replay-note>${(run.status==='running'||Lobby.isActive({lobby:snapshot.lobby})) ? 'Starting scene · the next submission begins here' : 'Starting scene of the last submission'}</span>` : '';
    if(data.noReplay)return noReplayViewer(snapshot,data.noReplay,views);
    return `<section class="panel ab-execution-viewer" data-core-region="execution" data-execution-viewer data-replay-attempt="${esc(attempt?.attempt_id || '')}">${operatorHeading('03','REPLAY &amp; ATTEMPTS','')}${operatorAttemptPills(snapshot,attempts,attempt,currentReplay,active)}${operatorSceneStrip(snapshot,attempt,currentReplay)}${views}<div class="ab-viewer-layout"><div class="ab-viewer-media">${currentReplay?(startingStill.replace('data-starting-scene>',`data-starting-scene>${replayNote}`)||replayNote):attempt?(videoHTML || stillHTML || noVideo):live}${attempt?.try_number?'':snapshot.agent&&attempt?agentEvalStrip(version,attempt.attempt_id):''}</div><aside class="ab-viewer-trace"><div class="op-trace-head" data-bare="${Boolean(attempt&&!currentReplay&&videos.length)}">${attempt&&!currentReplay&&videos.length?'':`<h4>${heading}</h4>`}${trimBar}</div>${attempt&&!currentReplay&&videos.length?'':`<p class="op-hint">${attempt?'Steps are listed in the order they happened.':active?'New steps appear here as the robot works.':'Steps from the latest submission.'}</p>`}${typeof codeTabs==='function'?codeTabs(snapshot,shownTrace,attempt):''}<div class="ab-history-events" ${!attempt?'data-op-follow':''}>${plan}${operatorEvents(shownTrace,attempt&&!currentReplay&&videos.length>0) || operatorStepsEmpty(snapshot,attempt)}</div></aside></div>${attempt&&!snapshot.agent?(DEBUG_VIEW?operatorAIReview(version?.evaluator_review,version?.version,true):operatorEvalReview(version?.evaluator_review,attempt.attempt_id)):''}</section>`;
  }

  // 11-12 user: "No recorded actions yet" read as if the robot had done nothing while a try was running.
  // A try's steps are published when it finishes, so say which try is running and when its steps appear.
  function operatorStepsEmpty(snapshot,attempt) {
    const running=!attempt&&/^e\d+$/.test(snapshot.agent?.executing||'')?Number(snapshot.agent.executing.slice(1)):null;
    return running
      ? `<p class="op-steps-empty" data-tone="running"><b>${tryTitle(running)} is running</b><span>Its steps appear here when it finishes.</span></p>`
      : `<p class="op-steps-empty"><b>No steps yet</b><span>${attempt?'This practice did not record any robot actions.':'Steps appear here once a practice finishes.'}</span></p>`;
  }
  function attemptName(a) {return a.scene_label||(a.try_number?tryTitle(a.try_number):`Submission ${a.index+1}`);}
  // 11-10 run page (design C2): one pill per attempt. The left half plays the attempt; the right half
  // lists the trial runs that led up to it. Tries without a saved recording are listed but cannot play.
  // 11-20 (user): the other scenes an attempt was tried on have their own replays, one click from the attempt. Seeds are shown to people.
  // 11-22 (user: "太丑了，只需要 seed 号"): the chip shows only the seed and ✓/✕; tier, failing step and Eval reason move to the hover title.
  function operatorSceneStrip(snapshot,attempt,currentReplay) {
    if(currentReplay||!attempt)return '';
    const baseId=attempt.scene_of||attempt.attempt_id,scenes=(snapshot.scene_attempts||[]).filter(s=>s.scene_of===baseId);
    if(!scenes.length)return '';
    const mark=ok=>ok===true?' ✓':ok===false?' ✕':'';
    const button=(id,text,ok,on,tip='')=>`<button type="button" class="op-scene" data-history-select="${esc(id)}" data-tone="${ok===true?'ok':ok===false?'fail':'neutral'}" aria-pressed="${on}"${tip?` title="${tip}"`:''}>${text}${mark(ok)}</button>`;
    const shown=attempt.scene_of?attempt:null;
    const ownOk=LiteModel.ownScenePassed(snapshot.dev_session?.versions?.find(v=>v.version===attempt.index+1));
    const detail=s=>s.eval?` · ${s.status==='succeeded'?'passed':'failed'}${s.failed_step?` at step ${esc(s.failed_step)} (${esc(s.operation||'unknown')})`:''}${s.reason?` · ${esc(s.reason)}`:''} · Eval: ${esc(s.eval)}${s.eval_rule==='none'?' (no success condition)':''}${s.eval_reason?` — ${esc(s.eval_reason)}`:''}`:'';
    const tier=s=>s.tier==='feasible'?'feasible':s.tier==='pending'?'pending':'tier unknown';
    // 11-27 (user: the chips said seed 0 1 2 while Conversation says 1 2 3): Franka's scenes come from one base seed, so they are
    // numbered 1..3 here as in Conversation; other runs keep their real seeds.
    const franka=snapshot.dev_session?.locked?.config?.embodiment==='franka'||snapshot.dev_session?.execution_profile==='franka'||snapshot.rawExperiment?.selection?.embodiment==='franka';
    return `<div class="op-scenes" data-scene-strip role="group" aria-label="Scenes this submission was tried on"><span class="op-scenes-label">Scenes</span>${button(baseId,franka?'scene 1':`seed ${esc(snapshot.rawCell?.seed??'')}`,ownOk,!shown)}${scenes.map((s,i)=>button(s.attempt_id,franka?`scene ${i+2}`:`seed ${esc(s.seed)}`,s.status==='succeeded',shown?.attempt_id===s.attempt_id,`${tier(s)}${detail(s)}`)).join('')}${(cs=>cs?`<span class="op-scene-rule"><i aria-hidden="true">i</i>${cs.visibility==='scenes-v3'?`Each submission runs on all ${esc(cs.extra+1)} ${franka?'scenes':'seeds'} of the task`:`The run's main scene first, then ${esc(cs.extra)} other scenes`} · ${cs.required>=cs.extra+1?`all ${esc(cs.extra+1)} must pass`:`${esc(cs.required)} of ${esc(cs.extra+1)} must pass`}</span>`:'')(snapshot.agent?.cross_seed)}</div>`;
  }
  function operatorAttemptPills(snapshot,attempts,attempt,currentReplay,active) {
    const shown=currentReplay?null:(attempt?.scene_of||attempt?.attempt_id);
    const solved=a=>snapshot.eval?.native_outcomes?.[a.attempt_id]?.native_success===true||a.status==='succeeded';
    const mark=a=>solved(a)?'✓':a.status==='running'?'●':neverStarted(snapshot)?'⚠':'✕';
    const tone=a=>solved(a)?'ok':a.status==='running'?'run':'fail';
    const real=attempts.filter(a=>!a.try_number).sort((a,b)=>a.index-b.index);
    const playable=new Map(attempts.filter(a=>a.try_number).map(a=>[a.try_number,a]));
    const groups=[];let pending=[];
    const tries=[...(snapshot.agent?.tries||[])].sort((a,b)=>a.number-b.number);
    for(const t of tries){
      if(t.submitted){const a=real.find(r=>r.index===t.attempt-1);if(a&&!groups.some(g=>g.attempt===a)){groups.push({attempt:a,tries:pending});pending=[];}continue;}
      pending.push(t);
    }
    real.filter(a=>!groups.some(g=>g.attempt===a)).forEach(a=>groups.push({attempt:a,tries:[]}));
    groups.sort((a,b)=>a.attempt.index-b.attempt.index);
    if(pending.length)groups.push({attempt:null,tries:pending});
    const helpBefore=index=>index>0?`after Help #${index}`:'from the start';
    const pill=(g,n)=>{
      const pickedTry=g.tries.find(t=>playable.get(t.number)?.attempt_id===shown);
      const on=g.attempt&&g.attempt.attempt_id===shown;
      const where=g.attempt?`${helpBefore(n)} · before ${attemptName(g.attempt)}`:`${helpBefore(n)} · no submission yet`;
      const list=g.tries.length?`<button type="button" class="op-pill-tries" data-tries-toggle aria-haspopup="listbox" aria-expanded="false"${pickedTry?' aria-pressed="true"':''}>${pickedTry?`${tryTitle(pickedTry.number)} · ${g.tries.indexOf(pickedTry)+1} of ${g.tries.length}`:`${g.tries.length} ${g.tries.length===1?'practice':'practices'}`} <span aria-hidden="true">▾</span></button><div class="op-tries-list" role="listbox" aria-label="Trial runs ${esc(where)}" hidden><small>${esc(where)}</small>${g.tries.map(t=>{const a=playable.get(t.number);return `<button type="button" role="option" ${a?`data-history-select="${esc(a.attempt_id)}"`:'disabled title="No recording was saved for this practice"'} aria-selected="${a?.attempt_id===shown}"><b>${esc(tryTitle(t.number))}</b><i data-kind="${esc(t.kind||'other')}" aria-hidden="true"></i><span>${chatActive(snapshot)?(t.ok?'ran through':'stopped'):esc(t.why||'')}${a?'':' · no recording'}</span></button>`;}).join('')}</div>`:'';
      const head=g.attempt?`<button type="button" class="op-pill-attempt" data-history-select="${esc(g.attempt.attempt_id)}" aria-pressed="${on}">${mark(g.attempt)} ${attemptName(g.attempt)}</button>`:'<span class="op-pill-attempt op-pill-none">Trial runs</span>';
      return `<span class="op-pill" data-tone="${g.attempt?tone(g.attempt):'none'}" data-on="${on?'attempt':pickedTry?'try':'no'}">${head}${list}</span>`;
    };
    let helps=0;
    const pills=groups.map(g=>{const html=pill(g,helps);if(g.attempt)helps++;return html;}).join('');
    const live=isTerminal(snapshot)?'':`<button type="button" class="op-pill-live" data-history-select="live" aria-pressed="${currentReplay||!attempt}"><i class="op-live-dot${active?' on':''}" aria-hidden="true"></i>Live</button>`;
    return `<nav class="ab-history-tabs op-tabs op-pills" aria-label="Submission selection">${live}${pills}</nav>`;
  }

  function operatorPlanRow(version,agent=false) {
    const full=agent?(version.plan?.note||version.plan?.summary||'No plan recorded.'):(version.reason||'No change description recorded.');
    const summary=agent?(version.plan?.summary||'No plan recorded.'):full.replace(/\s+/g,' ').trim();
    return `<details class="op-plan" data-plan-row data-persist-detail="operator-plan:${esc(version.version)}"><summary><b>PLAN</b><span>${esc(summary)}</span></summary><div data-plan-note>${esc(full)}</div></details>`;
  }
  function agentStripStages(stages) {
    // The projection groups adjacent stages ("Lift · Carry"); the strip always shows all seven (10-30).
    return stages.flatMap(stage=>{
      const labels=String(stage.label||'').split(' · '),indices=stage.stages||[];
      if(labels.length<2||labels.length!==indices.length)return [stage];
      return labels.map((label,i)=>({...stage,stages:[indices[i]],label}));
    });
  }
  // 11-20: the caption under an attempt circle. Solved here but not on the 2 extra scenes says so (the story text says "solved").
  function flowShort(snapshot,n) {
    const v=(snapshot.dev_session?.versions||[]).find(x=>x.version===n);
    if(v?.scenes_total===3)return `${Number(v.scenes_passed)||0}/3`;
    const c=v?.cross_seed||v?.agent?.cross_seed;
    return c?.state==='failed'?`${1+c.passed}/${1+c.extra}`:(v?.story?.short||'');
  }
  function agentStoryReason(version,fallback='') {
    // attempt_story falls back to "not solved" / "awaiting evaluation", which only repeat the outcome (10-30).
    const short=String(version?.story?.short||fallback||'');
    return ['not solved','awaiting evaluation','solved'].includes(short)?'':short;
  }
  function agentEvalStrip(version,attemptId) {
    // The native task check decides the outcome; Eval's verdict only fills in when no native result exists.
    const review=version?.evaluator_review,native=version?.native_success;
    const passed=native===true||(typeof native!=='boolean'&&review?.passed===true);
    const failed=native===false||review?.passed===false;
    const stages=agentStripStages(version?.eval_stages||[]),stopped=stages.find(stage=>stage.state==='failed');
    return `<section class="op-eval-strip" data-eval-strip data-attempt="${esc(attemptId)}"><h4>Eval <span class="op-review-tag" data-eval-verdict data-result="${passed?'pass':failed?'fail':'unavailable'}">${passed?'Completed':failed?'Not completed':'Not reviewed'}</span>${version?.eval_unavailable?`<span class="op-review-tag" data-eval-did-not-run data-result="unavailable">Eval did not run · ${esc(version.eval_unavailable)}</span>`:''}</h4><div class="op-eval-stages" hidden aria-label="Submission stages">${stages.map(stage=>`<span class="op-eval-stage ${esc(stage.state)}" title="${esc(`${stage.label} · ${stage.state==='completed'?'done':stage.state==='failed'?'stopped here':'not reached'}`)}"><i aria-hidden="true">${stage.state==='completed'?'✓':stage.state==='failed'?'✕':''}</i><b>${esc(stage.label)}</b></span>`).join('')}</div>${stopped?`<p class="op-eval-stopped" data-eval-stopped><b>Stopped at ${esc(stopped.label)}</b>${agentStoryReason(version,stopped.cause)?` · ${esc(agentStoryReason(version,stopped.cause))}`:''}</p>`:''}${!passed&&version?.try_next?`<p class="op-try-next"><b>Next:</b> ${esc(version.try_next)}</p>`:''}</section>`;
  }

  function operatorEvalReview(review,attemptId) {
    const legacy=Boolean(review && (review.legacy_review || !Object.hasOwn(review,'reason') && typeof review.feedback==='string'));
    const reviewed=Boolean(review && (review.status==null || review.status==='completed'));
    const passed=reviewed&&review.passed===true,failed=reviewed&&review.passed===false;
    const textOnly=review?.mode==='text_only';
    const verdict=passed?'Completed':failed?'Not completed':'Not reviewed';
    const reason=legacy?review.feedback:review?.reason;
    const reference=legacy?'':review?.reference_suggestion;
    return `<section class="op-eval-review" data-eval-review data-ai-review data-review-mode="${esc(review?.mode || 'unavailable')}" data-attempt="${esc(attemptId)}"><h4>Eval review <span class="op-review-tag" data-eval-verdict data-result="${passed?'pass':failed?'fail':textOnly?'textonly':'unavailable'}">${verdict}</span></h4>${legacy?'<small>Legacy review · feedback shown as objective reason</small>':''}${textOnly?'<small>Text-only review · no recording was viewed</small>':''}${reason?`<div class="op-eval-field"><span>What went wrong (objective)</span><details data-eval-reason data-persist-detail="eval-reason:${esc(attemptId)}"><summary>Read objective reason</summary><p>${esc(reason)}</p></details><p class="op-eval-preview">${esc(reason)}</p></div>`:''}${reference?`<div class="op-eval-field"><span>Reference suggestion (for the advisor)</span><details data-eval-reference data-persist-detail="eval-reference:${esc(attemptId)}"><summary>Read reference suggestion</summary><p>${esc(reference)}</p></details><p class="op-eval-preview">${esc(reference)}</p></div>`:''}</section>`;
  }

  // Reviews that fell back from the vision model to the text model: nobody viewed the recording.
  function textOnlyReviews(snapshot) {
    return (snapshot?.dev_session?.versions || []).filter(v=>v?.evaluator_review?.mode==='text_only');
  }
  const FALLBACK_WHY={qwen_unreachable:'Qwen did not respond',qwen_error:'Qwen returned an error',qwen_vision_timeout:'Qwen took too long to view the recording',qwen_vision_error:'Qwen could not view the recording',qwen_skipped_after_vision_timeout:'Qwen was too slow earlier in this run',no_frames:'no recording was available'};
  function operatorAIReview(review,version,debug=false) {
    if(!review)return '';
    if(debug)return `<details data-persist-detail="ai-review-json:${esc(version)}"><summary>Raw AI review JSON</summary><pre>${esc(JSON.stringify(review,null,2))}</pre></details>`;
    const done=review.status==='completed',textOnly=review.mode==='text_only';
    const result=!done?'Review unavailable':textOnly?'No verdict':(review.passed?'Looks right':'Problems found');
    const kind=!done?'unavailable':textOnly?'textonly':(review.passed?'pass':'fail');
    const why=FALLBACK_WHY[review.fallback_reason];
    const sub=textOnly?`Text-only review (${esc(String(review.model || 'GLM').replace(/^.*\//,''))}) · no recording was viewed, so this is not a visual check${why?' · '+esc(why):''}`:'AI opinion — the simulator decides success';
    return `<div class="op-ai-review" data-ai-review data-review-mode="${textOnly?'text_only':'vision'}"><h4>AI review <span class="op-review-tag" data-result="${kind}">${result}</span></h4><small>${sub}</small><details data-persist-detail="ai-review:${esc(version)}"><summary>Read full review</summary><p>${esc(review.full_text || review.feedback || 'AI review unavailable.')}</p></details><p class="op-review-preview">${esc(review.feedback || 'AI review unavailable.')}</p></div>`;
  }

  function operatorQuickReplies() {
    return `<div class="op-chips">${['Move more slowly','Wrong object picked','Target is out of reach','Looks fine, retry'].map(text=>`<button type="button" data-hint-preset="operator" data-preset-text="${esc(text)}">${text}</button>`).join('')}</div>`;
  }
  const MOMENT_VIEWS={external:'Overview',side:'Side',top:'Top-down',left_wrist:'Left wrist',right_wrist:'Right wrist'};
  function selectedMoments(request) {
    return Array.isArray(request?.selected_moments) ? request.selected_moments.filter(moment=>moment && typeof moment==='object' &&
      Object.hasOwn(MOMENT_VIEWS,moment.view) && Number.isFinite(moment.video_seconds) && moment.video_seconds>=0) : [];
  }
  function momentReplayInfo(snapshot,request,moment) {
    const attempt=snapshot.attempts?.find(a=>a.attempt_id===request.attempt_id);
    const trace=Object.values(snapshot.traces||{}).find(t=>t.attempt_id===attempt?.attempt_id);
    if(!attempt || !trace || !selectedMoments(request).includes(moment))return null;
    if(trace.recording?.views && !trace.recording.views[moment.view])return null;
    if(!trace.recording?.views && moment.view!=='external')return null;
    const kind=moment.view==='external'?'advisor_replay':`advisor_replay_${moment.view}`;
    if(!(trace.evidence||[]).some(e=>e.media_url && e.mime_type?.startsWith('video/') && (!trace.recording?.views || e.kind===kind)))return null;
    return {attemptId:attempt.attempt_id,view:moment.view,seconds:moment.video_seconds};
  }
  function selectedMomentDetails(snapshot,request) {
    const moments=selectedMoments(request);
    const reason=request?.localization?.status==='generic_fallback' && request.localization.reason ? ` · ${esc(request.localization.reason)}` : '';
    if(!moments.length)return `<p class="op-moment-generic" data-moment-generic>Generic request${reason}</p>`;
    return `<div class="op-moments" data-request-moments="${esc(request.request_id)}"><strong>Selected moments</strong><ul>${moments.map((moment,index)=>{
      const target=momentReplayInfo(snapshot,request,moment),role=moment.role==='before'?'Before':moment.role==='after'?'After':'Moment';
      const label=`${moment.moment_id||`#${index+1}`} · ${MOMENT_VIEWS[moment.view]} · ${role} · ${replayTime(moment.video_seconds)}${Number.isInteger(moment.frame_index)?` · frame ${moment.frame_index}`:''}`;
      return `<li><button type="button" data-selected-moment data-moment-request="${esc(request.request_id)}" data-moment-index="${index}" ${target?'':'disabled title="No recording for this view"'}>${esc(label)}</button>${moment.note?`<small>${esc(moment.note)}</small>`:''}</li>`;
    }).join('')}</ul></div>`;
  }
  function placeMomentMarkers(positions,width) {
    const markerWidth=Math.min(74,Math.max(1,width));
    const placed=[];
    return positions.map((position,index)=>({position,index})).sort((a,b)=>a.position-b.position||a.index-b.index).reduce((rows,item)=>{
      const left=Math.max(0,Math.min(width-markerWidth,item.position*width-markerWidth/2));
      let lane=0;
      while(placed.some(row=>row.lane===lane && left<row.left+row.width+4 && row.left<left+markerWidth+4))lane++;
      const row={left,top:1-lane*28,width:markerWidth,lane};
      placed.push(row);rows[item.index]=row;return rows;
    },[]);
  }
  function selectedMomentMarkerHTML(snapshot,attemptId,chosenView,duration,width=300) {
    if(!(Number.isFinite(duration) && duration>0))return '';
    const markers=(snapshot.requests||[]).filter(request=>request.attempt_id===attemptId).flatMap(request=>selectedMoments(request).map((moment,index)=>{
      const target=momentReplayInfo(snapshot,request,moment);
      if(!target || target.view!==chosenView || target.seconds>duration)return null;
      const role=moment.role==='before'?'Before':moment.role==='after'?'After':'Moment';
      const label=`${moment.moment_id||`#${index+1}`} ${role}`;
      return {request,index,moment,target,label};
    })).filter(Boolean);
    const positions=placeMomentMarkers(markers.map(row=>row.target.seconds/duration),width);
    return markers.map((row,i)=>{
      const {request,index,moment,target,label}=row,position=positions[i];
      return `<button type="button" class="op-moment-marker" data-selected-moment data-moment-request="${esc(request.request_id)}" data-moment-index="${index}" style="left:${Number(position.left.toFixed(2))}px;top:${position.top}px;width:${position.width}px;transform:none" aria-label="Selected moment ${esc(label)} · ${esc(MOMENT_VIEWS[chosenView])} · ${replayTime(target.seconds)}" title="${esc(moment.note||label)}">${esc(label)}</button>`;
    }).join('');
  }
  function jumpToSelectedMoment(snapshot,request,moment) {
    const target=momentReplayInfo(snapshot,request,moment);
    if(!target)return false;
    const shown=view.querySelector('[data-execution-viewer]')?.dataset.replayAttempt;
    if(shown!==target.attemptId || cameraChoice(snapshot)!==target.view) {
      stored(`attention.history:${snapshot.run.run_id}`,target.attemptId);
      cameraChoices.set(cameraContext(snapshot),target.view);
      render(snapshot);
    }
    const video=view.querySelector('[data-execution-viewer] video[data-history-replay]');
    if(!video?.requestReplaySeek)return false;
    video.requestReplaySeek(target.seconds,'moment');
    view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
    return true;
  }
  function bindSelectedMomentControls(snapshot) {
    view.querySelectorAll('[data-request-moments] [data-selected-moment]').forEach(button=>button.addEventListener('click',()=>{
      const request=(snapshot.requests||[]).find(r=>r.request_id===button.dataset.momentRequest);
      jumpToSelectedMoment(snapshot,request,selectedMoments(request)[Number(button.dataset.momentIndex)]);
    }));
    const panel=view.querySelector('[data-execution-viewer]');
    const video=panel?.querySelector('video[data-history-replay]');
    const scrubber=video?.nextElementSibling?.querySelector('.ab-replay-scrubber');
    if(!scrubber)return;
    const refresh=()=>{
      scrubber.querySelectorAll('[data-selected-moment]').forEach(marker=>marker.remove());
      const chosenView=panel.querySelector('[data-camera-view][aria-pressed="true"]')?.dataset.cameraView||'external';
      scrubber.insertAdjacentHTML('beforeend',selectedMomentMarkerHTML(snapshot,panel.dataset.replayAttempt,chosenView,video.duration,scrubber.clientWidth));
    };
    scrubber.addEventListener('click',event=>{
      const marker=event.target.closest('[data-selected-moment]');
      if(!marker)return;
      const request=(snapshot.requests||[]).find(r=>r.request_id===marker.dataset.momentRequest);
      jumpToSelectedMoment(snapshot,request,selectedMoments(request)[Number(marker.dataset.momentIndex)]);
    });
    video.addEventListener('loadedmetadata',refresh,{signal:video.industrialTransportAbort?.signal});
    video.addEventListener('durationchange',refresh,{signal:video.industrialTransportAbort?.signal});
    if(typeof ResizeObserver!=='undefined' && video.industrialTransportAbort?.signal){
      const observer=new ResizeObserver(refresh);observer.observe(scrubber);
      video.industrialTransportAbort.signal.addEventListener('abort',()=>observer.disconnect(),{once:true});
    }
    refresh();
  }
  function operatorHelpHistory(snapshot) {
    const seen=new Set();
    const rows=snapshot.requests.filter(r=>{if(seen.has(r.request_id))return false;seen.add(r.request_id);return true;}).sort((a,b)=>(a.created_at || 0)-(b.created_at || 0));
    const thread=rows.map(request=>{
      const attempt=snapshot.attempts.find(a=>a.attempt_id===request.attempt_id),response=snapshot.responses?.[request.response_id];
      const k=attempt?attempt.index+1:null;
      const seconds=response?.created_at!=null && request.created_at!=null ? Math.max(0,Math.round(response.created_at-request.created_at)) : null;
      const author=response?.responder==='advisor_proxy'?'Advisor (simulated human)':response?.responder==='human'?'You':'Operator';
      return {version:Number(request.request_id.match(/:v(\d+):help$/)?.[1]??Infinity),html:`<li data-operator-request="${esc(request.request_id)}"><div><b>${k==null?'Before the first submission':`After submission ${k}`}</b><small>${snapshot.agent&&!response?(request.state==='rejected'?` · refused (${esc(request.reason)})`:' · waiting for a reply'):response?seconds==null?'Answered':`Answered in ${humanDuration(seconds)}`:request.state==='pending'?'Waiting for a reply…':'Closed without a reply'}</small></div><div><p class="op-asked">Asked: "${k==null?'The robot needs help':`Submission ${k} failed`}. How should I fix it?"</p>${operatorRequestView(request.request_view,request.request_id)}${selectedMomentDetails(snapshot,request)}${response?`<span class="op-who">${author}</span><div class="op-clamp" data-operator-copy>${readableReply(response)}</div><button type="button" class="op-more" data-operator-expand="Read full reply">Read full reply</button>`:request.state==='pending'?'<p class="op-quiet">No reply yet.</p>':snapshot.agent&&request.state==='rejected'?`<p class="op-quiet" data-agent-help-refusal>Not answered · refused · not delivered. ${esc(request.reason)}</p>`:'<p class="op-quiet">This request was closed before anyone answered it.</p>'}</div></li>`};
    });
    const hint=snapshot.dev_session && !snapshot.dev_v2 && snapshot.attention_control?.hint;
    const devReply=hint?.content?`<li><div><b>After submission ${Math.max(1,hint.version-1)}</b><small>${hint.answered_at != null && hint.created_at != null ? `Answered in ${humanDuration(hint.answered_at-hint.created_at)}`:'Answered'}</small></div><div><p class="op-asked">Asked: "Submission ${Math.max(1,hint.version-1)} failed. How should I fix it?"</p><span class="op-who">You</span><div class="op-clamp" data-operator-copy>${esc(hint.content)}</div><button type="button" class="op-more" data-operator-expand="Read full reply">Read full reply</button></div></li>`:'';
    const history=[...thread].sort((a,b)=>a.version-b.version).map(row=>row.html).join('');
    return history||devReply?`<ul class="op-thread">${history}${devReply}</ul>`:'';
  }
  function operatorRequestView(projection,requestId) {
    if(!projection || !Array.isArray(projection.items))return '';
    return `<details class="op-request-view" data-request-view data-persist-detail="request-view:${esc(requestId)}"><summary>What this request shows (and what the advisor receives)</summary><ul>${projection.items.map(item=>`<li data-request-view-item><b>${esc(item.label)}</b> ${esc(item.value)}</li>`).join('')}</ul><p>${esc(projection.never_shown)}</p></details>`;
  }
  function devHelpResponder(provider) {
    return provider==='advisor' || provider==='human_proxy' ? 'advisor_proxy' : provider||'unknown';
  }
  function operatorHelp(snapshot,chosen) {
    if(snapshot.lobby){const shared=Lobby.helpHtml(snapshot,operatorHeading('04','HELP &amp; REPLIES',''),HumanReply);if(shared)return shared;const own=operatorHelpInner(snapshot,chosen);return Lobby.sharingHtml(snapshot)?own.replace(/<\/section>\s*$/,Lobby.sharingHtml(snapshot)+'</section>'):own;}
    return operatorHelpInner(snapshot,chosen);
  }
  function operatorHelpInner(snapshot,chosen) {
    if(snapshot.agent?.agent_policy_version==='agent-policy-v2')return agentPolicyHelp(snapshot);
    const end=snapshot.dev_session&&devEndSummary(snapshot.dev_session);
    const modelReview=modelCallReview(snapshot);
    if(modelReview)return `<section class="panel detail ab-current-request" data-core-region="request" data-state="idle" aria-label="Help and replies">${operatorHeading('04','HELP &amp; REPLIES','')}<div class="op-action"><h4>No reply needed</h4><p>${esc(modelReview.message)}</p><p>${esc(modelReview.reason)}</p></div>${operatorHelpHistory(snapshot)}</section>`;
    if(end?.key==='action_approval')return `<section class="panel detail ab-current-request" data-core-region="request" data-state="idle" aria-label="Help and replies">${operatorHeading('04','HELP &amp; REPLIES','')}<div class="op-action"><h4>Action permission closed</h4><p>${esc(end.explanation)}. This action was not executed.</p>${end.review?'<p>Review required · Unresolved work and any unknown paid holds remain recorded.</p>':''}</div>${operatorHelpHistory(snapshot)}</section>`;
    if(snapshot.dev_v2?.lifecycle?.phase==='approval')return `<section class="panel detail ab-current-request" data-core-region="request" data-state="waiting" aria-label="Help and replies">${operatorHeading('04','HELP &amp; REPLIES','')}<div class="op-action need"><h4>A robot action needs your decision</h4><p>${esc(operatorLifecycleCopy(snapshot).text)}</p></div>${operatorHelpHistory(snapshot)}</section>`;
    const waiting=operatorWaiting(snapshot),s=snapshot.dev_session,control=snapshot.attention_control;
    const dev=s && !snapshot.dev_v2;
    const hint=dev?control?.hint:chosen;
    const k=operatorLast(snapshot)?.index+1 || 1;
    const trace=Object.values(snapshot.traces || {}).find(t=>t.attempt_id===operatorLast(snapshot)?.attempt_id);
    const failure=plainError(dev?hint?.feedback?.public_error:executionFailure(trace)?.message);
    const placeholder='Write a short tip in plain words, e.g. "Use smaller steps when moving the arm toward the cup."';
    const prompt=`Submission ${k} failed: ${failure}. What should it do differently?`;
    const key=dev && hint?`${s.session_id}:${hint.request_id}`:'';
    const actions=dev?`<form data-dev-guidance data-request-id="${esc(hint?.request_id)}">${operatorQuickReplies()}<label class="op-guidance-label">Your reply<textarea name="content" maxlength="2000" required placeholder="${esc(placeholder)}">${esc(stored('attention.dev-guidance:'+key)||'')}</textarea></label><div class="op-controls"><button class="ab-button-primary" type="submit" value="answer" ${devGuidancePending.has(key)?'disabled':''}>Send reply</button><small>Watch the replay in 03 before replying</small></div><p role="status" data-dev-guidance-message></p></form>`:chosen?.request_type==='hint'?`<div class="ab-response-form">${operatorQuickReplies()}<label for="ab-hint-content">Your reply</label><textarea id="ab-hint-content" maxlength="4000" placeholder="${esc(placeholder)}"></textarea>${snapshot.run.robot?.execution_arm==='both'?'<div data-hint-scope><label>Target hand<select data-hint-arm aria-label="Hint target hand"><option value="left">Left hand</option><option value="right">Right hand</option><option value="both">Both hands</option></select></label><label>Task phase<select data-hint-phase aria-label="Hint task phase"><option value="pickup">Pickup</option><option value="handoff">Handoff</option><option value="placement">Placement</option></select></label></div>':''}<div class="op-controls"><button class="ab-button-primary" type="button" data-respond="hint">Send reply</button><small>Watch the replay in 03 before replying</small></div></div>`:chosen?.request_type==='approval'?'<div class="op-controls"><button type="button" data-respond="approve">Approve</button><button type="button" data-respond="deny">Deny</button></div>':'<button type="button" data-respond="interrupt">Confirm interrupt request</button>';
    const history=operatorHelpHistory(snapshot);
    const asked=`<p>${esc(prompt)}</p>${!dev&&chosen?.deadline_at!=null?`<p class="ab-countdown" data-reply-countdown data-deadline="${chosen.deadline_at}">${esc(countdown(chosen))}</p>`:''}`;
    const where=`<p>The failed submission is in 03 · Replay &amp; submissions. Watch it before you reply.</p>${chosen?selectedMomentDetails(snapshot,chosen):''}`;
    const next=dev?'Your reply is given to the Dev agent for its next version.':'Your reply goes to the robot before its next submission. If the time runs out, the AI advisor answers instead and the record says so.';
    return `<section class="panel detail ab-current-request" data-core-region="request" data-state="${waiting?'waiting':'idle'}" aria-label="Help and replies">${operatorHeading('04','HELP &amp; REPLIES','')}<div class="op-action ${waiting?'need':'none'}"><h4>${waiting?'The robot needs your help':'✓ Nothing to do'}</h4>${waiting?HumanReply.blocks({a:where,b:asked,c:actions,d:`<p>${next}</p>`}):`<p>${operatorLifecycleCopy(snapshot)?.text || (isTerminal(snapshot)?'This run has ended. The help the robot received is listed below.':"The robot is working on its own. You'll be asked here if it needs help.")}</p>`}</div>${history?HumanReply.block('E','History',history,' data-hr-history'):''}</section>`;
  }

  function operatorBudgetCard(name,value,seconds=false,ended=false,showZero=false,recorded=false,plain=false) {
    if (!value || (value.used==null && value.limit==null) || (value.limit!=null && Number(value.limit)===0 && !Number(value.used) && !showZero)) return '';
    const used=value.used==null?null:Number(value.used),limit=value.limit==null?null:Number(value.limit),out=value.budgeted!==false && used!=null && limit!=null && limit>=0 && used>=limit;
    const warn=!out && used!=null && limit>0 && used/limit>=0.7;
    const format=v=>v==null?'—':seconds?operatorTime(v):number(v);
    return `<div class="op-meter${out&&!recorded&&!plain?' out':warn&&!recorded&&!plain?' warn':''}" data-fill="${limit>0&&used!=null?Math.min(100,Math.round(used/limit*100)):0}"><span>${name}</span><b><em data-count-to="${used==null?'':used}" data-count-seconds="${seconds?'1':''}">${format(used)}</em> <small>${value.unlimited?'no limit':recorded?'recorded':`/ ${format(limit)}`}</small></b>${value.unlimited?'':`<div class="op-budget-track"><i style="width:${pct(used,limit)}%"></i></div>`}${out&&!recorded&&!plain?`<small>Used up${ended?' · this ended the run':''}</small>`:''}</div>`;
  }
  function operatorUnavailableResourceCard(name) {
    return `<div class="op-meter op-meter--na" title="Not tracked for this run"><span>${esc(name)}</span><b>—</b><small>Not tracked for this run</small></div>`;
  }
  function codexRunQuotaText(snapshot) {
    if(snapshot.dev_session?.locked?.config?.model_source!=='codex')return '';
    const usage=snapshot.dev_v2?.quota_usage;
    if(!usage||typeof usage.before!=='number'||typeof usage.after!=='number'||
        !Number.isFinite(usage.before)||!Number.isFinite(usage.after))return '';
    const points=usage.after-usage.before;
    if(points<0)return '';
    return `Codex quota used by this run: ${points<1?'less than 1 point':`about +${Math.round(points)} points`}`;
  }
  // What this run can and cannot be compared with. It sits with Resources, so the title stays short and a phone still shows it.
  function operatorRunNotes(snapshot) {
    const execution = snapshot.dev_session?.locked?.config?.execution_settings?.profile === 'r3-20261025' ? '<span class="op-excluded">Execution settings r3 · not comparable with earlier runs</span>' : '';
    const sdk = snapshot.dev_session ? `<span class="op-excluded" data-sdk-description title="${esc(snapshot.dev_session.locked?.config?.dev_sdk_sha256||'Unsealed legacy SDK description')}">SDK description: ${esc(snapshot.dev_session.locked?.config?.dev_sdk_description||'base stationary')}</span>` : '';
    const scene = fixtureSceneNotice(snapshot.dev_session?.locked?.config);
    return execution||sdk||scene ? `<div class="op-run-notes" data-run-notes>${execution}${sdk}${scene}</div>` : '';
  }
  function operatorResources(snapshot) {
    {const shared=Lobby.resourcesHtml(snapshot);if(shared)return shared;}
    const resources=snapshot.resources,s=snapshot.dev_session;
    const endedKey=s?devEndSummary(s).key:snapshot.eval?.stopped_reason;
    const fields=resourceRows(snapshot);
    const accounting=snapshot.model_token_accounting;
    const free=Boolean(snapshot.dev_v2&&accounting&&['Dev','Advisor','Eval'].every(role=>accounting[role]==='不计限额，仅记录'));
    const freeEval=Boolean(snapshot.dev_v2&&accounting?.Eval==='不计限额，仅记录');
    const kFormat=value=>value==null?'—':Number(value)>=1000?`${Math.round(Number(value)/100)/10}k`:number(value);
    const tokens=resources.tokens;
    const textOnlyCount=textOnlyReviews(snapshot).length;
    const reviewNote=snapshot.dev_eval_enabled && textOnlyCount?`<strong class="op-warn-text" data-text-only-note>${textOnlyCount} Eval agent review${textOnlyCount===1?' was':'s were'} text-only (Qwen unavailable)</strong> `:'';
        const ledger=snapshot.dev_v2?.ledger;
    const exportLink=snapshot.dev_v2?`<a href="/api/dev-v2/experiments/${encodeURIComponent(snapshot.dev_v2.experiment_id)}/export.csv" target="_blank" rel="noopener">Download data (CSV)</a>`:'';
    // Wall-clock time keeps running after a run has ended; it only matters when it is why the run ended.
    const shown=fields.filter(([key])=>!(key==='wall_seconds' && isTerminal(snapshot) && endedKey!=='wall_seconds'));
    return `<section class="panel ab-resource-details" data-resource-details data-resources-run="${esc(snapshot.run.run_id)}" aria-label="Resources">${operatorHeading('05','RESOURCES','')}<div class="op-meters">${shown.map(([key,name,value,seconds])=>{
      const card=operatorBudgetCard(name,value,seconds,isTerminal(snapshot) && (endedKey===key || (key==='executions' && endedKey==='max_attempts')),key==='eval_calls',key==='eval_calls'&&freeEval,key==='help_wait_seconds') || operatorUnavailableResourceCard(name);
      return `${s?`<div data-dev-budget-key="${key}">`:''}${card}${s?'</div>':''}`;
    }).join('')}</div>${operatorRunNotes(snapshot)}<div class="op-budget-foot"><span>${reviewNote}${quotaProbeNotice(snapshot)}${tokens && (free||Number(tokens.limit)>0)?`AI usage: ${kFormat(tokens.used)}${free?' tokens':' of '+kFormat(tokens.limit)+' tokens'}`:''}${free?'<small data-free-models-tag>free models · recorded, not limited</small>':''}</span><span>${ledger?.recompute_matches===false?'<strong class="op-data-failure">Data check failed · tell the research team</strong> ':''}${exportLink}</span></div></section>`;
  }

  // End operator presentation.
  // Page title, the same pattern as the Memory monitor's: amber eyebrow, condensed headline, the run's status on the right.
  // 11-18 (user, 03 split): what this run is, in one line under the title.
  function operatorRunLine(snapshot) {
    const run=snapshot.run,config=snapshot.dev_session?.locked?.config||{};
    const arm={both:'both arms',left:'left arm',right:'right arm',single:'single arm'}[run.robot?.execution_arm||config.execution_arm];
    const robot=String(run.robot?.model||config.robot||'').replace('OpenArm365','OpenArm').replace('PandaOmron','Franka Panda · Omron base');
    const description=snapshot.task_plan?.definition?.description;
    return [description&&description!==taskTitle(run)?String(description).replace(/[.\s]+$/,''):'',robot?`${robot}${arm?' · '+arm:''}`:'',run.seed==null?'':`seed ${run.seed}`].filter(Boolean).join(' · ');
  }
  // How far along and how much is left: attempts and wall time (Remote has no time limit).
  function operatorRunMeter(snapshot) {
    const a=snapshot.agent;if(!a?.limits)return '';
    const limit=a.limits.formal_versions,used=a.counts?.formal_versions??0,ended=isTerminal(snapshot);
    const hours=t=>{const h=Math.floor(t/3600),m=Math.round(t%3600/60);return h?`${h} h${m?` ${m} min`:''}`:`${m} min`;};
    const attempts=ended?`${used} of ${limit} submissions used`:`Submission ${Math.min(limit,used+1)} of ${limit}`;
    const time=a.wall_limit?`${hours(a.wall_seconds||0)} of ${hours(a.wall_limit)}`:'';
    const pctA=Math.min(100,used/limit*100),pctT=a.wall_limit?Math.min(100,(a.wall_seconds||0)/a.wall_limit*100):0;
    return `<span class="op-title-meter" title="Submissions used and time used (paused time does not count)"><span><b>${esc(attempts)}</b><i style="--p:${pctA}%"></i></span>${time?`<span><b>${esc(time)}</b><i style="--p:${pctT}%"></i></span>`:''}</span>`;
  }
  function operatorTitle(snapshot) {
    const run = snapshot.run, name = taskTitle(run), cut = name.indexOf(':');
    const receipts = (snapshot.dev_v2?.jobs || []).map(job=>job.receipt || {}).filter(Boolean);
    const drift = snapshot.host_drift || snapshot.dev_v2?.host_drift || run.host_drift || receipts.find(row=>row.host_drift?.length)?.host_drift || [];
    const hostNotice = drift.length ? `<br><span data-host-drift>host libs changed since lock built: ${drift.map(row=>`${esc(row.path)}: ${esc(String(row.expected).slice(0,8))} -> ${esc(String(row.actual).slice(0,8))}`).join('; ')}</span>` : '';
    const hosts = new Set(receipts.map(row=>row.host_fingerprint_sha256).filter(Boolean));
    const hostSummary = snapshot.host_differs || snapshot.dev_v2?.host_differs || hosts.size > 1 ? '<span data-host-differs> · host differs</span>' : '';
    const record = navigationRecords().find(r => r.development ? r.session_id === selectedDev : !selectedDev && r.run_id === selectedRun);
    const policy = snapshot.attention_control?.active_policy || run.policy_id;
    const eyebrow = ['Run', relativeTime(record?.created_at ?? run.created_at), policy ? policyTitle(policy) : '', run.seed == null ? '' : `Scene seed ${run.seed}`].filter(Boolean).join(' · ');
    const head = cut > 0 ? `${esc(name.slice(0, cut))} <em>${esc(name.slice(cut + 1).trim())}</em>` : esc(name);
    // 11-18 (user): a paused run said "Running" here (the run list record does not know about pause); the run's own controls do
    const ctl = snapshot.dev_v2?.run_controls?.state;
    const word = record ? (ctl === 'paused' ? 'Paused' : ctl === 'pausing' ? 'Pausing' : recordStatus(record)) : '';
    // 11-27 (user): a run that stopped itself says why here too ("Failed · $35 limit"), the full reason on hover.
    const endWhy = record && !recordIsActive(record) && outcomeKind(word)==='bad' ? treeEndWhy(record) : '';
    const endTip = endWhy ? ` title="${esc(devEndSummary({reason:record.reason,state:record.state||record.status,stop_detail:record.stop_detail}).title)}"` : '';
    const status = record ? `<span class="op-title-status" data-outcome="${outcomeKind(word)}"${endTip}>${esc(endWhy ? `${word} · ${endWhy}` : word)}</span>` : '';
    // 11-18 ui改动 (user): New run is always in the title; while a run is live it is the quiet outlined form, so it does not compete with Pause/Stop.
    const ended = isTerminal(snapshot) || snapshot.lobby;
    const newRun = ended ? launchButton(snapshot, true) : launchButton(snapshot, true).replace('op-new-run"', 'op-new-run op-new-run-quiet"');
    // 11-18 ui改动: the dev-test notice is a small tag beside the status (was a banner in the top bar).
    const devNote = snapshot.dev_session && !DEBUG_VIEW && root.dataset.remote !== '1' ? '<span class="op-title-dev" title="Development test · not counted in comparisons">Dev test</span>' : '';
    // 11-18 ui改动: Run again / Continue from an attempt sit in a ⋯ menu next to New run.
    const pair = snapshot.dev_v2_selection?.dev_mode === 'agent' ? runAgainButton(snapshot) + continueButton(snapshot) : '';
    // 11-25 (user): no ⋯ menu beside New run; Run again and Continue from a submission sit at the top of the Details tab (runActionsHtml).
    const more = '';
    const fork = snapshot.dev_v2_selection?.fork;
    const forkSource = fork ? navigationRecords().find(r => r.session_id === `v2-${fork.cell}`) : null;
    const forkWhen = forkSource ? relativeTime(forkSource.created_at) : '';
    const lineage = fork ? `<a class="op-lineage" href="${snapshot.dev_v2_selection?.embodiment==='franka'?'/ui/franka':'/ui/'}?dev=v2-${esc(fork.cell)}#exp=${esc(fork.experiment_id)}" title="Open the source run">${forkIcon(13)}Continued from Submission ${esc(fork.version)}${forkWhen ? ` · ${esc(forkWhen)}` : ''}</a><span class="op-excluded">Excluded from comparison</span>` : '';
    // 11-25 (user: "put a timer on the page for attention time"): the owner sees the time counted on this run's page.
    // A Zero shot run counts no human time, so it has no clock.
    const clock = record && globalThis.HailActive && globalThis.Lobby?.isMine?.(record) && !globalThis.LiteModel?.zeroShot?.(record) ? attnClockHtml() : '';
    return `<header class="op-page-title" data-page-title><div><p>${snapshot.lobby&&!snapshot.lobby.mine?`<span class="lb-owner">${window.Lobby.avatar(snapshot.lobby,'sm')}${esc(window.Lobby.personOf(snapshot.lobby))}'s</span> `:''}${lineage}${hostNotice}${hostSummary}</p><h1>${head}</h1></div><div class="op-title-actions">${devNote}${status}${clock}${newRun}${more}</div></header>`;
  }

  function runSettings(snapshot = null, launch = null) {
    const title = '<h3>Task & Run Settings</h3>';
    if (!snapshot && !DEBUG_VIEW) return `<section class="panel ab-run-settings" data-run-settings>${operatorHeading('01','TASK SETUP','')}<p>Use New run to choose a task.</p></section>`;
    if (!snapshot) return `<section class="panel ab-run-settings" data-run-settings aria-label="Task & Run Settings"><div class="panel-title">${title}</div><p class="minor">${launch ? 'Launch request accepted; waiting for the executor to register this run.' : 'No run selected. Use New run to configure the task, assistance mode and budgets.'}</p></section>`;
    const run = snapshot.run;
    // Describe known execution mechanisms in user language without inventing a model.
    const developerActivity = snapshot.dev_session ? 'Automatic policy iteration' : new Map([['formal-generated-policy','Using an approved policy'],
      ['trusted-policy-callback','Using a supplied policy'], ['scripted','Using a scripted policy']]).get(run.developer_model);
    const nativeEvaluator = run.evaluator_model === 'native_evaluator';
    const evaluatorModel = snapshot.eval?.model || (nativeEvaluator ? null : run.evaluator_model);
    const field = (value, attr) => value ? `<dl class="ab-agent-fields"><div><dt>Model</dt><dd class="model-tag" ${attr}>${esc(value)}</dd></div></dl>` : '';
    const developerFields = developerActivity && !snapshot.dev_session ? '' : field(run.developer_model, 'data-developer-model');
    const evaluatorFields = field(evaluatorModel, 'data-evaluator-model');
    const settings = [['Task',taskDisplayName(run)],['Benchmark',{robocasa365:'RoboCasa365',robocasa:'RoboCasa',robosuite:'Robosuite'}[run.suite] || run.suite],
      ['Attention policy',policyTitle(snapshot.attention_control?.active_policy||run.policy_id)],['Execution target',label(run.execution_target)],
      ['Assistance mode',label(run.assistance_mode)]];
    if (snapshot.dev_session) { settings.splice(2,1,['Iteration mode','Automatic policy revision']); settings.pop(); }
    if (['robocasa','robocasa365'].includes(run.suite)) settings.splice(2,0,
      ['Robot',run.robot?.model || 'Not recorded'],
      ['Execution mode',run.robot?.execution_arm === 'left' ? 'Left only' : run.robot?.execution_arm === 'right' ? 'Right only' : run.robot?.execution_arm === 'both' ? 'Both arms' : run.robot?.execution_arm === 'single' ? 'Single arm' : 'Not recorded']);
    const base = run.robot_configuration?.base || run.base;
    if (snapshot.dev_session?.locked?.config?.embodiment==='franka') settings.push(['Base','Omron mobile base']);
    else if (['mobile_base_joint_drive','mujoco_joint_driven_planar_base','official_hybrid_mobile_base'].includes(base?.capability)) settings.push(['Base','Mobile']);
    else if (base?.capability === 'stationary') settings.push(['Base','Stationary']);
    else if (run.suite === 'robocasa' && run.robot?.model === 'OpenArm' && !base) settings.push(['Base','Fixed mount']);
    const technical = [['Full record ID',run.run_id],['Seed',run.seed]];
    if (snapshot.dev_session) technical.push(['Layout / style',`${snapshot.dev_session.locked.config.layout_id} / ${snapshot.dev_session.locked.config.style_id}`],['Session',snapshot.dev_session.session_id],['Formal eligible','false']);
    if (run.robot_configuration) {
      if (run.robot_configuration.controller != null) technical.push(['Controller',run.robot_configuration.controller]);
      if (run.robot_configuration.config_sha256 != null) technical.push(['Configuration SHA-256',run.robot_configuration.config_sha256]);
    }
    if (base?.model != null) technical.push(['Base model',base.model]);
    if (base?.capability != null) technical.push(['Base capability',base.capability]);
    const details = `<details class="ab-run-details" data-run-details data-persist-detail="run-details:${esc(run.run_id)}"><summary>Run details<span>Seed · technical configuration</span></summary><dl>${technical.map(([key,value])=>`<div><dt>${esc(key)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl></details>`;
    const lockIcon = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 7V5a3 3 0 0 1 6 0v2M4 7h8v7H4zM8 10v1"/></svg>';
    return `${DEBUG_VIEW ? `<section class="panel ab-run-settings" data-run-settings data-settings-run="${esc(run.run_id)}" aria-label="Task & Run Settings">
      <div class="panel-title">${title}<span class="ab-settings-state" aria-label="Configuration status">${run.locked ? lockIcon : ''}${run.locked ? 'Configuration locked' : 'Not locked yet'}</span></div>
      <div class="ab-settings-grid">${parameterDecks(settings)}</div>
      ${details}
      <div class="ab-settings-agents" data-settings-agents aria-label="Developer and evaluator">
        ${armStatus(snapshot)}<div class="agent-row" data-agent-role="developer"><span class="agent-icon" aria-hidden="true">DEV</span><div class="agent-info"><b>Developer</b><small>${esc(developerActivity || (run.developer_model ? 'Policy development' : 'Model information unavailable'))}</small>${developerFields}</div></div>
        <div class="agent-row eval" data-agent-role="evaluator"><span class="agent-icon" aria-hidden="true">EVAL</span><div class="agent-info"><b>Evaluator</b><small>${snapshot.dev_session?'Independent native task evaluation':esc(diagnosticStatus(snapshot.eval?.status))}</small>${snapshot.eval?.status === 'failed' ? '<small data-diagnostic-note>Diagnosis only; the native task outcome is reported separately.</small>' : ''}${evaluatorFields}</div></div>
      </div></section>` : operatorTitle(snapshot)+operatorSettings(snapshot)}`;
  }
  function parameterDecks(settings) {
    const decks = [
      ['task', ['Task', 'Benchmark']],
      ['execution', ['Robot', 'Execution mode', 'Base', 'Execution target']],
      ['policy', ['Attention policy', 'Assistance mode', 'Iteration mode']],
    ];
    return decks.map(([name, keys]) => {
      const fields = keys.map(key => settings.find(field => field[0] === key)).filter(Boolean);
      if (!fields.length) return '';
      return `<dl class="ab-param-group ab-param-${name}" style="--param-columns:${fields.length}">${fields.map(([key,value]) =>
        `<div data-setting="${esc(key)}"${key === 'Task' ? ' class="ab-setting-task"' : ''}><dt>${esc(key)}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>`;
    }).join('');
  }
  function devV2LedgerDetails(snapshot) {
    const c=snapshot.dev_v2,g=c.ledger.goal,base=`/api/dev-v2/experiments/${encodeURIComponent(c.experiment_id)}`;
    return `<details data-persist-detail="v2-ledger:${esc(c.key)}"><summary>Experiment ledger & exports</summary><p>${esc(c.mode==='interactive'?'Interactive session · excluded from comparison':'Frozen experimental policy')} · Development only</p><p>Goal: <code>${esc(c.ledger.goal_id)}</code> · Experiment: <code>${esc(c.experiment_id)}</code></p><p><a href="${base}/export.json" target="_blank">Export JSON</a> · <a href="${base}/export.csv" target="_blank">Export CSV</a> · <a href="${base}/ledger.json" target="_blank">Resource ledger</a></p><p>Recomputed ledger: ${c.ledger.recompute_matches?'matches':'MISMATCH · review required'}</p><pre>${esc(JSON.stringify({limits:g.limits,used:g.used,reserved:g.reserved},null,2))}</pre></details>`;
  }

  // Attention efficiency: task progress per unit of human attention.
  // Progress is the native pass/fail of each attempt (no partial credit is recorded).
  // Attention is the time between a help request and a person's reply, plus the logical credit each reply costs.
  function attentionLedger(snapshot) {
    const attempts=[...snapshot.attempts].sort((a,b)=>a.index-b.index);
    const succeeded=a=>{const v=snapshot.agent&&snapshot.dev_session?.versions?.find(v=>v.version===a.index+1);if(v?.scenes_total===3)return v.scenes_passed===3;const n=snapshot.eval?.native_outcomes?.[a.attempt_id];return n?.evaluated===true?n.native_success===true:a.status==='succeeded';};
    const solved=attempts.find(succeeded)||null;
    // 11-23: which attempts exist, and their tries, is the flow's (agentFlow); snapshot.attempts only adds their results.
    const flow=snapshot.agent?agentFlowOf(snapshot):null;
    const rows=[], control=snapshot.attention_control, dev=snapshot.dev_session;
    if (snapshot.agent) {
      for(const request of snapshot.requests){
        const response=snapshot.responses[request.response_id],help=request.agent_help;
        rows.push({id:request.request_id,kind:'advisor',reason:request.reason,requestedAt:request.created_at,answeredAt:response?.created_at,state:request.state,responder:help.provider==='human_assisted'?'human_assisted':help.provider==='human'?'human':'advisor',nextIndex:help.after_version,help});
      }
    } else if (dev && !snapshot.dev_v2) {
      const events=control?.events||[];
      for (const e of events.filter(x=>x.kind==='hint_requested')) {
        const closed=events.find(x=>x.request_id===e.request_id && /^hint_(answered|skipped)$/.test(x.kind));
        rows.push({id:e.request_id,kind:'hint',reason:control?.hint?.request_id===e.request_id?control.hint.reason:null,requestedAt:e.at,answeredAt:closed&&closed.kind==='hint_answered'?closed.at:null,state:closed?closed.kind.slice(5):'pending',responder:'human',nextIndex:e.version});
      }
    } else if (dev) {
      for (const job of (dev.jobs||[]).filter(j=>['advisor','demo'].includes(j.kind)).sort((a,b)=>a.version-b.version))
        rows.push({id:job.job_id||`${job.kind}:${job.version}`,kind:job.kind==='demo'?'demo':'advisor',reason:null,requestedAt:null,answeredAt:null,state:job.state==='settled'?'answered':'pending',responder:'advisor',nextIndex:job.version-1});
    } else {
      for (const r of snapshot.requests||[]) {
        const response=snapshot.responses?.[r.response_id], linked=snapshot.response_evidence?.[r.request_id]?.association?.attempt_id;
        const from=attempts.find(a=>a.attempt_id===r.attempt_id), next=attempts.find(a=>a.attempt_id===linked);
        rows.push({id:r.request_id,kind:r.request_type||'hint',reason:r.reason,requestedAt:r.created_at,answeredAt:response?.created_at??null,state:response?'answered':r.state,responder:response?.responder==='human'?'human':response?'advisor':(r.mode==='live_human_first'?'human':'advisor'),nextIndex:next?next.index:from?from.index+1:null});
      }
    }
    rows.sort((a,b)=>(a.nextIndex??Infinity)-(b.nextIndex??Infinity)||(a.requestedAt??0)-(b.requestedAt??0)||String(a.id).localeCompare(String(b.id)));
    const now=Date.now()/1000, ended=isTerminal(snapshot);
    for (const row of rows) {
      row.seconds=row.responder==='human'&&row.requestedAt!=null?(row.answeredAt!=null?Math.max(0,row.answeredAt-row.requestedAt):row.state==='pending'?Math.max(0,now-row.requestedAt):0):0;
      if(snapshot.agent)row.seconds=row.responder!=='human_assisted'&&(row.help.charged===true||row.help.delivered)?Number(row.help.hint_human_seconds)||0:0;
      const next=attempts.find(a=>a.index===row.nextIndex);
      row.effect=row.state!=='answered'?(row.state==='pending'&&!ended?'awaiting_reply':'no_reply'):!next?(ended?'no_next':'waiting'):succeeded(next)?'fixed':next.status==='running'&&!ended?'running':'still_failed';
    }
    const humanSeconds=rows.reduce((t,r)=>t+r.seconds,0);
    // 11-27 (user): the total is split by who answered (AI advisor vs a person; human-first runs have both).
    const personSeconds=rows.filter(r=>r.responder==='human').reduce((t,r)=>t+r.seconds,0),aiSeconds=humanSeconds-personSeconds;
    const humanRows=rows.filter(r=>r.responder==='human'&&r.state==='answered').length;
    const credits=snapshot.resources?.help_count||snapshot.resources?.assistance||null;
    const judged=rows.filter(r=>r.effect==='fixed'||r.effect==='still_failed');
    const maximum=snapshot.agent?.limits?.formal_versions??snapshot.dev_session?.budget?.executions??snapshot.task_plan?.max_attempts??attempts.length;
    return {rows,attempts,flow,solved,passedIds:new Set(attempts.filter(succeeded).map(a=>a.attempt_id)),attemptsRun:attempts.length,maximum,humanSeconds,personSeconds,aiSeconds,humanRows,assistedRows:rows.filter(r=>r.responder==='human_assisted'&&r.state==='answered').length,requests:rows.length,
      credits:credits&&credits.used!=null?credits:{used:rows.length,limit:null},hits:rows.filter(r=>r.effect==='fixed').length,judged:judged.length,
      anyHuman:rows.some(r=>r.responder==='human'),terminal:isTerminal(snapshot)||(dev&&['stopped','budget_exhausted','failed','needs_review','completed','cancelled'].includes(dev.state))};
  }
  // 11-25 (user): help time is shown in minutes (was seconds): 0.2 min, 1.5 min, 12 min.
  function helpMin(seconds){const m=Math.max(0,Number(seconds)||0)/60;return `${m>=10?Math.round(m):m.toFixed(1)} min`;}
  function attentionTime(seconds) {
    return helpMin(seconds);
  }
  function attentionStripModel(ledger,minWidth=900) {
    const ended=!!ledger.terminal&&ledger.attempts.length>0;
    // 11-10 (user): the strip grows with the run. Only attempts that happened are drawn, plus one circle for the next
    // attempt while none is running; the rest of the limit stays hidden (it is named in the summary instead).
    const flowAttempts=ledger.flow?.attempts||[],recorded=new Set(ledger.attempts.map(a=>a.index));
    const reached=Math.max(ledger.attempts.length,flowAttempts.length);
    const running=ledger.attempts.some(a=>a.status==='running')||flowAttempts.some(f=>!recorded.has(f.index)&&f.submit?.ok);
    const upcoming=Math.max(reached+(running&&!ledger.flow?.current.tries.length?0:1),ledger.rows.length?1:0);   // tries since the last attempt need its next circle
    const count=ended?reached:Math.max(reached,ledger.maximum?Math.min(ledger.maximum,upcoming):upcoming);
    const attempts=Array.from({length:count},(_,index)=>{
      const attempt=ledger.attempts.find(a=>a.index===index);
      const first=!!attempt&&ledger.solved?.attempt_id===attempt.attempt_id;
      // 11-22 (user): every attempt that passed its own scene counts, not only the run's first success.
      const solved=first||(!!attempt&&!!ledger.passedIds?.has(attempt.attempt_id));
      // No snapshot attempt yet (Eval still going, or the submit failed and no version was recorded): the flow's submitted try says how it went.
      const submitted=!attempt&&flowAttempts.find(f=>f.index===index)?.submit;
      // 11-24 (owner): a submitted try whose Eval said not passed is failed even with no version saved (the run died before writing it),
      // and once the run has ended nothing is still pending: an attempt left "running" is drawn failed.
      const pending=s=>s==='running'&&ledger.terminal?'failed':s;
      const fromTry=t=>t.passed===true?'solved':t.passed===false||!t.ok?'failed':'running';
      return {index,id:attempt?.attempt_id||null,first,state:pending(!attempt?(submitted?fromTry(submitted):'future'):solved?'solved':attempt.status==='running'?'running':'failed')};
    });
    const grouped=new Map();
    let requests=ledger.rows.map((row,index)=>{
      const after=Math.max(-1,Math.min(count-1,Number.isInteger(row.nextIndex)?row.nextIndex-1:ledger.attempts.length-1));
      const stack=grouped.get(after)||0;grouped.set(after,stack+1);
      return {...row,number:index+1,after,stack,dashed:row.effect==='awaiting_reply'||row.effect==='waiting'||row.effect==='running'};
    });
    // One slot per gap between attempts; a gap holding several help arcs widens so their labels never collide.
    // An ended run stops at its last attempt and shows an end marker instead of attempts that never ran.
    const margin=48,most=Math.max(1,...grouped.values()),endsWithHelp=grouped.has(count-1);
    const endExtra=ended&&!endsWithHelp?130:0,endPad=ended?60:0;
    const slots=Math.max(0,count-1)+(grouped.has(-1)?1:0)+(endsWithHelp?1:0);
    const base=Math.max(150,...[...grouped.values()].map(n=>n*92+48));
    const natural=Math.round(Math.max(320,2*margin+slots*base+endExtra+endPad));
    const step=slots?Math.min(Math.max(base,(minWidth-2*margin-endExtra-endPad)/slots),Math.max(base,260)):base;
    const left=grouped.has(-1)?margin+step:margin;
    const lastX=left+Math.max(0,count-1)*step;
    const endX=ended?(endsWithHelp?lastX+step:lastX+endExtra):null;
    const width=Math.round(Math.max(320,(ended?endX+58:lastX+(endsWithHelp?step:0))+margin));
    const baseline=Math.round(92+(most-1)*28);
    requests=requests.map(row=>{
      const n=grouped.get(row.after),mid=(row.after<0?left-step:left+row.after*step)+step/2;
      return {...row,mid,x:mid+(row.stack-(n-1)/2)*46,top:baseline-56-row.stack*28};
    });
    attempts.forEach(attempt=>{attempt.x=left+attempt.index*step;});
    return {attempts,requests,width,natural,left,step,baseline,height:baseline+98,before:grouped.has(-1),after:endsWithHelp&&!ended,ended,endX};
  }
  function attentionFilterMatches(row,filter) {
    return filter==='all'||filter==='human'&&(row.responder==='human'||(row.help?.delivered||row.help?.charged===true)&&row.seconds>0)||(filter==='paid'||filter==='rate')&&row.effect==='fixed';
  }
  function attentionFrontier(snapshot) {
    const policies=snapshot.comparison?.policies||[];
    if (!policies.length) return '';
    const useTime=policies.some(p=>p.average_human_seconds>0), key=useTime?'average_human_seconds':'average_assistance_used';
    const xmax=Math.max(1,...policies.map(p=>Number(p[key])||0))*1.15, W=560, H=230, L=48, R=16, T=14, B=40;
    const x=v=>L+(Number(v)||0)/xmax*(W-L-R), y=v=>T+(1-v)*(H-T-B);
    const active=snapshot.attention_control?.active_policy||snapshot.run.policy_id;
    const dots=policies.map(p=>{
      const cx=x(p[key]),cy=y(p.success_rate),on=p.policy_id===active;
      return `<g class="op-frontier-pt${on?' active':''}"><circle cx="${cx}" cy="${cy}" r="${on?8:6}"/><text x="${cx+(cx>W-120?-12:12)}" y="${cy+4}" text-anchor="${cx>W-120?'end':'start'}">${esc(policyTitle(p.policy_id))} · ${Math.round(p.success_rate*100)}% (${p.successes}/${p.runs})</text></g>`;
    }).join('');
    const grid=[0,.5,1].map(v=>`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end">${v*100}%</text>`).join('');
    const ticks=[0,.5,1].map(f=>`<text x="${x(xmax*f)}" y="${H-20}" text-anchor="middle">${useTime?attentionTime(xmax*f):number(xmax*f)}</text>`).join('');
    return `<div class="op-frontier" data-attention-frontier><h4>Success vs. human attention <small>across finished runs of this task · each dot is one help strategy</small></h4><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Success rate against average ${useTime?'human time':'help requests'} per run"><g class="op-frontier-grid">${grid}</g>${ticks}<text x="${(L+W-R)/2}" y="${H-3}" text-anchor="middle" class="op-frontier-axis">${useTime?'Average human time per run':'Average help requests per run'} →</text>${dots}</svg>${snapshot.comparison.comparable?'':'<p class="minor">These strategies were not run on the same seeds, so read the chart as a rough guide, not a fair comparison.</p>'}</div>`;
  }
  function attentionEfficiency(snapshot) {
    const g=attentionLedger(snapshot),model=attentionStripModel(g),runId=snapshot.run.run_id;
    // Agent runs draw Start 160 to the left of Attempt 1. Help asked before Attempt 1 arcs over that same gap (11-12:
    // it used to start left of Start, with its bar on the Start label), so no extra slot is kept for it.
    if(snapshot.agent){const shift=model.before?160-model.step:160;model.left+=shift;model.width+=shift;model.natural+=shift;if(model.endX!=null)model.endX+=shift;model.requests.forEach(r=>{if(r.after<0){const offset=r.x-r.mid;r.mid=model.left-80;r.x=r.mid+offset;}else{r.x+=shift;r.mid+=shift;}if(!r.help.delivered)r.dashed=true;});}
    // 11-18 (user, ui改动 02): each gap is as wide as what happened in it (tries, help arcs), not one fixed step.
    if(snapshot.agent)layoutAgentGaps(snapshot,model);
    // 11-18 (user: the video is the main part): Agent flows are drawn 50 px shorter — a lower Help arc and one label line
    // under each attempt ("Attempt 1 · out of reach"); circles, dots and text keep their size.
    if(snapshot.agent){model.baseline-=28;model.requests.forEach(r=>{r.top-=16;});}
    // 11-21 (user: many helps stacked up took a lot of height): helps in the same gap fold into one label
    // ("Help #1–#3 · 383.4 s ▾"); a click lists them. The flow loses the extra rows the stack needed.
    // 11-22 (user: "如果attempt有求助 就分开来"): a help asked right after an Attempt's own execution (it points at the
    // Attempt circle) is never folded in; it keeps its own label and stem. Only helps that point into the tries of a gap
    // (try dots) share a group label. Each gap then needs one row per label, lowest first in order.
    const helpGroups=new Map();
    if(snapshot.agent){
      const tries=snapshot.agent.tries||[];
      const intoTries=r=>{const n=helpTryNumber(snapshot,r),t=n!=null?tries.find(q=>q.number===n):null;return !!t&&!t.submitted;};
      const by=new Map();model.requests.filter(intoTries).forEach(r=>by.set(r.after,[...(by.get(r.after)||[]),r]));
      by.forEach(list=>{if(list.length>1)list.forEach(r=>helpGroups.set(r.id,list));});
      const rowOf=new Map(),next=new Map();
      [...model.requests].sort((a,b)=>(a.stack||0)-(b.stack||0)).forEach(r=>{
        const group=helpGroups.get(r.id);
        if(group&&rowOf.has(group[0].id)){rowOf.set(r.id,rowOf.get(group[0].id));return;}
        const row=next.get(r.after)||0;next.set(r.after,row+1);rowOf.set(r.id,row);
      });
      const oldMax=Math.max(0,...model.requests.map(r=>r.stack||0)),newMax=Math.max(0,...rowOf.values());
      const delta=(oldMax-newMax)*28;
      model.requests.forEach(r=>{const row=rowOf.get(r.id)??(r.stack||0);r.top+=((r.stack||0)-row)*28-delta;r.stack=row;});
      if(delta){model.baseline-=delta;model.height-=delta;}
    }
    const agentSelected=snapshot.agent?stored(`attention.history:${runId}`):null;
    const state=g.solved?'solved':g.terminal?'unsolved':'running';
    const filter=['all','human','paid','rate'].includes(stored(`attention.efficiency.filter:${runId}`))?stored(`attention.efficiency.filter:${runId}`):'all';
    const selected=g.rows.find(r=>String(r.id)===stored(`attention.efficiency.help:${runId}`));
    const time=helpMin(g.humanSeconds);
    const delivered=g.rows.filter(r=>r.state==='answered').length;
    const corrections=snapshot.agent?g.rows.filter(r=>r.help.cost_corrected).map(r=>`corrected; recorded ${helpMin(r.help.recorded_hint_human_seconds)}`).join(' · '):'';
    const requestSummary=g.requests?`${g.requests} help request${g.requests===1?'':'s'}`:'no help requested';
    const creditSummary=`${g.credits.used} credit${g.credits.used===1?'':'s'}`;
    const humanSummary=!snapshot.agent&&g.requests&&!g.anyHuman?`answered by the automatic advisor, 0 s of human time`:`${time} of human time`;
    let rate,rateNote;
    if(g.solved&&!g.requests){rate='No help needed';rateNote='solved with zero human attention';}
    // 11-11: shown as human time per solved task; tasks per human-minute rounded every real run to 0.0.
    else if(g.solved&&g.humanSeconds>0){rate=helpMin(g.humanSeconds);rateNote='of human attention for 1 solved task';}
    else if(g.solved){rate=`${g.requests} help`;rateNote=`request${g.requests===1?'':'s'} for 1 solved task`;}
    else {rate='—';const ns=g.terminal?'not solved':'not solved yet';rateNote=g.requests?`${ns} · ${g.anyHuman?attentionTime(g.humanSeconds)+' of human time':g.requests+' help request'+(g.requests===1?'':'s')} spent`:ns;}
    const hit=snapshot.agent?`${g.hits} of ${delivered} delivered`:g.judged?`${g.hits} / ${g.judged}`:'—';
    const effect={fixed:['✓ Next submission succeeded','good'],still_failed:['✕ Next submission still failed','bad'],running:['● Next submission running','mid'],waiting:['… Waiting for the next submission','mid'],no_next:['— Run ended before another submission','mid'],awaiting_reply:['● Waiting for a reply','mid'],no_reply:['— No reply given','mid']};
    const kind={hint:'Hint',approval:'Approval',interrupt:'Interrupt',advisor:'Automatic advisor',demo:'Example'};
    const {baseline,step}=model,R=24;
    // Agent runs caption each segment at baseline+26 ("26 checks · 5 previews"); keep the cost bars clear of it (10-30).
    // 11-18 (user): Agent runs carry the human time in the Help label, so nothing is drawn below the captions.
    const costBottom=snapshot.agent?86:74,height=snapshot.agent?baseline+68:model.height+costBottom-74;  // 11-25: +16 for the time row
    const x=index=>model.xs?(model.xs[index]??(index<0?model.startX:model.xs.at(-1)+150)):model.left+index*step;
    const lines=model.attempts.slice(0,-1).map((_,i)=>`<line x1="${x(i)+R}" x2="${x(i+1)-R}" y1="${baseline}" y2="${baseline}" class="op-attn-connector"/>`).join('');
    const start=snapshot.agent?`<g class="op-attn-endpoint"><circle cx="${(model.startX??model.left-160)}" cy="${baseline}" r="6"/><text x="${(model.startX??model.left-160)}" y="${baseline+44}" text-anchor="middle">Start</text></g><line x1="${(model.startX??(model.startX??model.left-160))+6}" x2="${model.left-R}" y1="${baseline}" y2="${baseline}" class="op-attn-connector"/>`:model.before?`<g class="op-attn-endpoint"><circle cx="${x(-1)}" cy="${baseline}" r="6"/><text x="${x(-1)}" y="${baseline+44}" text-anchor="middle">Start</text></g><line x1="${x(-1)+6}" x2="${x(0)-R}" y1="${baseline}" y2="${baseline}" class="op-attn-connector"/>`:'';
    const outcome=g.solved?'Completed':(typeof systemFailure==='function'&&systemFailure(snapshot))?'System problem':'Not completed';
    const endX=model.endX;
    const endMark=model.ended?`<line x1="${x(model.attempts.length-1)+R}" x2="${endX-58}" y1="${baseline}" y2="${baseline}" class="op-attn-connector"/><g class="op-attn-end ${g.solved?'solved':'unsolved'}"><rect x="${endX-58}" y="${baseline-21}" width="116" height="42" rx="21"/><text class="op-attn-end-small" x="${endX}" y="${baseline-4}" text-anchor="middle">Ended</text><text x="${endX}" y="${baseline+12}" text-anchor="middle">${outcome}</text></g>`:'';
    const extra=model.after?`<line x1="${x(model.attempts.length-1)+R}" x2="${x(model.attempts.length)-14}" y1="${baseline}" y2="${baseline}" class="op-attn-connector op-attn-unreached"/><g class="op-attn-endpoint next"><circle cx="${x(model.attempts.length)}" cy="${baseline}" r="14"/><text x="${x(model.attempts.length)}" y="${baseline+44}" text-anchor="middle">Next</text></g>`:'';
    const activity=snapshot.agent?agentActivityMarks(snapshot,model):'';
    // 11-20 (user: "help needs to point to the timeline, not across timeline points"): an Agent help is asked after one
    // try, so it is drawn as a pointer to that try's dot instead of an arc over the whole gap.
    // 11-22 (user: "help 不是应该是一个箭头指向下面的 try 吗"): every Agent help is a pointer, never an arc. It points at the
    // try dot; a help asked right after an attempt's own execution points at that
    // Attempt circle, stopping at its top edge; with no matching try, at the attempt it came after (or Start).
    const helpTarget=r=>{
      if(!snapshot.agent)return null;
      const n=helpTryNumber(snapshot,r);
      if(n!=null&&model.tryX?.has(n))return {x:model.tryX.get(n),tipY:baseline-11};
      const t=n!=null?(snapshot.agent?.tries||[]).find(q=>q.number===n):null;
      const index=t?.submitted&&Number.isFinite(Number(t.attempt))?Number(t.attempt)-1:r.after;
      if(index>=0&&index<model.attempts.length)return {x:x(index),tipY:baseline-R-1};
      return {x:model.startX??model.left-160,tipY:baseline-7};
    };
    const helpTry=r=>helpTarget(r)?.x??null;
    const maxHumanSeconds=Math.max(1,...model.requests.filter(r=>r.responder==='human'||snapshot.agent&&(r.help.delivered||r.help.charged===true)).map(r=>r.seconds));
    // 11-21 (user: stems ran through the labels below them): helps that point at the same spot stack their labels;
    // only the lowest label draws the stem and arrow, so no line crosses another label.
    const lowestAt=new Map();model.requests.forEach(r=>{const px=snapshot.agent?helpTry(r):null;if(px!=null)lowestAt.set(px,Math.max(lowestAt.get(px)??-Infinity,r.top));});
    const groupLabel=(group,sel)=>{
      const paid=group.filter(q=>q.help.delivered||q.help.charged===true),secs=paid.reduce((t,q)=>t+(Number(q.seconds)||0),0);
      const nums=group.map(q=>q.number);
      const label=sel?`Help #${sel.number}`:`Help #${Math.min(...nums)}–#${Math.max(...nums)}`;
      const selPaid=sel&&(sel.help.delivered||sel.help.charged===true);const shown=`${label}${sel?(selPaid?` · ${helpMin(sel.seconds)}`:''):paid.length?` · ${helpMin(secs)}`:''} ▾`;
      return {shown,pill:Math.max(80,shown.length*6.6+22),paid,secs};
    };
    const singleLabel=r=>{
      const tag=`${r.kind==='demo'?'Example #':'Help #'}${r.number}`;
      const cost=snapshot.agent?((r.help.delivered||r.help.charged===true)?helpMin(r.seconds):'not delivered'):r.responder==='human'?helpMin(r.seconds):'1 credit';
      // 11-18 (user): Agent runs show the human time inside the Help label ("Help #1 · 420.1 s"), no bar below.
      const shown=snapshot.agent&&(r.help.delivered||r.help.charged===true)?`${tag} · ${cost}`:tag;
      return {tag,cost,shown,pill:Math.max(66,shown.length*6.6+18)};
    };
    // 11-22: a label sits over what it points at; labels on the same row that would overlap move apart (half each),
    // and the stem leans from inside the label down to its target.
    const labelX=new Map();
    if(snapshot.agent){
      const rowsAt=new Map();
      model.requests.forEach(r=>{
        const group=helpGroups.get(r.id);if(group&&group[0]!==r)return;
        const pxs=(group||[r]).map(helpTry).filter(v=>v!=null);if(!pxs.length)return;
        const w=group?groupLabel(group,group.find(q=>selected?.id===q.id)).pill:singleLabel(r).pill;
        rowsAt.set(r.top,[...(rowsAt.get(r.top)||[]),{id:r.id,w,x:(Math.min(...pxs)+Math.max(...pxs))/2}]);
      });
      rowsAt.forEach(list=>{
        list.sort((a,b)=>a.x-b.x);
        for(let pass=0;pass<12;pass++){let moved=false;for(let k=1;k<list.length;k++){const a=list[k-1],b=list[k],gap=a.x+a.w/2+8+b.w/2-b.x;if(gap>0.5){a.x-=gap/2;b.x+=gap/2;moved=true;}}if(!moved)break;}
        list.forEach(i=>labelX.set(i.id,i.x));
      });
    }
    // 11-28 (DIY hint): a help answered with a drawn hint gets a small square beside its label; it jumps the replay to the hint.
    const hintMark=(r,x0,apex)=>r.help?.hint?.anchor?`<g class="op-attn-hintmark" role="button" tabindex="0" data-hint-jump="${esc(r.number)}" aria-label="Hint for Help #${esc(r.number)} · ${esc(Chat02.momentText(r.help.hint.anchor))} · show it in the replay"><title>Hint · ${esc(Chat02.momentText(r.help.hint.anchor))}${(r.help.hint.marks||[]).length?` · ${r.help.hint.marks.length} marks`:''} · click to show it in the replay</title><rect x="${x0}" y="${apex-8}" width="16" height="16" rx="4"/><path d="M${x0+4} ${apex+4}l1.5-4.5 5-4 1.5 1.5-4 5z"/></g>`:'';
    const marks=model.requests.map(r=>{
      const group=helpGroups.get(r.id);
      if(group){
        if(group[0]!==r)return '';
        // 11-22: with one help of the group selected, only that help's stem is drawn.
        const sel=group.find(q=>selected?.id===q.id);
        const apex=r.top,tips=new Map((sel?[sel]:group).map(q=>helpTarget(q)).filter(Boolean).map(t=>[t.x,t.tipY]));
        const pxs=[...tips.keys()];
        const cxMid=labelX.get(r.id)??(pxs.length?(Math.min(...pxs)+Math.max(...pxs))/2:r.x);
        const {shown,pill}=groupLabel(group,sel);
        const person=group.some(q=>q.responder==='human');
        const rows=group.map(q=>{const n=helpTryNumber(snapshot,q);return {id:String(q.id),number:q.number,after:n,cost:(q.help.delivered||q.help.charged===true)?helpMin(q.seconds):'not delivered',who:q.state==='rejected'?'Refused':q.responder==='human'?'Person replied':q.responder==='human_assisted'?'Assisted reply':'Automatic advisor'};});
        const tip=`${group.length} help requests · click to list them`;
        const stems=pxs.map(px=>{const tipY=tips.get(px);return `<path class="op-attn-arc op-attn-pointer" d="M ${Math.max(cxMid-pill/2+10,Math.min(cxMid+pill/2-10,px))} ${apex+11} L ${px} ${tipY}"/><path class="op-attn-pointer-head" d="M ${px-4.5} ${tipY-6} L ${px} ${tipY} L ${px+4.5} ${tipY-6}"/>`;}).join('');
        return `<g class="op-attn-help op-attn-help-point op-attn-help-group ${person?'person':'automatic'}${sel?' selected':''}" role="button" tabindex="0" data-help-group='${esc(JSON.stringify(rows))}' aria-haspopup="listbox" aria-label="${esc(tip)}"><title>${esc(tip)}</title>${stems}<rect class="op-attn-help-label" x="${cxMid-pill/2}" y="${apex-11}" width="${pill}" height="22" rx="11"/><text x="${cxMid}" y="${apex+4}" text-anchor="middle">${esc(shown)}</text></g>`;
      }
      const x0=r.after<0?(snapshot.agent?(model.startX??model.left-160):x(-1))+6:x(r.after)+R, x1=r.after+1>=model.attempts.length?(model.ended?endX-58:x(model.attempts.length)-14):x(r.after+1)-R;
      const y0=baseline-5, apex=r.top, cx=2*r.x-(x0+x1)/2, cy=2*apex-y0;
      const {tag,cost,shown,pill}=singleLabel(r);
      const bar=r.responder==='human_assisted'?0:snapshot.agent?((r.help.delivered||r.help.charged===true)?Math.max(10,Math.round(48*r.seconds/maxHumanSeconds)):0):r.responder==='human'?Math.max(10,Math.round(48*r.seconds/maxHumanSeconds)):8;
      const who=snapshot.agent&&r.state==='rejected'?'Refused · not delivered':r.responder==='human'?'Person replied':r.responder==='human_assisted'?'Assisted reply':'Automatic advisor';
      const tip=`${tag} · ${kind[r.kind]||label(r.kind)} · ${who} · ${cost} · ${effect[r.effect][0].replace(/^[^A-Za-z]+/,'')}`;
      const target=helpTarget(r),px=target?.x??null;
      if(px!=null){
        // Label straight above the try (stacked helps keep their heights), a stem down to the dot, and a small arrowhead.
        const tipY=target.tipY,lx=labelX.get(r.id)??px,sx=Math.max(lx-pill/2+10,Math.min(lx+pill/2-10,px));
        const shape=lowestAt.get(px)===r.top?`<path class="op-attn-arc op-attn-pointer" d="M ${sx} ${apex+11} L ${px} ${tipY}"/><path class="op-attn-pointer-head" d="M ${px-4.5} ${tipY-6} L ${px} ${tipY} L ${px+4.5} ${tipY-6}"/>`:'';
        return `<g class="op-attn-help op-attn-help-point ${r.responder==='human'?'person':'automatic'}${r.dashed?' dashed':''}${!r.help.delivered?' op-agent-refused':''}${!attentionFilterMatches(r,filter)?' dim':''}${selected?.id===r.id?' selected':''}" role="button" tabindex="0" data-attn-help="${esc(r.id)}" aria-label="${esc(tip)}"><title>${esc(tip)}</title>${shape}<rect class="op-attn-help-label" x="${lx-pill/2}" y="${apex-11}" width="${pill}" height="22" rx="11"/><text x="${lx}" y="${apex+4}" text-anchor="middle">${esc(shown)}</text>${hintMark(r,lx+pill/2+4,apex)}</g>`;
      }
      return `<g class="op-attn-help ${r.responder==='human'?'person':'automatic'}${r.dashed?' dashed':''}${snapshot.agent&&!r.help.delivered?' op-agent-refused':''}${!attentionFilterMatches(r,filter)?' dim':''}${selected?.id===r.id?' selected':''}" role="button" tabindex="0" data-attn-help="${esc(r.id)}" aria-label="${esc(tip)}"><title>${esc(tip)}</title><path class="op-attn-arc" d="M ${x0} ${y0} Q ${cx} ${cy} ${x1} ${y0}"/><rect class="op-attn-help-label" x="${r.x-pill/2}" y="${apex-11}" width="${pill}" height="22" rx="11"/><text x="${r.x}" y="${apex+4}" text-anchor="middle">${esc(shown)}</text>${hintMark(r,r.x+pill/2+4,apex)}${snapshot.agent?'':`<rect class="op-attn-cost" x="${r.x-13}" y="${baseline+costBottom-bar}" width="26" height="${bar}" rx="4"/><text class="op-attn-cost-label" x="${r.x}" y="${baseline+costBottom+16}" text-anchor="middle">${esc(cost)}</text>`}</g>`;
    }).join('');
    // 11-22 (user, option A "半绿"): own scene passed but an extra scene failed is a half-green node with k/3, the same for
    // every such attempt; the run's first success only adds a small mark. 3/3 stays a green ✓, own scene failed a red ✕.
    model.attempts.forEach(a=>{
      if(!snapshot.agent)return;
      const v=(snapshot.dev_session?.versions||[]).find(x=>x.version===a.index+1),c=v?.cross_seed||v?.agent?.cross_seed;
      if(v?.scenes_total===3){const k=Number(v.scenes_passed)||0;a.state=k===3?'solved':k>0?'partial':'failed';a.passed=k;a.total=3;return;}
      if(a.state==='solved'&&c?.state==='failed'){a.state='partial';a.passed=1+(Number(c.passed)||0);a.total=1+(Number(c.extra)||0);}
    });
    const attemptWord=a=>`Submission ${a.index+1}${a.state==='partial'?` · passed ${a.passed} of ${a.total} scenes`:a.state==='solved'?' · solved':a.state==='failed'?' · not solved':''}${a.first&&a.state!=='future'?' · first time the run counted as solved':''}`;
    const firstMark=a=>a.first&&(a.state==='partial'||a.state==='solved'&&(snapshot.dev_session?.versions||[]).some(v=>v.scenes_total===3))?`<g class="op-attn-first" aria-hidden="true"><rect x="${x(a.index)+R*.72-7}" y="${baseline-R*.72-7}" width="14" height="14" rx="7"/><text class="op-attn-first-star" x="${x(a.index)+R*.72}" y="${baseline-R*.72+3.5}" text-anchor="middle">★</text></g>`:'';
    // 11-25 (user): a partial submission fills the share of scenes it passed (1 of 3: a third, 2 of 3: two thirds), a slice clockwise from the top; was always half.
    const halfFill=a=>{
      if(a.state!=='partial')return '';
      const f=Math.min(.999,Math.max(.001,(Number(a.passed)||0)/(Number(a.total)||2)||.5)),t=2*Math.PI*f,cx=x(a.index),ex=cx+R*Math.sin(t),ey=baseline-R*Math.cos(t);
      return `<path class="op-attn-half" d="M ${cx} ${baseline} L ${cx} ${baseline-R} A ${R} ${R} 0 ${f>.5?1:0} 1 ${ex.toFixed(2)} ${ey.toFixed(2)} Z"/>`;
    };
    // 11-24 (owner): an attempt is solid only while it is the selected one; one with no record (no id: the run died before its
    // version was saved) is selected by its number ("n:2"), so clicking it turns it solid like any other.
    const selKey=a=>a.id||`n:${a.index+1}`;
    const circles=model.attempts.map(a=>`<g class="op-attn-attempt ${a.state}${snapshot.agent&&stored(`attention.flow-attempt:${runId}`)===selKey(a)&&!selected&&!stored(`attention.try:${runId}`)&&!stored(`attention.flow-try:${runId}`)?' selected':''}" data-attn-attempt="${a.index+1}" data-attn-sel="${esc(selKey(a))}"${a.id?` data-attn-watch="${esc(a.id)}" role="button" tabindex="0" aria-label="Watch ${esc(attemptWord(a))}"`:''}>${a.id?`<title>Watch ${esc(attemptWord(a))}</title>`:''}<circle cx="${x(a.index)}" cy="${baseline}" r="${R}"/>${halfFill(a)}${firstMark(a)}<text x="${x(a.index)}" y="${baseline+7}" text-anchor="middle">${a.state==='solved'?'✓':a.state==='failed'?'✕':a.state==='running'?'●':''}</text>${snapshot.agent?`<text class="op-attn-attempt-name" x="${x(a.index)}" y="${baseline+42}" text-anchor="middle">Submission ${a.index+1}<tspan class="op-agent-reason ${a.state}">${esc(flowShort(snapshot,a.index+1))?' · '+esc(flowShort(snapshot,a.index+1)):''}</tspan></text>`:`<text class="op-attn-attempt-name" x="${x(a.index)}" y="${baseline+44}" text-anchor="middle">Submission ${a.index+1}</text>`}</g>`).join('');
    // 11-18 (b1 test): with no help request there is nothing above the circles or in the cost row, so the drawing is cropped to the circles and their names.
    const cropped=!model.requests.length&&model.attempts.length>0,vy=cropped?Math.max(0,baseline-R-10):0,vh=cropped?baseline+(snapshot.agent?68:54)-vy:height;
    const strip=model.attempts.length?`<div class="op-attn-scroll" tabindex="0" aria-label="Submissions and help requests; scroll for more"><svg viewBox="0 ${vy} ${model.width} ${vh}" style="--nw:${model.width}px;${snapshot.agent?`width:${model.width}px;height:${vh}px;min-width:${model.width}px`:`width:100%;min-width:${model.natural}px;max-width:${model.width}px`}" preserveAspectRatio="xMinYMin meet" role="group" aria-label="Submissions and help requests in order">${start}${lines}${endMark}${extra}${marks}${activity}${circles}${snapshot.agent?flowTimeMarks(snapshot,model,x,baseline+60):''}</svg></div>`:'<p class="op-attn-empty">Submissions will appear here when the run starts.</p>';
    const next=selected&&g.attempts.find(a=>a.index===selected.nextIndex);
    const number=selected?g.rows.indexOf(selected)+1:0;
    const whoTitle=selected?(snapshot.agent&&selected.state==='rejected'?'Refused · not delivered':selected.effect==='no_reply'?'No reply given':selected.state==='pending'?'Waiting for a '+(selected.responder==='human'?'person':'automatic advisor'):selected.responder==='human'?'Person':selected.responder==='human_assisted'?'Assisted (not a person)':'Automatic advisor'):'';
    const position=selected?g.rows.indexOf(selected):-1;
    const effectCls=selected?effect[selected.effect][1]:'';
    const costMain=selected?(snapshot.agent?(selected.help.delivered?helpMin(selected.seconds):'Not charged'):selected.responder==='human'?helpMin(selected.seconds):'1 credit'):'';
    const costNote=selected?(snapshot.agent?(selected.responder==='human_assisted'?'Assisted reply · no human attention':selected.help.cost_corrected?`corrected; recorded ${helpMin(selected.help.recorded_hint_human_seconds)}`:selected.help.delivered?'Recorded human attention':'Refused · not delivered'):selected.responder==='human'?'of human time · 1 credit':'no human time'):'';
    const detail=snapshot.agent?agentTimelineDetail(snapshot,selected):selected?`<div class="op-attn-detail-head"><h5><span class="op-attn-detail-num">${selected.kind==='demo'?'Example #'+number:'Help #'+number}</span><span class="op-attn-detail-who">${esc(whoTitle)}${selected.kind!=='demo'&&selected.kind!=='advisor'?' · '+esc(kind[selected.kind]||label(selected.kind)):''}</span></h5><div class="op-attn-detail-nav"><button type="button" class="op-attn-round" data-attn-step="-1" aria-label="Previous help request"${position<=0?' disabled':''}>‹</button><span class="op-attn-count">${position+1} / ${g.rows.length}</span><button type="button" class="op-attn-round" data-attn-step="1" aria-label="Next help request"${position>=g.rows.length-1?' disabled':''}>›</button><button type="button" class="op-attn-round" data-attn-close aria-label="Close details">×</button></div></div><div class="op-attn-tiles"><div class="op-attn-tile"><span>Why it was asked</span><b>${esc(selected.reason?label(selected.reason):'No reason recorded')}</b></div><div class="op-attn-tile"><span>Cost</span><b>${esc(costMain)}</b><small>${esc(costNote)}</small></div><div class="op-attn-tile effect ${effectCls}"><span>Effect</span><b>${effect[selected.effect][0]}</b></div><div class="op-attn-tile"><span>Replay</span>${next?`<a href="#" class="op-attn-watch" data-history-select="${esc(next.attempt_id)}">Watch Submission ${next.index+1}</a>`:'<b class="op-attn-detail-note">Not started yet</b>'}</div></div>`:'<p>Click a help request to see why it was asked, what it cost and whether the next submission improved.</p>';
    const helpLeft=snapshot.agent?.limits?.help!=null?Math.max(0,snapshot.agent.limits.help-(snapshot.agent.counts?.help??g.requests)):null;
    const kpis=[['all','progress',String(g.requests),`Help requests${g.assistedRows?' · '+g.assistedRows+' assisted':''}${helpLeft!=null?` · ${helpLeft} left`:''}`,''],['human','spent',time,snapshot.agent?`Advisor time · AI ${g.aiSeconds?helpMin(g.aiSeconds):'0 min'} · human ${g.personSeconds?helpMin(g.personSeconds):'0 min'}`:'Human attention',snapshot.agent?'Recorded attention estimates; assisted replies are counted separately. '+corrections:'Time from a help request to a person\'s reply. Automatic-advisor replies count as credits, not human time.'],['paid','hit',hit,'Help that paid off',''],['rate','rate',rate,'Attention per solve',`${rateNote}. Human attention ÷ tasks solved; pass/fail only, no partial credit.`]].filter(([key])=>!(key==='rate'&&rate==='—')).map(([key,hook,value,name,note])=>`<button type="button" class="op-attn-filter" data-attn-filter="${key}" data-kpi="${hook}" aria-pressed="${filter===key}"${note?` title="${esc(note)}"`:''}><b>${esc(value)}</b><span>${name}</span></button>`).join('');
    // 10-30: the legend lists only marks this run shows; ✓/✕ attempts and the labelled cost bars explain themselves.
    const legend=[model.requests.some(r=>r.responder==='advisor')?'<span><i class="automatic"></i>Automatic advisor</span>':'',
      model.requests.some(r=>r.responder==='human')?'<span><i class="person"></i>Person replied</span>':'',
      model.requests.some(r=>r.responder==='human_assisted')?'<span>Assisted (not a person)</span>':'',
      snapshot.agent?agentTrialLegend(agentFlowOf(snapshot).attempts.concat([agentFlowOf(snapshot).current]).flatMap(p=>p.tries).map(t=>({color:t.ok?'grey':'red'}))):''].join('');
    const frontier=attentionFrontier(snapshot);
    const head=g.attemptsRun?`${g.solved?'1':'0'} of ${g.maximum||g.attemptsRun} submissions solved`:'No submissions yet';
    const sub=[state==='unsolved'?'not solved':state==='running'?'in progress':'',requestSummary,humanSummary,creditSummary].filter(Boolean).join(' · ');
    const progressLine=!g.attemptsRun?'No submissions yet':g.solved?`on submission ${g.solved.index+1} of ${g.maximum||g.attemptsRun}`:`${g.attemptsRun} of ${g.maximum||g.attemptsRun} submission${(g.maximum||g.attemptsRun)===1?'':'s'} used${state==='running'?' so far':''}`;
    // 11-18 (user): the cards and the attempt strip always show, even with no help (an empty 02 read as missing data).
    return `<div class="op-attention" data-attention-efficiency data-attention-state="${state}" aria-label="Attention efficiency"><div class="op-attn-head" title="${esc(head+' · '+sub)}"><h4>Attention efficiency</h4><span class="op-attn-outcome ${state}">${state==='solved'?'Solved':state==='running'?'In progress':'Not solved'}</span><span class="op-attn-progress">${esc(progressLine)}</span><span class="op-attn-sr">${esc(head+' · '+sub)}</span></div><div class="op-attn-filters" role="group" aria-label="Highlight help requests">${kpis}</div>${strip}<div class="op-attn-detail" data-attn-detail aria-live="polite">${detail}</div>${frontier?`<details class="op-attn-compare" data-persist-detail="attention-compare:${esc(runId)}"><summary>Compare with other strategies</summary>${frontier}</details>`:''}</div>`;
  }
  // 11-25 (owner): a replay that was picked stays up and keeps looping; only the person's own "Back to live" click returns to
  // live. (The 11-21 idle timer that pressed Back to live after 15 s is gone.)
  // Width the b1 flow row has on screen (0 = not measured / not that layout); re-render when it changes.
  let attnFitWidth=0;
  // 11-21 (user): a quick drag of a panel edge left the flow at its old width — the redraw went through refresh(),
  // which waits behind a slow in-flight poll. Redraw just the flow, from the snapshot on screen, once the width settles.
  let attnFitTimer=0;
  // 11-24: a layout loop (the flow's width changes the layout that changes the flow's width) must not redraw forever: more than 8 refits
  // inside 3 s stops them for 5 s and says so in the console, so the page stays responsive instead of freezing.
  const attnRefits=[];let attnRefitPausedUntil=0;
  const attnRefit=()=>{
    const now=Date.now();
    if(now<attnRefitPausedUntil)return;
    while(attnRefits.length&&now-attnRefits[0]>3000)attnRefits.shift();
    if(attnRefits.length>=8){attnRefitPausedUntil=now+5000;attnRefits.length=0;console.error('[attention] render failed','flow refit loop: paused for 5 s');return;}
    const box=view.querySelector('[data-b1] .op-attn-scroll');const w=box?Math.floor(box.clientWidth-16):0;
    if(Math.abs(w-attnFitWidth)<=12)return;attnRefits.push(now);attnFitWidth=w;
    const panel=view.querySelector('[data-attention-efficiency]'),snap=currentSnapshot;
    if(!panel||!snap?.agent){lastRendered='';refresh();return;}
    const scroll=panel.querySelector('.op-attn-scroll')?.scrollLeft||0;
    panel.outerHTML=attentionEfficiency(snap);
    const strip=view.querySelector('[data-attention-efficiency] .op-attn-scroll');if(strip)strip.scrollLeft=scroll;
    bindAttentionEfficiency(snap);};
  new ResizeObserver(()=>{clearTimeout(attnFitTimer);attnFitTimer=setTimeout(attnRefit,60);}).observe(view);
  function layoutAgentGaps(snapshot,model) {
    const n=model.attempts.length,margin=48,helps=new Map(),gaps=[];
    model.requests.forEach(r=>helps.set(r.after+1,(helps.get(r.after+1)||0)+1));
    const flow=agentFlowOf(snapshot);
    for(let i=0;i<=n;i++){
      // One dot per scene, and a capsule (padding and gap) around each multi-scene Try: the gap has to fit them.
      const part=i<n?flowPartFor(flow,i):null;
      const t=part?part.tries.length+Math.ceil(part.requests.filter(r=>r.scenes.length>1).length*1.2):0;
      gaps.push({tries:t,width:Math.max(i===0?100:110,64+t*20,(helps.get(i)||0)*92+48)});  // 11-23 (user): keep full-size circles side by side for every try
    }
    // 11-22 (user): captions under the circles must not overlap ("Attempt 10 · solved here · 1/3" ran into Attempt 11).
    // A gap is at least half of each neighbouring caption plus a margin; widths are estimated from the text length.
    {const caption=k=>{const why=snapshot.agent?flowShort(snapshot,k+1):'';return String(`Submission ${k+1}`).length*6.4+(why?(3+why.length)*6.6:0);};
     for(let i=0;i<n;i++){const need=i===0?caption(0)/2+36:(caption(i-1)+caption(i))/2+18;if(gaps[i].width<need)gaps[i].width=need;}
     if(model.after&&n){const need=caption(n-1)/2+caption(n)/2+18;if(gaps[n].width<need)gaps[n].width=need;}}
    // 11-18 (user, b1 proportions): in the one-screen layout the flow fills the row's width; the spare room is shared
    // equally by the gaps, so circles, dots and text keep their size.
    {const endW=model.ended?(helps.has(n)?gaps[n].width:130)+58:0,natural=gaps.slice(0,n).reduce((t,g)=>t+g.width,0)+(model.after?gaps[n].width:0)+endW+2*margin;
     if(attnFitWidth>natural+20){const share=(attnFitWidth-natural)/(n+(model.after||model.ended?1:0)||1);gaps.forEach((g,i)=>{if(i<n||model.after||model.ended)g.width+=share;});}}
    const startX=margin,xs=[];let at=startX;
    for(let i=0;i<n;i++){at+=gaps[i].width;xs.push(at);}
    const last=xs.at(-1)??startX,endsWithHelp=helps.has(n);
    if(model.after)xs.push(last+gaps[n].width);
    const endX=model.ended?(endsWithHelp?last+gaps[n].width:last+130):null;
    model.startX=startX;model.xs=xs;model.gaps=gaps;model.left=xs[0]??startX;model.endX=endX;
    model.width=model.natural=Math.round((model.ended?endX+58:xs.at(-1)??last)+margin);
    model.requests.forEach(r=>{
      const a=r.after<0?startX:xs[r.after],b=r.after+1<n?xs[r.after+1]:model.ended?endX:(xs[n]??last+gaps[n].width);
      const offset=r.x-r.mid,mid=(a+b)/2;r.mid=mid;r.x=mid+offset;
    });
  }
  function bindAttentionEfficiency(snapshot) {
    const runId=snapshot.run.run_id;
    const bind=()=>{
      const panel=view.querySelector('[data-attention-efficiency]');if(!panel)return;
      const redraw=(attribute,value)=>{
        const scroll=panel.querySelector('.op-attn-scroll')?.scrollLeft||0;
        const key=attribute==='data-attn-filter'?'attention.efficiency.filter:':'attention.efficiency.help:';
        stored(key+runId,value);if(attribute==='data-attn-help'){stored(`attention.flow-attempt:${runId}`,null);stored(`attention.flow-try:${runId}`,null);}
        panel.outerHTML=attentionEfficiency(snapshot);
        const updated=view.querySelector('[data-attention-efficiency]');
        if(updated.querySelector('.op-attn-scroll'))updated.querySelector('.op-attn-scroll').scrollLeft=scroll;
        [...updated.querySelectorAll(`[${attribute}]`)].find(e=>e.getAttribute(attribute)===value)?.focus({preventScroll:true});
        bind();
      };
      panel.querySelectorAll('[data-attn-filter]').forEach(button=>button.addEventListener('click',()=>redraw('data-attn-filter',button.dataset.attnFilter)));
      panel.querySelectorAll('[data-attn-help]').forEach(mark=>{
        mark.addEventListener('click',()=>redraw('data-attn-help',mark.dataset.attnHelp));
        mark.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();mark.dispatchEvent(new MouseEvent('click',{bubbles:true}));}});
      });
      panel.querySelectorAll('[data-attn-step]').forEach(button=>button.addEventListener('click',()=>{
        const rows=attentionLedger(snapshot).rows,current=rows.findIndex(r=>String(r.id)===stored(`attention.efficiency.help:${runId}`));
        const target=rows[Math.max(0,Math.min(rows.length-1,current+Number(button.dataset.attnStep)))];
        if(target)redraw('data-attn-help',String(target.id));
      }));
      panel.querySelector('[data-attn-close]')?.addEventListener('click',()=>{stored(`attention.efficiency.help:${runId}`,null);panel.outerHTML=attentionEfficiency(snapshot);bind();});
      panel.querySelectorAll('[data-attn-watch]').forEach(circle=>{
        const watch=()=>{stored(`attention.flow-attempt:${runId}`,circle.dataset.attnWatch);stored(`attention.flow-try:${runId}`,null);selectAgentAttempt(snapshot,circle.dataset.attnWatch);stored(`attention.history:${runId}`,circle.dataset.attnWatch);render(currentSnapshot);view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});};
        circle.addEventListener('click',watch);
        circle.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();watch();}});
      });
      panel.querySelector('[data-history-select]')?.addEventListener('click',event=>{
        event.preventDefault();
        stored(`attention.history:${runId}`,event.currentTarget.dataset.historySelect);
        render(currentSnapshot);
        view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
      });
    };
    bind();
  }

  function resourceDetails(snapshot = null) {
    const title = '<div class="panel-title"><h3>Resources</h3><span>Run usage / total budget</span></div>';
    if (snapshot?.dev_session) {
      const fields = [['executions','Executions',''],['model_calls','Model calls',''],['tokens','Tokens',''],['sdk_calls','SDK calls',''],['execution_seconds','Execution time','s'],['wall_seconds',snapshot.dev_v2?'Goal wall time':'Session time','s']];
      return `${DEBUG_VIEW ? `<section class="panel ab-resource-details" data-resource-details data-resources-run="${esc(snapshot.run.run_id)}" aria-label="Resources">${title}<div class="budgets" aria-label="Resource budget">${(snapshot.dev_v2?[['help_count','Help requests',''],...(snapshot.dev_eval_enabled?[['eval_calls','Reviews requested','']]:[]),...fields]:fields).map(([key,name,unit])=>`<div data-dev-budget-key="${key}" data-limit-reached="${snapshot.dev_session.state==='budget_exhausted'&&devEndSummary(snapshot.dev_session).key===key}">${budgetCard(name,snapshot.resources[key],unit)}</div>`).join('')}</div>${snapshot.dev_v2?devV2LedgerDetails(snapshot):''}</section>` : operatorResources(snapshot)}`;
    }
    if (!snapshot && !DEBUG_VIEW) return `<section class="panel ab-resource-details" data-resource-details>${operatorHeading('05','RESOURCES','')}<p>Choose a run to see its resources.</p></section>`;
    if (!snapshot) return `<section class="panel ab-resource-details" data-resource-details aria-label="Resources">${title}<p class="minor">Resource usage and remaining budgets appear after run registration.</p></section>`;
    return `${DEBUG_VIEW ? `<section class="panel ab-resource-details" data-resource-details data-resources-run="${esc(snapshot.run.run_id)}" aria-label="Resources">${title}<div class="budgets" aria-label="Resource budget">${budgetCard('Assistance credits',snapshot.resources.assistance,'',true)}${budgetCard('Execution time',snapshot.resources.execution_seconds,'s')}${budgetCard('Tokens',snapshot.resources.tokens,'')}${budgetCard('GPU time',snapshot.resources.gpu_seconds,'s')}</div>${budgetHistory(snapshot)}</section>` : snapshot ? operatorResources(snapshot) : `<section class="panel ab-resource-details" data-resource-details>${operatorHeading("05","RESOURCES","How much budget is left?")}<p>Choose a run to see its resources.</p></section>`}`;
  }
  function secondaryPanel(snapshot) {
    const agentRecords = snapshot ? `<section class="panel" data-agent-debug><h3>Agent records</h3><dl class="ab-settings-list"><dt>Developer record</dt><dd><code>${esc(snapshot.run.developer_model || 'Not recorded')}</code></dd><dt>Evaluator record</dt><dd><code>${esc(snapshot.run.evaluator_model || 'Not recorded')}</code></dd><dt>Diagnostic model</dt><dd><code>${esc(snapshot.eval?.model || 'Not recorded')}</code></dd></dl></section>` : '';
    return `<aside class="ab-secondary" aria-label="Developer tools"><details data-secondary="debug" data-persist-detail="debug"><summary>Developer debug</summary>${agentRecords}${snapshot ? `<section class="panel"><h3>Agent work & scheduling</h3><div class="work-list">${(orchestrator?.agents || []).map(agent=>`<button class="work-card" type="button" data-dag-skill="${esc(agent.skill)}"><strong>${esc(agent.skill)}</strong><p>${esc(agent.agent_id)} · ${esc(agent.model)} · ${esc(agent.status)}</p></button>`).join('')}${(snapshot.work_items || []).map(item=>`<div class="work-card"><strong>${esc(label(item.resource))} · ${esc(item.state)}</strong><p>Requires ${esc(number(item.required))}, remaining ${esc(number(item.remaining))} · ${esc(item.reason)}</p></div>`).join('') || '<p>No active work records.</p>'}</div></section>` : ''}${dagPanel()}${sessionPanel()}<p class="minor">The live projection reads the persisted SQLite AttentionStore. Requests, budgets, executions and traces survive restarts.</p></details></aside>`;
  }
  // 11-10 run page: three parts instead of five. 01 Replay, 02 Progress & help (old status + help),
  // 03 Setup & resources (old setup + resources). The old sections stay inside, untitled, so their
  // selectors and handlers keep working. A pending reply goes to the top of 02.
  // 11-18 (user, ui改动): the Memory page is gone. Notes this run produced are confirmed for reuse here, in 02.
  // Same data and endpoint as the old Memory page: /api/dev-v2/automatic-checks .reuse, POST /api/dev-memories/<id>/level.
  let reuseCache={at:0,notes:null,loading:false};
  function loadReuse(){
    if(root.dataset.guest==='1')return;  // a visitor cannot confirm notes; the endpoint answers 401
    if(reuseCache.loading||Date.now()-reuseCache.at<30000)return;
    reuseCache.loading=true;
    fetch('/api/dev-v2/automatic-checks',{cache:'no-store',credentials:'same-origin'}).then(r=>r.ok?r.json():Promise.reject(Error('HTTP '+r.status)))
      .then(v=>{const before=JSON.stringify(reuseCache.notes);reuseCache={at:Date.now(),notes:v.reuse?.notes||[],error:null,loading:false};if(JSON.stringify(reuseCache.notes)!==before&&currentSnapshot)render(currentSnapshot)})
      .catch(e=>{reuseCache={at:Date.now(),notes:reuseCache.notes,error:e.message,loading:false}});
  }
  const REUSE_LEVELS=[['same_task','Same task only'],['same_skill','Same skill'],['general','General']];
  function reuseConfirm(snapshot){
    const exp=snapshot?.dev_v2?.experiment_id;if(!exp)return '';
    loadReuse();
    // Only notes still waiting for a decision (11-18 user: confirmed ones need no space here).
    const notes=(reuseCache.notes||[]).filter(n=>n.original?.source_run===exp&&!(n.generalized?.level&&n.generalized.level!=='pending'));
    const error=reuseCache.error?`<p class="op-memory-error" role="alert">Could not load notes to confirm: ${esc(reuseCache.error)}</p>`:'';
    if(!notes.length)return error;
    const canOperate=root.dataset.remote!=='1'&&snapshot.lobby?.mine!==false;
    let actor='';try{actor=localStorage.getItem('attention.memory.actor')||''}catch(_){}
    const rows=notes.map(({original:o,generalized:g})=>{
      const current=g?.level&&g.level!=='pending'?g.level:'';
      const buttons=g&&canOperate?`<div class="op-reuse-actions">${REUSE_LEVELS.map(([lv,text])=>`<button type="button" data-reuse-level="${lv}" aria-pressed="${current===lv}">${text}</button>`).join('')}</div>`:'';
      return `<details class="op-reuse" data-reuse-id="${esc(o.memory_id)}" data-persist-detail="reuse:${esc(o.memory_id)}"><summary><b>${esc(g?.title||o.title)}</b><span>${current?esc(REUSE_LEVELS.find(r=>r[0]===current)?.[1]||current):'Waiting for you'}</span></summary>
        <div class="op-reuse-pair"><article><h5>From this run</h5><p>${esc(o.guidance)}</p></article><article><h5>For reuse</h5><p>${esc(g?.guidance||'Generalization unavailable. The importer will retry failed model calls.')}</p></article></div>
        ${buttons}<small data-reuse-status role="status"></small></details>`;
    }).join('');
    const waiting=notes.filter(n=>!(n.generalized?.level&&n.generalized.level!=='pending')).length;
    return `<div class="op-reuse-box" data-reuse-box><p><strong>Notes from this run · ${waiting?`${waiting} waiting for you`:'all confirmed'}</strong> <span class="minor">Choose how widely each note may be reused.</span></p>${canOperate?`<label class="op-reuse-actor">Your name <input data-reuse-actor maxlength="200" value="${esc(actor)}"></label>`:''}${rows}${error}</div>`;
  }
  // 11-18 (user, ui改动 02): a try on the 02 chart shows its own card below the chart (what happened, why it stopped);
  // "Watch this try" in that card opens it in 01 Replay through the same entry as the "N tries ▾" list.
  function openTryRecording(id){
    const option=[...view.querySelectorAll('.op-tries-list [data-history-select]')].find(b=>b.dataset.historySelect===id);
    if(!option)return false;
    option.click();
    view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start',behavior:'smooth'});
    return true;
  }
  // After a jump, the replay re-renders: bring 01 into view and start the new video from the beginning.
  function chatPlaySoon(){
    let tries=0;const go=()=>{const viewer=view.querySelector('[data-execution-viewer]'),video=viewer?.querySelector('video[data-history-replay]');
      if(!video){if(++tries<20)setTimeout(go,100);return;}
      requestAnimationFrame(()=>{const bar=parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sh-bar'))||68;window.scrollTo({top:window.scrollY+viewer.getBoundingClientRect().top-bar-12,behavior:'auto'});});
      const start=()=>{try{video.currentTime=0;}catch(_){}video.play?.().catch(()=>{});};
      if(video.readyState>=1)start();else video.addEventListener('loadedmetadata',start,{once:true});};
    setTimeout(go,120);
  }
  // Selects a try: its dot on the timeline is marked and its card opens (a try with no recording still shows its card).
  // toggle: a second click on the same try closes it (the timeline dot); a chip in the conversation only ever selects.
  function pickTryNumber(number,{toggle=true}={}){
    const runId=currentSnapshot?.run?.run_id,n=String(number??'');if(!runId||!n)return;
    const same=toggle&&stored(`attention.try:${runId}`)===n;
    stored(`attention.flow-attempt:${runId}`,null);stored(`attention.flow-try:${runId}`,same?null:n);
    stored(`attention.try:${runId}`,same?null:n);
    stored(`attention.efficiency.help:${runId}`,null);
    render(currentSnapshot);
  }
  function pickTry(mark){pickTryNumber(mark?.dataset.tryNumber);}
  // 11-26 (user: entering a run, it was unclear which submission or practice was shown): a finished run opens on its
  // latest circle, once per run per tab and only when nothing is picked yet. A run still going keeps opening on its live view.
  const autoPicked=new Set();
  function pickLatestOnEntry(snapshot){
    const runId=snapshot.run.run_id;if(autoPicked.has(runId))return;
    let ledger;try{ledger=attentionLedger(snapshot);}catch(_){return;}
    if(!ledger.terminal)return;  // an agent run's own status can stay 'prepared' after it ends; the strip's ended flag is the one to trust
    if(['flow-attempt','flow-try','try','efficiency.help','history'].some(k=>stored(`attention.${k}:${runId}`))){autoPicked.add(runId);return;}
    // An ended run's strip ends at its last submission (practices after it are not drawn), so that is the latest circle.
    // The first renders can come before the run's record has loaded: keep looking until there is something to pick.
    const attempts=attentionStripModel(ledger).attempts,a=attempts[attempts.length-1];  // an ended run draws no upcoming circle
    if(!a)return;
    // 11-26 (user): open on something that plays. The last submission when it has a video; otherwise the latest
    // practice with one; otherwise an earlier submission with one; only then the last circle as it is.
    const filmed=id=>Object.values(snapshot.traces||{}).some(t=>t?.attempt_id===id&&(t.evidence||[]).some(e=>/^video\//.test(String(e?.mime_type||''))));
    const pick=sub=>{autoPicked.add(runId);stored(`attention.flow-attempt:${runId}`,sub.id||`n:${sub.index+1}`);if(sub.id)selectAgentAttempt(snapshot,sub.id);};
    if(a.id&&filmed(a.id))return pick(a);
    const tries=(snapshot.try_attempts||[]).filter(t=>t.try_number!=null&&filmed(t.attempt_id));
    if(tries.length){
      const last=tries.reduce((x,y)=>Number(y.try_number)>Number(x.try_number)?y:x),n=String(last.try_number);
      autoPicked.add(runId);stored(`attention.flow-attempt:${runId}`,null);stored(`attention.flow-try:${runId}`,n);stored(`attention.try:${runId}`,n);
      selectAgentAttempt(snapshot,last.attempt_id);  // the replay panel shows this practice's video
      return;
    }
    const earlier=[...attempts].reverse().find(x=>x.id&&filmed(x.id));
    if(earlier)return pick(earlier);
    if(!Array.isArray(snapshot.try_attempts))return;  // practices not loaded yet: look again on the next render
    pick(a);
  }
  view.addEventListener('click',e=>{
    const watch=e.target.closest?.('[data-try-watch]');if(watch){e.preventDefault();openTryRecording(watch.dataset.tryWatch);return;}
    const close=e.target.closest?.('[data-try-close]');if(close){stored(`attention.try:${currentSnapshot?.run?.run_id}`,null);render(currentSnapshot);return;}
    const mark=e.target.closest?.('.op-try-link');if(mark){e.preventDefault();e.stopPropagation();pickTry(mark);return;}
    // choosing an attempt or a help request replaces the try card
    if(e.target.closest?.('[data-attn-watch],[data-attn-help]')&&currentSnapshot)stored(`attention.try:${currentSnapshot.run.run_id}`,null);
  },true);
  view.addEventListener('keydown',e=>{if(e.key!=='Enter'&&e.key!==' ')return;const mark=e.target.closest?.('.op-try-link');if(mark){e.preventDefault();pickTry(mark);}});
  // 11-20 (user): no Dock-style magnification on the flow chart; hover only darkens the outline.
  const reuseOpenedAt=new Map();  // survives re-renders; the server wants proof the note was opened before it is confirmed
  view.addEventListener('toggle',e=>{const d=e.target;if(d.matches?.('details[data-reuse-id]')&&d.open&&!reuseOpenedAt.has(d.dataset.reuseId))reuseOpenedAt.set(d.dataset.reuseId,Date.now()/1000)},true);
  view.addEventListener('click',async e=>{
    const button=e.target.closest('[data-reuse-level]');if(!button)return;
    const row=button.closest('details[data-reuse-id]'),status=row.querySelector('[data-reuse-status]');
    const actor=(view.querySelector('[data-reuse-actor]')?.value||'').trim();
    if(!actor){status.textContent='Type your name first.';return}
    const openedAt=Number(reuseOpenedAt.get(row.dataset.reuseId));if(!Number.isFinite(openedAt)){status.textContent='Open the note before confirming.';return}
    row.querySelectorAll('button').forEach(b=>b.disabled=true);status.textContent='Saving…';
    try{
      const r=await fetch(`/api/dev-memories/${encodeURIComponent(row.dataset.reuseId)}/level`,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-Attention-Token':root.dataset.controlToken||''},body:JSON.stringify({level:button.dataset.reuseLevel,actor,opened_at:openedAt,edit:null})});
      const result=await r.json().catch(()=>({}));if(!r.ok)throw Error(result.error||`HTTP ${r.status}`);
      try{localStorage.setItem('attention.memory.actor',actor)}catch(_){}
      const hit=reuseCache.notes?.find(n=>n.original.memory_id===row.dataset.reuseId);if(hit&&result.memory?.generalized)hit.generalized=result.memory.generalized;
      row.querySelectorAll('[data-reuse-level]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
      status.textContent='Saved.';reuseCache.at=0;
    }catch(err){status.textContent='Not saved: '+err.message}
    finally{row.querySelectorAll('button').forEach(b=>b.disabled=false)}
  });
  function agentMemoryUse(snapshot) {
    if(!snapshot?.agent)return '';
    const versions=snapshot.agent.memory_use||[];
    const notes=versions.flatMap(v=>(v.notes||[]).map(n=>({...n,version:v.version})));
    const used=notes.filter(n=>n.referenced==='explicit').length;
    const considered=notes.filter(n=>n.considered_not_used).length;
    const errors=versions.flatMap(v=>(v.errors||[]).map(e=>`<p class="op-memory-error" role="alert">Memory analysis error · v${esc(v.version)}: ${esc(e.error)}</p>`));
    const rows=notes.map(n=>{
      const explicit=n.referenced==='explicit';
      const evidence=[...(n.evidence||[]),...(n.considered_not_used_evidence||[])].map(e=>`<li><code>${esc(e.file)}${e.line!=null?':'+esc(e.line):e.event_index!=null?' · event '+esc(e.event_index):''}</code><blockquote>${esc(e.excerpt)}</blockquote></li>`).join('');
      const hints=(n.behavioural_hint||[]).map(e=>`<li>Behavioural hint (weaker): ${esc(e.excerpt)}</li>`).join('');
      return `<li data-memory-note data-referenced="${explicit}"><div><strong>${esc(n.title)}</strong> <span>v${esc(n.version)} · ${esc(n.level)} · ${explicit?'used · explicit reference':n.considered_not_used?'considered · not used':'not used'}</span></div><small>${esc(n.memory_id)}</small>${evidence||hints?`<ul>${evidence}${hints}</ul>`:''}</li>`;
    }).join('');
    const failures=(snapshot.agent.errors||[]).filter(e=>e.source==='Memory analysis'&&!versions.some(v=>v.version===e.error?.version&&(v.errors||[]).some(row=>row.error===e.error?.error))).map(e=>`<p class="op-memory-error" role="alert">Memory analysis error: ${esc(typeof e.error==='object'?JSON.stringify(e.error):e.error)}</p>`);
    // 11-18 (user, ui改动 02): one line; evidence (files, events, ids) only when opened. Errors stay outside the fold.
    if(!notes.length&&!errors.length&&!failures.length)return '';
    return `<div class="op-memory-use" data-memory-use aria-label="Memory received and used">${notes.length?`<details data-persist-detail="memory-use:${esc(snapshot.run.run_id)}"><summary>Memory: received ${notes.length} note${notes.length===1?'':'s'} · used ${used}${considered?` · considered, not used ${considered}`:''}</summary>${rows?`<ul class="op-memory-notes">${rows}</ul>`:''}</details>`:''}${errors.join('')}${failures.join('')}</div>`;
  }
  // ---- 11-18 experiment (8897): 02 conversation. Chart = map, conversation = story, composer at the bottom. ----
  const chatDemo=()=>new URLSearchParams(location.search).get('demo')==='wait';  // sample only: ?…&demo=wait
  function chatActive(snapshot){return Boolean(!DEBUG_VIEW&&snapshot?.agent&&snapshot.rawCell&&window.Chat02&&window.LiteModel);}
  // 11-18 (user): the right panel can be dragged wider or narrower; the width is remembered in this browser.
  const C2_WIDTH_KEY='attention.c2.width',C2_DEFAULT=420;
  const c2Clamp=w=>Math.round(Math.max(300,Math.min(w,Math.min(900,window.innerWidth-520))));
  function c2SetWidth(w,save){const px=c2Clamp(w);root.style.setProperty('--c2w',`${px}px`);if(save)try{localStorage.setItem(C2_WIDTH_KEY,String(px));}catch(_){}}
  try{const saved=Number(localStorage.getItem(C2_WIDTH_KEY));if(saved)c2SetWidth(saved,false);}catch(_){}
  function c2StartResize(e){
    const grip=e.target.closest?.('[data-c2-resize]');if(!grip||e.button>0)return;
    e.preventDefault();root.classList.add('c2-resizing');document.documentElement.classList.add('ab-dragging');
    const x=ev=>(ev.touches?.[0]||ev).clientX;
    const move=ev=>{c2SetWidth(window.innerWidth-x(ev),false);ev.preventDefault?.();};
    const up=ev=>{['mousemove','pointermove','touchmove'].forEach(t=>window.removeEventListener(t,move));['mouseup','pointerup','touchend','pointercancel'].forEach(t=>window.removeEventListener(t,up));
      root.classList.remove('c2-resizing');document.documentElement.classList.remove('ab-dragging');const w=parseInt(getComputedStyle(root).getPropertyValue('--c2w'))||C2_DEFAULT;c2SetWidth(w,true);};
    ['mousemove','pointermove'].forEach(t=>window.addEventListener(t,move));window.addEventListener('touchmove',move,{passive:false});
    ['mouseup','pointerup','touchend','pointercancel'].forEach(t=>window.addEventListener(t,up));
  }
  view.addEventListener('mousedown',c2StartResize);
  view.addEventListener('touchstart',c2StartResize,{passive:false});
  view.addEventListener('dblclick',e=>{if(e.target.closest?.('[data-c2-resize]'))c2SetWidth(C2_DEFAULT,true);});
  window.addEventListener('resize',()=>{const w=parseInt(getComputedStyle(root).getPropertyValue('--c2w'))||C2_DEFAULT;c2SetWidth(w,false);});
  let chatTab='chat';  // right panel tab: 'chat' | 'details' (11-18 user)
  // 11-29 (owner, "You or the agent, anytime"): the message box's draft, compose clock and sending.
  let steerAll=false,steerSince=null,steerBusy=false;
  const steerKey=()=>'attention.steer:'+(currentSnapshot?.run?.run_id||'');
  async function sendSteer(interrupt){
    const snap=currentSnapshot,input=view.querySelector('[data-c2-steer-input]'),err=view.querySelector('[data-c2-steer-err]');
    if(!snap?.dev_v2||!input||steerBusy)return;
    const content=input.value.trim();
    if(!content){if(err)err.textContent=interrupt?'Write what the robot should know, then press Interrupt now.':'Write a message first.';input.focus();return;}
    const seconds=steerSince?Math.min(86400,Math.max(0,(Date.now()-steerSince)/1000)):null;
    steerBusy=true;view.querySelectorAll('[data-c2-steer-send],[data-c2-steer-interrupt]').forEach(b=>b.disabled=true);if(err)err.textContent='';
    try{
      const response=await controlFetch(`/api/dev-v2/experiments/${encodeURIComponent(snap.dev_v2.experiment_id)}/message`,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({cell:snap.rawCell?.key,content,interrupt,...(seconds!==null?{compose_seconds:Math.round(seconds*10)/10}:{})})});
      const result=await response.json().catch(()=>({}));
      if(!response.ok)throw new Error(DEBUG_VIEW?(result.error||`HTTP ${response.status}`):plainError(result.error||`HTTP ${response.status}`));
      stored(steerKey(),null);steerSince=null;input.value='';lastRendered='';await refresh();
    }catch(error){const e=view.querySelector('[data-c2-steer-err]');if(e)e.textContent=error.message;}
    finally{steerBusy=false;view.querySelectorAll('[data-c2-steer-send],[data-c2-steer-interrupt]').forEach(b=>b.disabled=false);}
  }
  view.addEventListener('input',e=>{if(e.target.matches?.('[data-c2-steer-input]')){if(steerSince===null&&e.target.value)steerSince=Date.now();stored(steerKey(),e.target.value||null);}});
  view.addEventListener('keydown',e=>{if(e.target.matches?.('[data-c2-steer-input]')&&e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendSteer(false);}});
  // 11-24: a failure while drawing the conversation must never blank the column or stop the rest of the page.
  function chatSection(snapshot,detailsHtml=''){
    try{return chatSectionUnsafe(snapshot,detailsHtml);}
    catch(error){
      console.error('[attention] render failed','conversation',error);
      return `<aside class="c2 c2-panel" data-c2 data-open="true" data-tab="chat" aria-label="Conversation and details"><div class="c2-body"><div class="c2-pane" data-pane="chat"><div class="c2-feed" data-c2-feed><p class="op-memory-error" role="alert" data-render-failed="conversation">The conversation could not be drawn: ${esc(error&&error.message||String(error))}</p></div></div></div></aside>`;
    }
  }
  function runActionsHtml(snapshot){
    const pair=snapshot.dev_v2_selection?.dev_mode==='agent'?runAgainButton(snapshot)+continueButton(snapshot):'';
    return pair?`<div class="op-run-actions" data-run-actions>${pair}</div>`:'';
  }
  function chatSectionUnsafe(snapshot,detailsHtml=''){
    if(detailsHtml)detailsHtml=runActionsHtml(snapshot)+detailsHtml;
    if(!chatActive(snapshot))return '';
    let m;
    try{m=LiteModel.build({view:snapshot.rawCell,exp:snapshot.rawExperiment||{},now:Date.now()/1000});}
    catch(error){return `<p class="op-memory-error" role="alert">The conversation could not be drawn: ${esc(error.message)}</p>`;}
    const own=!(root.dataset.remote==='1'&&snapshot.lobby?.mine!==true),wait=own?snapshot.agent.human_wait:null;
    if(wait)m.wait={...wait,question:wait.question||m.wait?.question||''};
    // 11-28: the sample also opens on a finished run, so the hint flow can be shown on old runs (nothing is ever sent).
    else if(chatDemo()){const now=Date.now()/1000;const lastStopped=[...m.attempts.flatMap(a=>a.practice||[]),...(m.current?.tries||[])].filter(t=>!t.ok).pop();m.wait={execution_id:lastStopped?Chat02.tryId(lastStopped.number):'e000099',cell:m.key,question:(m.helps[0]&&m.helps[0].question)||'Where exactly should I put the item down?',deadline_at:now+74,seconds:m.waitSeconds||120,demo:true};}
    const attemptIds=new Map((snapshot.attempts||[]).filter(a=>!a.try_number).map(a=>[a.index+1,a.attempt_id]));
    const tryRecordings=new Map([...(snapshot.attempts||[]),...(snapshot.try_attempts||[])].filter(a=>a.try_number).map(a=>[a.try_number,a.attempt_id]));
    // Memory goes into the conversation (11-18 user): one sentence per note before the attempt that got it.
    const memory=(snapshot.agent.memory_use||[]).filter(v=>(v.notes||[]).length||(v.errors||[]).length);
    const memoryFailures=(snapshot.agent.errors||[]).filter(e=>e.source==='Memory analysis').map(e=>typeof e.error==='object'?JSON.stringify(e.error):String(e.error));
    const sceneIds=new Map();
    for(const sc of snapshot.scene_attempts||[]){if(!sceneIds.has(sc.dev_version))sceneIds.set(sc.dev_version,[]);sceneIds.get(sc.dev_version).push({id:sc.attempt_id,of:sc.scene_of,label:sc.scene_label,seed:sc.seed,ok:sc.status==='succeeded'});}
    chatModel=m;
    // 11-29 (owner: "need you用这种样式"): while the robot asks, the NEEDS YOU card ends the conversation and holds the reply box
    // (one pill with the pen that opens the picture editor, Send, "Let the AI advisor decide"), so no second box at the bottom.
    const pen=`<button type="button" class="c2-pen" data-hint-open="${esc(m.wait?.execution_id||'')}" data-hint-mode="edit" aria-label="Mark up the scene" title="Draw on the scene: pick a thing, draw or trace a path"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2 14l2-6 8-6 2 2-6 8z"/></svg><span>Mark up</span></button>`;
    // 11-29 (owner: "应该是一个常驻栏 放在最底下 more like claude"): the reply form is the bottom bar, not inside the NEEDS YOU card.
    const replyDock=wait?`<div class="c2-composer live c2-hint c2-dock c2-needs-form"><div class="c2-hint-head"><b>Reply to Dev</b></div>${agentReplyForm(wait).replace('<button class="op-reply-send"',pen+'<button class="op-reply-send"')}</div>`:m.wait?.demo?Chat02.demoComposer(m).replace('<button type="button" class="c2-hint-send c2-send"',pen+'<button type="button" class="c2-hint-send c2-send"'):'';
    const needsInner='';
    let html=Chat02.feed(m,{attemptIds,tryRecordings,memory,memoryFailures,sceneIds,crossSeed:snapshot.agent.cross_seed||null,ownSeed:m.runSeed!==undefined?m.runSeed:(snapshot.rawCell?.seed??null),
      helpFrame,hintPicture,lookOnly:!(wait||m.wait?.demo),needsInner,steerAll,
      // 11-22 (user): a run a manager stopped says so in the conversation too.
      stoppedBy:snapshot.lobby?.managed?.action==='stop'?'manager':null});
    // ?demo=wait: a sample drawn hint is shown here after "Send hint" (nothing is sent).
    if(m.wait?.demo&&demoHints.length)html+=demoHints.map((h,i)=>Chat02.youBubble(h,m.helps.length+1+i,'',' · <b class="c2-sample">SAMPLE</b>')).join('');
    if(m.wait&&!m.wait.demo)html=html.replace(/<span class="c2-count" data-c2-deadline="([^"]*)"><\/span>/,`<b class="c2-count" data-agent-reply-countdown data-deadline="$1" data-seconds="${esc(m.wait.seconds||'')}"></b>`);
    // 11-18 (user): on someone else's Remote run the reply box is not theirs to use; say who answers instead of "no question"
    const ownerName=snapshot.lobby?window.Lobby.personOf(snapshot.lobby):'the person who started it';
    // 11-29 (owner, "You or the agent, anytime"): on such a run the owner's box is always open (not only when the robot asks).
    const composer=wait||m.wait?.demo?replyDock:(!own&&!m.status.ended)?`<div class="c2-composer off"><p class="c2-idle"><i aria-hidden="true"></i>Only ${esc(ownerName)} can ${m.anytime?'write to':'answer'} the robot on this run.</p></div>`:m.anytime?Chat02.anytimeComposer(m,{draft:stored(steerKey())||''}):Chat02.idleComposer(m);
    // 11-29 (owner: "robot plan常驻在最上面"): the robot's plan stays at the top of the column; the conversation scrolls under it.
    const plan=Chat02.planList(planFor(snapshot,m));
    // 11-18 (user): a right-side panel, not part of 02. Opens by itself when the robot asks
    // (once per question: closing it during that question is remembered); a manual open/close is kept for this run.
    const runId=snapshot.run.run_id,choice=stored(`attention.c2:${runId}`),asking=Boolean(m.wait);
    const dismissed=asking&&stored(`attention.c2.dismissed:${m.wait.execution_id}`)==='1';
    // 11-18 (user): open by default on wide screens; a close is kept for this run until the robot asks a new question.
    const wide=window.matchMedia?.('(min-width: 1500px)').matches!==false;  // 11-18: on a laptop the panel starts as its edge tab (it still opens itself when the robot asks)
    const open=choice==='open'||(asking&&!dismissed)||(choice!=='closed-now'&&wide);
    const handle=`<button type="button" class="c2-handle${asking?' asking':''}" data-c2-toggle aria-expanded="${open}" title="${open?'Hide':'Show'} the conversation"><span class="c2-handle-dot" aria-hidden="true"></span><span class="c2-handle-text">${asking?'Robot asks you':'Conversation'}</span><b>${m.helps.length+(m.anytime&&m.steer?m.steer.count||0:0)}</b></button>`;
    if(asking&&m.wait.execution_id!==chatShownWait)chatTab='chat';  // a new question always shows the conversation
    const tab=detailsHtml?chatTab:'chat';
    const tabs=`<div class="c2-tabs" role="tablist"><button type="button" role="tab" data-c2-tab="chat" aria-selected="${tab==='chat'}">Conversation${asking?' <i class="c2-tab-dot" aria-label="the robot is asking"></i>':''}</button>${detailsHtml?`<button type="button" role="tab" data-c2-tab="details" aria-selected="${tab==='details'}">Details</button>`:''}</div>`;
    return `<aside class="c2 c2-panel" data-c2 data-open="${open}" data-tab="${tab}" data-asking="${asking}" data-wait-id="${esc(m.wait?.execution_id||'')}" aria-label="Conversation and details">${handle}<div class="c2-body"><div class="c2-resizer" data-c2-resize role="separator" aria-orientation="vertical" aria-label="Resize the panel" title="Drag to resize · double-click to reset"></div><div class="c2-head-row">${tabs}<span></span><button type="button" class="c2-close" data-c2-toggle aria-label="Hide the panel" title="Hide">›</button></div><div class="c2-pane" data-pane="chat">${plan?`<div class="c2-plan-pin" data-c2-plan-pin>${plan}</div>`:''}<div class="c2-feed" data-c2-feed>${html}</div>${composer}</div>${detailsHtml?`<div class="c2-pane c2-details" data-pane="details"><div class="op-run-details-body">${detailsHtml}</div></div>`:''}</div></aside>`;
  }
  function chatSetOpen(open){
    const panel=view.querySelector('[data-c2]');if(!panel)return;
    panel.dataset.open=String(open);panel.querySelectorAll('[data-c2-toggle]').forEach(b=>b.setAttribute('aria-expanded',String(open)));
    const runId=currentSnapshot?.run?.run_id;if(runId)stored(`attention.c2:${runId}`,open?'open':'closed-now');
    if(!open&&panel.dataset.waitId)stored(`attention.c2.dismissed:${panel.dataset.waitId}`,'1');
    chatLayout();
    if(typeof applyTier==='function')applyTier();
  }
  let chatShownWait='',chatUserScroll={run:null,moved:false};
  // Stay on the newest message until the person scrolls the conversation themself (per run).
  function chatPinned(){const run=currentSnapshot?.run?.run_id;if(chatUserScroll.run!==run)chatUserScroll={run,moved:false};return !chatUserScroll.moved;}
  ['wheel','touchmove','keydown'].forEach(type=>view.addEventListener(type,e=>{if(e.target.closest?.('[data-c2-feed]'))chatUserScroll={run:currentSnapshot?.run?.run_id,moved:true};},{passive:true,capture:true}));
  view.addEventListener('mousedown',e=>{if(e.target.closest?.('[data-c2-feed]')&&e.offsetX>e.target.clientWidth)chatUserScroll={run:currentSnapshot?.run?.run_id,moved:true};},true);
  new MutationObserver(()=>{chatLayout();}).observe(view,{childList:true});
  // 11-18 draft (user: cramped on a 13-inch MacBook): layout tiers by the width the page actually has, not the screen.
  //  wide  (>= 1100 px for the run page): video + steps side by side, as before.
  //  mid   (700-1099 px): the step list moves into the right panel as a "Steps" tab; the video takes the whole width.
  //  narrow (< 700 px): everything stacks (unchanged here).
  function applyTier(){
    if(root.classList.contains('c2-left')){delete root.dataset.tier;return;}
    const replay=view.querySelector('.ab-execution-viewer[data-b1]'),panel=view.querySelector('[data-c2]');
    const w=view.clientWidth,open=panel?.dataset.open==='true',tier=!replay||!panel?'':w<700?'narrow':(w<820&&open)?'mid':'wide';  // mid only while the panel is open (closed = the steps stay beside the video); 11-21 (user): 1000→820, the step list kept vanishing into a tab at ordinary laptop widths
    if(root.dataset.tier!==tier){if(tier)root.dataset.tier=tier;else delete root.dataset.tier;}
    if(!panel)return;
    const trace=view.querySelector('.ab-viewer-trace');
    let pane=panel.querySelector('[data-pane="steps"]'),tabBtn=panel.querySelector('[data-c2-tab="steps"]');
    if((tier==='mid'||root.classList.contains('c2-phone'))&&trace){  // phones: the step list is a tab under the video
      if(!tabBtn){const tabs=panel.querySelector('.c2-tabs');tabBtn=document.createElement('button');tabBtn.type='button';tabBtn.setAttribute('role','tab');tabBtn.dataset.c2Tab='steps';tabBtn.textContent='Steps';tabs?.insertBefore(tabBtn,tabs.children[1]||null);}
      tabBtn.setAttribute('aria-selected',String(panel.dataset.tab==='steps'));
      if(!pane){pane=document.createElement('div');pane.dataset.pane='steps';pane.className='c2-steps-pane';panel.querySelector('[data-pane="chat"]')?.after(pane);}
      if(trace.parentElement!==pane)pane.append(trace);
    }else{
      if(pane&&trace&&trace.parentElement===pane)view.querySelector('.ab-viewer-layout')?.append(trace);
      tabBtn?.remove();pane?.remove();if(panel.dataset.tab==='steps'){panel.dataset.tab='chat';chatTab='chat';}
    }
  }
  // 11-18 (user idea): on a small screen the right panel moves to the left column and shares it with the run list as
  // tabs — Runs · Conversation · Details. The page body gets the whole width; a new robot question opens Conversation.
  // 11-18 (user, option C): the side column belongs to the open run — Conversation · Details. The run list is not a tab:
  // the top bar's Tasks button swaps it in (and back); picking a run returns to the conversation.
  let leftTab='chat',leftBack='chat',leftSeenWait='',leftRunKey='';
  // below 1800 CSS px (every MacBook at its default scaling: 1440-1728) the panel moves left; ?layout=left|right forces it
  // 11-18 (user: phone support): at phone width (≤760 px) there is no side column; the page is one column (shell.css .c2-phone)
  const phoneOn=()=>innerWidth<=760&&Boolean(view.querySelector('[data-c2]'));
  const leftOn=()=>{const f=new URLSearchParams(location.search).get('layout');return !phoneOn()&&Boolean(view.querySelector('[data-c2]'))&&(f==='left'||f!=='right'&&innerWidth<1800);};
  // 11-25 (user: after opening another run, back in All runs you no longer knew where in the list you were): the list's
  // scroll position is kept for the tab (it survives the reload a run switch makes) and put back whenever the list is shown.
  let leftShown='';
  sidebar.addEventListener('scroll',()=>{if(!root.classList.contains('c2-left')||leftTab==='runs')stored('attention.runs-scroll',String(Math.round(sidebar.scrollTop)));},{passive:true});
  function restoreRunsScroll(){const y=Number(stored('attention.runs-scroll'));if(y>0)requestAnimationFrame(()=>{sidebar.scrollTop=y;});}
  function applyLeft(){
    root.classList.toggle('c2-phone',phoneOn());
    const on=leftOn();root.classList.toggle('c2-left',on);
    if(!on){sidebar.querySelector(':scope>.lc-strip')?.remove();delete root.dataset.lc;return;}
    if(!sidebarOpen){sidebarOpen=true;sidebarLayout();}
    const panel=view.querySelector('[data-c2]');
    // 11-18 (user): opening another run by any route (a new run just started, a link, back/forward) shows its conversation
    const runKey=new URLSearchParams(location.search).get('dev')||new URLSearchParams(location.search).get('run')||'';if(runKey!==leftRunKey){if(leftRunKey)leftTab='chat';leftRunKey=runKey;}
    if(panel.dataset.asking==='true'&&panel.dataset.waitId&&panel.dataset.waitId!==leftSeenWait){leftSeenWait=panel.dataset.waitId;leftTab='chat';}
    let strip=sidebar.querySelector(':scope>.lc-strip');
    if(!strip){strip=document.createElement('div');strip.className='lc-strip';strip.setAttribute('role','tablist');
      strip.innerHTML='<div class="lc-crumb"><button type="button" data-lc="runs" title="All runs">← Runs</button><b data-lc-title></b></div><div class="lc-tabs"><button type="button" role="tab" data-lc="chat">Conversation</button><button type="button" role="tab" data-lc="details">Details</button></div>';
      sidebar.prepend(strip);}
    strip.querySelectorAll('[data-lc]').forEach(b=>{b.setAttribute('aria-selected',String(b.dataset.lc===leftTab));b.classList.toggle('asking',b.dataset.lc==='chat'&&panel.dataset.asking==='true');});
    if(leftTab==='runs'&&leftShown!=='runs')restoreRunsScroll();
    // 11-25 (user: on a laptop screen the left column lost "← All runs" and showed blank space): a run picked far down the
    // list left the column scrolled that far, so its top strip was off screen above the conversation. A run's tabs start at
    // the top (the list's place is kept in attention.runs-scroll for "← All runs").
    if(leftTab!=='runs'&&sidebar.scrollTop)sidebar.scrollTop=0;
    leftShown=leftTab;
    root.dataset.lc=leftTab;sidebarToggle.setAttribute('aria-pressed',String(leftTab==='runs'));
    // option A: the column says which run it is about; "← Runs" goes up a level to the list
    const crumb=strip.querySelector('[data-lc-title]'),up=strip.querySelector('.lc-crumb [data-lc]'),name=view.querySelector('.op-page-title h1')?.textContent?.trim()||'';
    if(crumb){crumb.textContent=name;crumb.title=name;}
    // 11-18 (user: the Tasks button repeated "← Runs"): on a small screen this one button goes both ways —
    // "← Runs" from a run, "Back to run →" from the list (only when a run is open).
    // 11-18 (user: "run" outside and "run" inside): the list is "All runs"; the way back reads "← Back to run" (user: a run's own name, e.g. "open drawer", read oddly); hover names the run.
    // 11-25 (user: both read as back arrows on a small screen): the list is to the left of the run, so "← All runs" sits at the
    // column's left edge and the way back, "Back to run →", at its right edge.
    if(up){const inList=leftTab==='runs',short=name.charAt(0)+name.slice(1).toLowerCase();up.textContent=inList?'Back to run →':'← All runs';up.dataset.dir=inList?'forward':'up';up.dataset.lc=inList?leftBack:'runs';up.hidden=inList&&!name;up.title=inList?`Back to ${short}`:'All runs';}
    if(crumb)crumb.hidden=leftTab==='runs';
    // 11-27 (user): in the list, "Back to run →" and the list's head (title, search, simulators, All/Mine) stay at the top.
    sidebar.style.setProperty('--lc-strip-h',`${leftTab==='runs'&&!up?.hidden?strip.getBoundingClientRect().height:0}px`);
    if(leftTab!=='runs'){if(panel.dataset.tab!==leftTab){panel.dataset.tab=leftTab;chatTab=leftTab;}if(panel.dataset.open!=='true')panel.dataset.open='true';}
    placeLeft();
  }
  // 11-21 (user): dragging the left column's edge fast left the conversation at its old width over the video —
  // it was only re-measured on a page change. Follow the column's own size, before the frame is painted.
  function placeLeft(){
    if(!root.classList.contains('c2-left'))return;const strip=sidebar.querySelector(':scope>.lc-strip');if(!strip)return;
    const r=sidebar.getBoundingClientRect(),t=strip.getBoundingClientRect();
    root.style.setProperty('--lc-left',`${r.left}px`);root.style.setProperty('--lc-top',`${t.bottom+6}px`);root.style.setProperty('--lc-w',`${r.width}px`);
  }
  if(typeof ResizeObserver==='function'){const ro=new ResizeObserver(()=>placeLeft());ro.observe(sidebar);ro.observe(root);
    new MutationObserver(()=>{const st=sidebar.querySelector(':scope>.lc-strip');if(st&&!st.dataset.placed){st.dataset.placed='1';ro.observe(st);}}).observe(sidebar,{childList:true});}
  // the strip moves when the page scrolls or a banner above it appears; the conversation is fixed, so follow it
  globalThis.addEventListener?.('scroll',()=>placeLeft(),{passive:true});
  sidebarToggle.addEventListener('click',e=>{if(!root.classList.contains('c2-left'))return;e.stopImmediatePropagation();e.preventDefault();
    if(leftTab==='runs')leftTab=leftBack;else{leftBack=leftTab;leftTab='runs';}applyLeft();},true);
  sidebar.addEventListener('click',e=>{if(root.classList.contains('c2-left')&&leftTab==='runs'&&e.target.closest?.('[data-dev-session],[data-view-run]')){leftTab='chat';requestAnimationFrame(applyLeft);}},true);
  // only the strip's buttons: the page root also carries data-lc
  sidebar.addEventListener('click',e=>{const b=e.target.closest?.('.lc-strip button[data-lc]');if(!b)return;e.preventDefault();if(b.dataset.lc==='runs'&&leftTab!=='runs')leftBack=leftTab;leftTab=b.dataset.lc;applyLeft();
    if(leftTab==='chat'){const feed=view.querySelector('[data-c2-feed]');if(feed)requestAnimationFrame(()=>{feed.scrollTop=feed.scrollHeight;});}});
  new MutationObserver(()=>applyLeft()).observe(view,{childList:true});
  // 11-22 (user): attention numbers live only at the top of Details as "Human cost".
  // Remove any title-row chip left by an earlier render.
  // The owner's attention clock. The server's count (record.cost.helpSeconds = owner_active_seconds) arrives with the run
  // list, a little behind; between two arrivals the page adds the seconds it saw itself as active, and the clock never
  // goes back. The header carries no number (the run page is redrawn only when its HTML changes); attnClockTick fills it.
  const attnClock={key:null,base:0,local:0,shown:0,at:0};
  function attnClockHtml(){
    return `<span class="op-attn-clock" data-attn-clock data-active="false" title="Your time on this run's page while it ran: it counts while the run is going, the page is open and in front, and you used the mouse or keys in the last 10 seconds, and adds $${LiteModel.WAGE}/h to this run's cost per solve. It stops when the run ends."><i aria-hidden="true"></i><span>Your time</span> <b data-attn-clock-time></b><small data-attn-clock-state></small></span>`;
  }
  function attnClockText(sec){
    sec=Math.floor(sec);const h=Math.floor(sec/3600),m=Math.floor(sec%3600/60),s=sec%60,pad=n=>String(n).padStart(2,'0');
    return h?`${h}:${pad(m)}:${pad(s)}`:`${m}:${pad(s)}`;
  }
  function attnClockTick(){
    const chip=view.querySelector('[data-attn-clock]');
    const record=navigationRecords().find(r=>r.development?r.session_id===selectedDev:!selectedDev&&r.run_id===selectedRun);
    const key=record?.session_id||record?.run_id||null,base=Number(record?.cost?.helpSeconds)||0,t=Date.now();
    if(key!==attnClock.key)Object.assign(attnClock,{key,base,local:0,shown:base,at:t});
    else if(base!==attnClock.base){attnClock.base=base;attnClock.local=0;}
    // 11-25 (user): no time counts on an ended run (solved, failed, stopped...); the server stops counting it too.
    const ended=!!(currentSnapshot?.run&&isTerminal(currentSnapshot));
    const active=!!(chip&&!ended&&globalThis.HailActive?.active?.());
    if(active)attnClock.local+=Math.min(2,Math.max(0,(t-attnClock.at)/1000));
    attnClock.at=t;
    attnClock.shown=Math.max(attnClock.shown,attnClock.base+attnClock.local);
    if(!chip)return;
    const time=attnClockText(attnClock.shown),word=ended?'run ended':active?'':'paused';
    if(chip.dataset.active!==String(active))chip.dataset.active=String(active);
    const b=chip.querySelector('[data-attn-clock-time]'),w=chip.querySelector('[data-attn-clock-state]');
    if(b&&b.textContent!==time)b.textContent=time;
    if(w&&w.textContent!==word)w.textContent=word;
  }
  setInterval(attnClockTick,1000);
  // 11-29 (owner, paper III-B and eq. 1): what the run cost, with Dev + Eval (C_DE) and the AI Advisor (C_adv) apart, the
  // owner's active time T_adv by class, and the cost per solve J(w). Under "Human cost" at the top of Details.
  function costSplitHtml(record){
    const L=globalThis.LiteModel;if(!record?.cost||!L?.atWage)return '';
    const c=L.atWage(record.cost),mins=sec=>sec>=3600?`${Math.floor(sec/3600)} h ${Math.round(sec%3600/60)} min`:sec>=60||!sec?`${Math.round(sec/60)} min`:`${Math.round(sec)} s`;
    const adv=c.advisorStatus==='ok'||c.advisorStatus==='none'?L.money(c.advisor):c.advisorStatus==='unpriced'?'No list price':'Not separable';
    const advNote=c.advisorStatus==='unsplit'?'This run has no separate record of the AI Advisor\'s tokens (an older run, or an answer recorded only as a total), so its cost cannot be split from Eval.':'Priced at the Advisor model\'s public list price. Not part of the run\'s $35 limit or its cost per solve.';
    const sp=c.split,classes=sp?[['watch','watching'],['draw','drawing'],['type','typing'],['peer','other runs']].filter(([k])=>sp[k]>=1).map(([k,w])=>`${w} ${mins(sp[k])}`):[];
    if(sp&&sp.legacy>=1)classes.push(`${mins(sp.legacy)} before the split`);
    const time=`${mins(c.helpSeconds)}${classes.length?' · '+classes.join(', '):''}`;
    const rows=[['Dev + Eval tokens',c.priced?L.money(c.tokens):'—','C_DE: Dev and Eval tokens at public list prices. The run\'s $35 limit counts these only.','de'],
      ['AI Advisor tokens',adv,advNote,'adv'],
      ['Active human time',`${time} · ${L.money(c.help)}`,`T_adv: the run owner's time on the page while it was in front and they used the mouse or keys in the last 10 seconds, at $${L.WAGE}/h: watching the run, drawing a hint, typing, and their time on other people's runs while this run was going.`,'time'],
      ['Cost per solve',c.score!=null?L.money(c.score):c.priced?'Not solved':'—',`J(w) = (Dev + Eval tokens + active time × wage) ÷ tasks solved, at $${L.WAGE}/h. The run list ranks by it.`,'j']];
    return `<h5>Spending</h5><dl>${rows.map(([dt,dd,note,key])=>`<div class="rd-row" data-cost="${key}" title="${esc(note)}"><dt>${esc(dt)}</dt><dd><b>${esc(dd)}</b></dd></div>`).join('')}</dl>`;
  }
  function placeCostSplit(){
    const body=view.querySelector('[data-c2] .c2-details .op-run-details-body');if(!body)return;
    const record=navigationRecords().find(r=>r.development?r.session_id===selectedDev:!selectedDev&&r.run_id===selectedRun);
    const html=costSplitHtml(record);
    let box=body.querySelector(':scope>.op-cost-split');
    if(!html){box?.remove();return;}
    if(!box){box=document.createElement('div');box.className='op-cost-split';body.prepend(box);}
    const human=body.querySelector(':scope>.op-attn-costbox');if(human&&human.nextElementSibling!==box)human.after(box);  // under Human cost
    if(box.innerHTML!==html)box.innerHTML=html;
  }
  function placeAttnSummary(){
    view.querySelectorAll('.op-page-title .op-title-actions .op-attn-chip').forEach(chip=>chip.remove());
    const cards=[...view.querySelectorAll('[data-b1] .op-attn-filters>.op-attn-filter')];
    if(!cards.length)return;
    const rows=cards.map(c=>({key:c.dataset.attnFilter,value:c.querySelector('b')?.textContent?.trim()||'',name:c.querySelector('span')?.textContent?.trim()||'',note:c.title||''}));
    const body=view.querySelector('[data-c2] .c2-details .op-run-details-body');
    if(body){
      const html=`<h5>Human cost</h5><dl>${rows.map(r=>`<div class="rd-row"${r.key==='human'?' data-key="human"':''}${r.note?` title="${esc(r.note)}"`:''}><dt>${esc(r.name.split(' · ')[0])}</dt><dd><b>${esc([r.value,...r.name.split(' · ').slice(1)].join(' · '))}</b></dd></div>`).join('')}</dl>`;
      let box=body.querySelector(':scope>.op-attn-costbox');
      if(!box){box=document.createElement('div');box.className='op-attn-costbox';body.prepend(box);}
      if(box.innerHTML!==html)box.innerHTML=html;
    }
  }
  {let queued=false;new MutationObserver(()=>{if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;placeAttnSummary();placeCostSplit();attnClockTick();});}).observe(view,{childList:true,subtree:true});}
  // 11-18 (user): the "whose run" bubble sits on the right of the top bar, just left of the theme / you buttons.
  function placeReadonly(){const actions=root.querySelector('.op-top-actions');if(!actions)return;const r=actions.getBoundingClientRect();if(r.width)root.style.setProperty('--ro-right',`${Math.max(16,innerWidth-r.left+12)}px`);}
  new MutationObserver(()=>placeReadonly()).observe(view,{childList:true});window.addEventListener('resize',placeReadonly);
  new MutationObserver(()=>{if(!sidebar.querySelector(':scope>.lc-strip'))applyLeft();}).observe(sidebar,{childList:true});
  window.addEventListener('resize',()=>applyLeft());
  new MutationObserver(()=>applyTier()).observe(view,{childList:true});
  new ResizeObserver(()=>applyTier()).observe(view);
  // 11-18 ui改动 (user): in 01 the split between the picture and "What the robot did" can be dragged; the share is
  // remembered in this browser, double-click resets it. The handle is re-added after every redraw of the section.
  const VSPLIT_KEY='attention.replay.split',VSPLIT_DEFAULT=62;
  const vsClamp=v=>Math.round(Math.max(40,Math.min(80,v))*10)/10;
  function vsSet(v,save){const pct=vsClamp(v);root.style.setProperty('--vsplit',`${pct}%`);if(save)try{localStorage.setItem(VSPLIT_KEY,String(pct));}catch(_){}}
  try{const saved=Number(localStorage.getItem(VSPLIT_KEY));if(saved)vsSet(saved,false);}catch(_){}
  function vsEnsure(){view.querySelectorAll('.ab-viewer-layout').forEach(layout=>{if(layout.querySelector(':scope>.op-vsplit'))return;
    const h=document.createElement('div');h.className='op-vsplit';h.setAttribute('role','separator');h.setAttribute('aria-orientation','vertical');h.setAttribute('aria-label','Resize picture and step list');h.title='Drag to resize · double-click to reset';h.innerHTML='<i></i>';layout.append(h);});}
  new MutationObserver(()=>vsEnsure()).observe(view,{childList:true,subtree:true});
  view.addEventListener('dblclick',e=>{if(e.target.closest?.('.op-vsplit')){root.style.removeProperty('--vsplit');try{localStorage.removeItem(VSPLIT_KEY);}catch(_){}}});  // back to the default split
  const vsStart=e=>{const h=e.target.closest?.('.op-vsplit');if(!h||e.button>0)return;e.preventDefault();
    const layout=h.parentElement,x=ev=>(ev.touches?.[0]||ev).clientX;root.classList.add('vs-resizing');document.documentElement.classList.add('ab-dragging');
    const move=ev=>{const r=layout.getBoundingClientRect();vsSet(100*(x(ev)-r.left)/r.width,false);};
    const up=ev=>{root.classList.remove('vs-resizing');document.documentElement.classList.remove('ab-dragging');const r=layout.getBoundingClientRect();if(ev&&ev.type!=='touchcancel'&&x(ev)!=null&&Number.isFinite(x(ev)))vsSet(100*(x(ev)-r.left)/r.width,true);
      for(const [t,f] of [['pointermove',move],['mousemove',move],['touchmove',move],['pointerup',up],['mouseup',up],['touchend',up],['touchcancel',up]])window.removeEventListener(t,f,true);};
    for(const [t,f] of [['pointermove',move],['mousemove',move],['touchmove',move],['pointerup',up],['mouseup',up],['touchend',up],['touchcancel',up]])window.addEventListener(t,f,true);};
  view.addEventListener('pointerdown',vsStart,true);view.addEventListener('touchstart',vsStart,{capture:true,passive:false});
  function chatLayout(){
    const panel=view.querySelector('[data-c2]');
    // A new question: once, bring it into view at the bottom of the conversation.
    const waitId=panel?.dataset.asking==='true'?panel.dataset.waitId:'';
    if(waitId&&waitId!==chatShownWait&&panel.dataset.open==='true'){chatShownWait=waitId;const feed=panel.querySelector('[data-c2-feed]');requestAnimationFrame(()=>{feed.scrollTop=feed.scrollHeight;});}
    root.classList.toggle('c2-on',Boolean(panel));
    root.classList.toggle('c2-open',panel?.dataset.open==='true');
    if(panel){const feed=panel.querySelector('[data-c2-feed]');requestAnimationFrame(()=>{if(chatPinned()&&feed)feed.scrollTop=feed.scrollHeight;});}
  }
  // 11-18 (user): a try or attempt clicked on the flow also shows its place in the conversation. On a small screen the
  // left column switches to its Conversation tab; on a wide screen the right panel scrolls when it is open.
  function showInConversation(selector){
    const left=root.classList.contains('c2-left');
    if(left){leftTab='chat';applyLeft();}
    else if(view.querySelector('[data-c2]')?.dataset.open!=='true')return;
    requestAnimationFrame(()=>chatScrollTo(selector));
  }
  function chatScrollTo(selector){
    const feed=view.querySelector('[data-c2-feed]'),el=feed?.querySelector(selector);if(!el)return false;
    if(view.querySelector('[data-c2]')?.dataset.open!=='true')chatSetOpen(true);
    chatUserScroll={run:currentSnapshot?.run?.run_id,moved:true};
    feed.scrollTo({top:feed.scrollTop+el.getBoundingClientRect().top-feed.getBoundingClientRect().top-12,behavior:'smooth'});
    el.classList.remove('c2-flash');void el.offsetWidth;el.classList.add('c2-flash');
    return true;
  }
  // Sample countdown (the real one is ticked by the reply form's own [data-agent-reply-countdown] code).
  // 11-25 (user): the live steps' clock counts up between redraws.
  setInterval(()=>{view.querySelectorAll('[data-c2-since]').forEach(el=>{el.textContent=typeof Chat02!=='undefined'&&Chat02.liveClock?Chat02.liveClock(Number(el.dataset.c2Since)):'';});},1000);
  setInterval(()=>{view.querySelectorAll('[data-c2-deadline]').forEach(el=>{const left=Math.max(0,Math.round(Number(el.dataset.c2Deadline)-Date.now()/1000));const only=currentSnapshot?.agent?.help_mode==='human_only';el.textContent=only?'Waiting for your reply · no AI fallback':left?(only?`${left} s left · no AI fallback`:`${left} s left, then the AI advisor answers`):(only?'No reply · the robot goes on without a hint':'The AI advisor is answering');});},1000);
  // Reverse link: what is at the top of the open conversation lights up on the chart.
  let chatFocusFrame=0;
  function chatFocus(){
    chatFocusFrame=0;
    view.querySelectorAll('.c2-focus').forEach(el=>el.classList.remove('c2-focus'));
    const panel=view.querySelector('[data-c2]'),feed=panel?.querySelector('[data-c2-feed]');
    if(!feed||panel.dataset.open!=='true')return;
    const top=feed.getBoundingClientRect().top+24;
    const item=[...feed.querySelectorAll('[data-feed-attempt],[data-feed-help],.c2-row')].find(el=>el.getBoundingClientRect().bottom>top);
    if(!item)return;
    if(item.dataset.feedAttempt)view.querySelector(`.op-attn-attempt[data-attn-attempt="${item.dataset.feedAttempt}"]`)?.classList.add('c2-focus');
    else if(item.dataset.feedHelp)[...view.querySelectorAll('[data-attn-help]')].find(g=>new RegExp(`Help #${item.dataset.feedHelp}\\b`).test(g.getAttribute('aria-label')||''))?.classList.add('c2-focus');
    else [...item.attributes].map(a=>a.name.match(/^data-feed-try-(\d+)$/)?.[1]).filter(Boolean).forEach(n=>view.querySelector(`.op-try-mark[data-try-number="${n}"]`)?.classList.add('c2-focus'));
  }
  let chatFocusFade=0;
  const chatFocusClear=()=>view.querySelectorAll('.c2-focus').forEach(el=>el.classList.remove('c2-focus'));
  // 11-18 (user: "why the black rings"): only while the person scrolls the conversation, then it fades.
  view.addEventListener('scroll',e=>{if(!e.target.matches?.('[data-c2-feed]')||!chatUserScroll.moved)return;if(!chatFocusFrame)chatFocusFrame=requestAnimationFrame(chatFocus);clearTimeout(chatFocusFade);chatFocusFade=setTimeout(chatFocusClear,1500);},true);
  // 11-20 (user: "hover over numbers → jump to a zoomed-in view of the described state"): resting the pointer on a try
  // number in the conversation opens a small preview beside it — that try's recording from the wrist camera of the arm
  // it moved (the close-up view), starting 3 s before the moment it stopped (or the last 4 s when it ran through), looped.
  // Pointer devices only; click still opens the try in the main player.
  // 11-29 (owner: "现在所有的hover，你都需要确保在它identify的fail的时间点的前后10frame，不然太长了"): every hover preview plays only
  // the 10 recorded frames before and after the moment it failed (the frames' own times from the recording), looped; with no
  // failure moment, its last 20 frames. Scene chips (scene 1 ✕ …) get the same preview.
  const PEEK_FRAMES=10;
  function tryPeekSource(n){
    const snap=currentSnapshot;if(!snap)return null;
    const att=[...(snap.attempts||[]),...(snap.try_attempts||[])].find(a=>String(a.try_number)===String(n));
    return att?peekSourceOf(att):null;
  }
  function scenePeekSource(id){
    const snap=currentSnapshot;if(!snap||!id)return null;
    const att=[...(snap.attempts||[]),...(snap.try_attempts||[]),...(snap.scene_attempts||[])].find(a=>a.attempt_id===id);
    return att?peekSourceOf(att):null;
  }
  // The video time of each recorded frame, when the recording says so; else none (the preview then assumes the recorder's 5 fps).
  function peekFrameTimes(trace){const v=trace?.recording?.replay_timing?.frame_video_seconds;return Array.isArray(v)&&v.length>1&&v.every(Number.isFinite)?v:null;}
  function peekWindow(times,fail,duration){
    const step=1/5,d=Number.isFinite(duration)&&duration>0?duration:null;
    if(times){
      const i=fail!=null?Math.max(0,times.findLastIndex(t=>t<=fail+1e-6)):times.length-1;
      const a=fail!=null?Math.max(0,i-PEEK_FRAMES):Math.max(0,times.length-1-2*PEEK_FRAMES),b=fail!=null?Math.min(times.length-1,i+PEEK_FRAMES):times.length-1;
      const end=b+1<times.length?times[b+1]:(d??times[b]+step);
      return {from:times[a],to:Math.min(end,d??end)};
    }
    if(fail!=null)return {from:Math.max(0,fail-PEEK_FRAMES*step),to:Math.min(d??fail+PEEK_FRAMES*step,fail+(PEEK_FRAMES+1)*step)};
    return {from:Math.max(0,(d??0)-2*PEEK_FRAMES*step),to:d??Infinity};
  }
  function peekSourceOf(att){
    const snap=currentSnapshot;
    const trace=Object.values(snap.traces||{}).find(t=>t.attempt_id===att.attempt_id);if(!trace)return null;
    const videos=(trace.evidence||[]).filter(e=>e.mime_type?.startsWith('video/')&&e.media_url);if(!videos.length)return null;
    const ops=(trace.events||[]).map(e=>String(e.operation||'')),left=ops.filter(o=>/left/.test(o)).length,right=ops.filter(o=>/right/.test(o)).length;
    const arm=left>=right&&left?'left':right?'right':null;
    const pick=k=>videos.find(e=>e.kind===(k==='external'?'advisor_replay':`advisor_replay_${k}`));
    // No arm moved (sensors only): there is no close-up to give, so show the overview.
    const video=(arm&&pick(`${arm}_wrist`))||pick('external')||videos[0];
    const view=String(video.kind||'').replace(/^advisor_replay_?/,'')||'external';
    let fail=null;try{fail=operatorFailureTime(trace,true);}catch(_){fail=null;}
    return {url:video.media_url,view:{left_wrist:'left wrist',right_wrist:'right wrist',external:'overview',side:'side',top:'top-down'}[view]||view,fail:Number.isFinite(fail)?fail:null,stopped:att.status==='failed',label:att.try_label||'',times:peekFrameTimes(trace)};
  }
  // 11-28 (owner, "DIY hint"): what the conversation and the mark-up editor (hint_editor.js) need from this page: for a practice,
  // its recordings, where it stopped, its 3D bundle and the 3D frame for any replay time; for a help request, the practices
  // before it. Nothing here is fetched: it all comes from the snapshot the page already has.
  let chatModel=null,demoHints=[];
  const HINT_VIEW_LABEL={external:'Overview',side:'Side',top:'Top',left_wrist:'Wrist',right_wrist:'Right wrist'};
  // The reason in a few words: "Safe motion refusal: Orient vertical finger…" -> "safe motion refusal".
  const shortWhy=w=>{let t=String(w||'').replace(/\s+/g,' ').trim();if(!t)return '';const cut=t.search(/[:;(]|\s[–—-]\s/);if(cut>=8)t=t.slice(0,cut).trim();const s=t[0].toLowerCase()+t.slice(1);return s.length>40?s.slice(0,39).replace(/\s+\S*$/,'')+'…':s;};
  function hintStretches(){const m=chatModel;return m?[...m.attempts.map(a=>a.practice||[]),m.current?.tries||[]]:[];}
  function hintPractice(n,why){
    const snap=currentSnapshot;if(!snap)return null;
    // A help asked right after a submission points at that submission's run (its execution), not at a practice.
    const eid=Chat02.tryId(n),all=[...(snap.attempts||[]),...(snap.try_attempts||[])],traceOf=a=>a&&Object.values(snap.traces||{}).find(t=>t.attempt_id===a.attempt_id);
    const att=all.find(a=>String(a.try_number)===String(n))||all.find(a=>traceOf(a)?.execution_id===eid);
    const trace=traceOf(att);
    const name=!att||att.try_number?`Practice ${n}`:`Submission ${att.index+1}`;
    const videos=(trace?.evidence||[]).filter(e=>e.mime_type?.startsWith('video/')&&e.media_url).map(e=>{const v=String(e.kind||'').replace(/^advisor_replay_?/,'')||'external';return {view:v,label:HINT_VIEW_LABEL[v]||v,url:e.media_url};})
      .sort((a,b)=>(a.view==='external'?0:1)-(b.view==='external'?0:1));
    let fail=null;try{fail=trace?operatorFailureTime(trace,true):null;}catch(_){fail=null;}
    const times=trace?.recording?.replay_timing?.frame_video_seconds,duration=Array.isArray(times)&&times.length?times[times.length-1]:null;
    const video=(trace?.evidence||[]).find(e=>/\/agent\/files\/replays\/(?:e\d+|x\d{4}-[1-9])\//.test(e.media_url||''));
    const mm=video&&/^(.*\/cells\/[a-f0-9]{64})\/agent\/files\/replays\/(e\d+|x(\d{4})-([1-9]))\//.exec(video.media_url);
    const base=mm?`${mm[1]}/agent/files/free-view/${mm[3]?`v${mm[3]}/scene-${Number(mm[4])+1}`:mm[2]}`:null;
    const t=(snap.agent?.tries||[]).find(x=>String(x.number)===String(n));
    // 11-29 (owner: "时间轴应该放在视频里，然后再下面标注关键错误的位置"): each refused or failed robot call, at its replay time,
    // for the marks under the editor's scrubber (close ones merged, at most 8).
    const errors=[];
    if(trace&&videos.length)for(const e of trace.events||[]){
      if(!codeFailed(e))continue;let at=null;try{at=replayTarget(e,trace.recording,true).seconds;}catch(_){at=null;}
      if(!Number.isFinite(at)||errors.some(x=>Math.abs(x.at-at)<0.75))continue;
      errors.push({at,refused:e.status!=='failed',why:shortWhy(codeWhy(e))});if(errors.length>=8)break;
    }
    return {tryNo:Number(n),name,executionId:eid,why:shortWhy(why||(att&&!att.try_number&&att.status==='failed'?'not solved':'')),fail:Number.isFinite(fail)?fail:null,duration:Number.isFinite(duration)&&duration>0?duration:null,
      errors,videos,freeView:base,frameAt:sec=>trace?freeViewFrame(trace,sec):null,noVideo:t?.no_video||''};
  }
  function hintTryOf(eid){const n=/^e(\d{6})$/.exec(String(eid||''))?.[1];if(!n)return null;const num=Number(n);for(const s of hintStretches()){const t=s.find(x=>Number(x.number)===num);if(t)return {t,stretch:s};}return {t:{number:num,ok:false,why:''},stretch:[]};}
  function helpFrame(eid){
    const hit=hintTryOf(eid);if(!hit)return null;
    const p=hintPractice(hit.t.number,hit.t.ok?'':hit.t.why);if(!p||!p.videos.length)return null;
    const at=p.fail!=null?p.fail:p.duration?Math.max(0,p.duration-0.5):0;
    return {url:p.videos[0].url,at:Math.round(at*10)/10,why:p.why,tryNo:p.tryNo,name:p.name,executionId:p.executionId};
  }
  function hintPracticesFor(eid){
    const hit=hintTryOf(eid);if(!hit)return [];
    const list=(hit.stretch.length?hit.stretch:[hit.t]).filter(t=>Number(t.number)<=Number(hit.t.number)).sort((a,b)=>a.number-b.number);
    return list.map(t=>hintPractice(t.number,t.ok?'':t.why)).filter(Boolean);
  }
  // 11-28 (owner, redesign idea 4): the robot's plan as a checklist, from the same code outline the replay panel shows
  // (code-outline/<e>.json, already cached for the page). Read for the newest practice with a recording: a line whose calls
  // all worked is done (✓), the first line with failures is where it is stuck (failed N of M), lines it never reached are grey.
  // The plan's open/closed choice is kept for every run (it is new on the first render, so the page's detail memory would close it).
  view.addEventListener('toggle',e=>{if(e.target.matches?.('[data-c2-plan]'))stored('attention.c2.plan',e.target.open?'open':null);},true);
  let livePlanStep=null,livePlanTimer=0;
  function scheduleLivePlan(){
    if(livePlanTimer)return;
    livePlanTimer=setTimeout(()=>{livePlanTimer=0;if(!currentSnapshot||!chatModel)return;
      const html=Chat02.planList(planFor(currentSnapshot,chatModel)),pin=view.querySelector('[data-c2-plan-pin]');
      if(pin){const open=pin.querySelector('[data-c2-plan]')?.open;pin.innerHTML=html;const d=pin.querySelector('[data-c2-plan]');if(d&&open)d.open=true;}
      else if(html){lastRendered='';render(currentSnapshot);}},700);
  }
  // The practice running now, when the live stream names it and the cell says it is executing that one.
  function livePlanFor(snap){
    const run=livePlanStep,executing=String(snap?.station?.camera_monitor_identity||'').split(':')[1];
    // Agent views may carry no files_base; the live stream's own address names the same cell.
    const cellUrl=/^(\/api\/dev-v2\/experiments\/devexp-[a-f0-9]{24}\/cells\/[a-f0-9]{64})\/live/.exec(String(snap?.station?.camera_state_url||''))?.[1];
    const base=snap.agent?.files_base||(cellUrl?`${cellUrl}/agent/files/`:null);
    if(!run||!executing||executing!==run.execution_id||!base)return null;
    const url=`${base}code-outline/${run.execution_id}.json`,got=codeOutlinesMap().get(url);
    if(!got){const entry={state:'loading',tries:0};codeOutlinesMap().set(url,entry);
      fetch(url,{credentials:'same-origin'}).then(r=>r.ok?r.json():Promise.reject(r.status)).then(v=>{entry.state='ok';entry.rows=v.rows||[];entry.pseudo=v.pseudo||null;entry.pseudoState=v.pseudo_state||'unavailable';entry.tools=v.tools||null;})
        .catch(()=>{if(entry.state!=='ok')entry.state='none';}).finally(()=>{if(entry.state==='ok')scheduleLivePlan();});
      return null;}
    if(got.state!=='ok')return null;
    const lines=codeLines(got);if(!lines.length)return null;
    const st=run.step,stack=st?[st.policy_line,...(Array.isArray(st.policy_stack)?st.policy_stack.slice(1):[])].filter(Number.isInteger):[];
    const at=stack.length?codeLineOf(lines,stack):-1,failed=!!st&&(['failed','blocked','rejected'].includes(st.status)||st.refused);
    // Every line up to the last finished one has run; that one failed if its call was refused or raised.
    const steps=Chat02.planSteps(lines.map((l,i)=>({row:i,text:l.text,calls:l.pseudo?null:(got.rows||[])[i]?.calls||[],pseudo:!!l.pseudo,moves:l.moves,depth:l.depth,kind:l.kind,
      n:i<=at?1:0,fail:failed&&i===at?1:0,first:i<=at?i:null})),{lined:true});
    if(!steps.length)return null;
    if(!steps.some(x=>x.state==='stuck')){const next=steps.find(x=>x.state==='todo');if(next)next.state='running';}
    const n=Number(run.execution_id.slice(1));
    // No number while it runs: the conversation numbers a practice only once its scenes are known.
    return {tryNo:n,source:'running now',rows:steps,live:true,closed:stored('attention.c2.plan')!=='open'};
  }
  // 11-29 (owner: between practices the plan showed an older practice): the plan of the practice that just ran is kept from its last
  // live state until a finished practice at least as new has its full result; a step still marked running then reads as not reached.
  let lastLivePlan=null;
  function planFor(snapshot,m){
    const live=livePlanFor(snapshot);
    if(live){lastLivePlan={key:snapshot?.run?.run_id||'',plan:live};return live;}
    const done=planFromFinished(snapshot,m),kept=lastLivePlan&&lastLivePlan.key===(snapshot?.run?.run_id||'')?lastLivePlan.plan:null;
    if(kept&&(!done||Number(done.tryNo)<Number(kept.tryNo)))
      return {...kept,live:false,source:'just ran',rows:kept.rows.map(r=>r.state==='running'?{...r,state:'todo'}:r),closed:stored('attention.c2.plan')!=='open'};
    return done;
  }
  function planFromFinished(snapshot,m){
    const snap=snapshot;if(!snap?.agent||!m)return null;
    const tries=[...m.attempts.flatMap(a=>a.practice||[]),...(m.current?.tries||[])].sort((a,b)=>b.number-a.number);
    const all=[...(snap.attempts||[]),...(snap.try_attempts||[])];
    for(const t of tries){
      const att=all.find(a=>String(a.try_number)===String(t.number));if(!att)continue;
      const trace=Object.values(snap.traces||{}).find(x=>x.attempt_id===att.attempt_id);if(!trace)continue;
      const url=codeOutlineUrl(snap,trace);if(!url)continue;
      const got=codeOutlinesMap().get(url);
      if(!got){
        const entry={state:'loading',tries:0};codeOutlinesMap().set(url,entry);
        fetch(url,{credentials:'same-origin'}).then(r=>r.ok?r.json():Promise.reject(r.status)).then(v=>{entry.state='ok';entry.rows=v.rows||[];entry.pseudo=v.pseudo||null;entry.pseudoState=v.pseudo_state||'unavailable';entry.tools=v.tools||null;})
          .catch(()=>{if(entry.state!=='ok')entry.state='none';}).finally(()=>{if(entry.state==='ok'){lastRendered='';render(currentSnapshot);}});
        return null;
      }
      if(got.state!=='ok')return null;
      const lines=codeLines(got);if(!lines.length)return null;
      const stats=lines.map(()=>null);
      (trace.events||[]).forEach((e,seq)=>{
        if(!Number.isInteger(e.policy_line)||['started','running'].includes(e.status))return;
        const stack=[e.policy_line,...(Array.isArray(e.policy_stack)?e.policy_stack.slice(1):[])].filter(Number.isInteger);
        const i=codeLineOf(lines,stack);if(i<0)return;const st=stats[i]||(stats[i]={n:0,fail:0,first:seq});st.n++;if(codeFailed(e))st.fail++;});
      // 11-29 (owner: "你的文字正常人难以听懂"): the code lines become 3-7 plain steps ("Look at the scene", "Find the drawer handle",
      // "Grip the handle"), a fixed mapping from the robot calls on each line (Chat02.planSteps, no model); ✓ and "failed N of M"
      // only when the run recorded which line each step ran on.
      const lined=codeLined(trace);
      const steps=Chat02.planSteps(lines.map((l,i)=>({row:i,text:l.text,calls:l.pseudo?null:(got.rows||[])[i]?.calls||[],pseudo:!!l.pseudo,moves:l.moves,depth:l.depth,kind:l.kind,n:stats[i]?.n||0,fail:stats[i]?.fail||0,first:stats[i]?stats[i].first:null})),{lined,max:m.wait?5:7});
      if(!steps.length)return null;
      // Named as the conversation names it: the practice's own number there, and its scene when it ran on several.
      return {tryNo:t.number,source:`Practice ${t.tryNo||t.number}${t.of>1?` · scene ${t.scene}`:''}`,rows:steps,closed:stored('attention.c2.plan')!=='open'};
    }
    return null;
  }
  const hintPicture=path=>/^data:image\//.test(String(path||''))?path:currentSnapshot?.dev_session?devFile(currentSnapshot.dev_session,'agent-view/'+path):null;
  function chatHelp(n){const m=chatModel;if(!m)return null;const k=Number(n);return k<=m.helps.length?m.helps[k-1]:demoHints[k-m.helps.length-1]||null;}
  function openHintEditor(eid,mode){
    if(typeof HintEditor==='undefined'||!chatModel)return;
    const snap=currentSnapshot,m=chatModel,wait=m.wait&&m.wait.execution_id===eid?m.wait:null,f=helpFrame(eid);
    const canSend=mode==='edit'&&wait&&(wait.demo||(snap.agent?.human_wait?.execution_id===eid&&!(root.dataset.remote==='1'&&snap.lobby?.mine!==true)));
    const known=m.helps.findIndex(h=>h.executionId===eid),n=wait?m.helps.length+1:known+1||m.helps.length+1;
    const at=f?f.at:0,draftKey='attention.agent-reply:'+eid;
    HintEditor.open({title:`Mark up · Help #${n}`,question:(wait?wait.question:m.helps[known]?.question)||'',deadline:canSend&&wait.deadline_at<Date.now()/1000+86400?wait.deadline_at:null,
      practices:hintPracticesFor(eid),start:{executionId:eid,at,start:Math.max(0,at-3),end:at+1},lookOnly:!canSend,text:canSend?stored(draftKey)||'':'',
      onText:v=>stored(draftKey,v),
      onSend:async(payload,extra)=>{
        if(wait.demo){
          // ?demo=wait: a sample only. The bubble is drawn here and nothing is sent.
          demoHints.push({human:true,sample:true,at:Date.now()/1000,hintNo:m.humanHints.length+demoHints.length+1,typed:payload.text.trim(),content:payload.text,question:wait.question,executionId:eid,
            hint:{anchor:payload.hint.anchor,marks:extra.marks,picture:payload.hint.image}});
          lastRendered='';render(currentSnapshot);return;
        }
        const response=await controlFetch(`/api/dev-v2/experiments/${encodeURIComponent(snap.dev_v2.experiment_id)}/help-reply`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cell:wait.cell,execution_id:eid,content:payload.text,hint:payload.hint})});
        const result=await response.json().catch(()=>({}));if(!response.ok)throw new Error(DEBUG_VIEW?(result.error||`HTTP ${response.status}`):plainError(result.error||`HTTP ${response.status}`));
        stored(draftKey,null);lastRendered='';await refresh();
      }});
  }
  // A frame card asks for the stop moment; a trimmed recording's last frames can be black, so a stop at its very end shows one second earlier.
  view.addEventListener('loadedmetadata',e=>{const v=e.target;if(!(v instanceof HTMLVideoElement)||!v.closest('.c2-frame,.c2-pin'))return;
    if(Number.isFinite(v.duration)&&v.currentTime>=v.duration-1)v.currentTime=Math.max(0,v.duration-1);},true);
  function openSentHint(n){
    const h=chatHelp(n);if(!h||!h.hint||typeof HintEditor==='undefined')return;
    const a=h.hint.anchor||{};
    HintEditor.open({title:`Your hint ${h.hintNo||''} · Help #${n}`,question:h.question||'',readOnly:true,practices:hintPracticesFor(a.execution_id),start:{executionId:a.execution_id,at:a.end,start:a.start,end:a.end},
      sent:{anchor:a,marks:h.hint.marks||[],picture:h.hint.picture?hintPicture(h.hint.picture):null,text:h.typed||''},onJump:()=>hintJump(n)});
  }
  // Jump: the replay opens on that practice at the hint's moment, paused, with the marked-up picture laid over its corner.
  let hintOverlay=null;
  function closeHintOverlay(){if(hintOverlay){cancelAnimationFrame(hintOverlay.raf);hintOverlay.el.remove();hintOverlay=null;}}
  function hintJump(n,playTry){
    const h=chatHelp(n);if(!h||!h.hint?.anchor)return;
    const a=h.hint.anchor;closeHintOverlay();
    if(playTry)playTry(a.practice);else view.querySelector(`.c2-try[data-c2-try="${a.practice}"]`)?.click();
    const until=Date.now()+6000;
    const seekWhenReady=()=>{const v=view.querySelector('#ab-history-replay');
      if(v&&v.readyState>=1){try{v.pause();v.currentTime=Math.min(a.start,(v.duration||1e9)-0.05);}catch(_){}return;}
      if(Date.now()<until)setTimeout(seekWhenReady,150);};
    setTimeout(seekWhenReady,250);
    const pic=h.hint.picture?hintPicture(h.hint.picture):null,el=document.createElement('div');
    el.className='he-replay';el.dataset.hintOverlay=String(n);el.setAttribute('role','status');
    el.innerHTML=`<div class="he-replay-head"><b>Hint ${esc(h.hintNo||'')} · ${esc(Chat02.momentText(a))}</b><span>${(h.hint.marks||[]).length?`${h.hint.marks.length} marks shown`:'words only'}</span><button type="button" aria-label="Hide the hint marks" data-hint-overlay-close>✕</button></div>${pic?`<button type="button" class="he-replay-pic" data-hint-view="${esc(n)}" aria-label="Open the hint again"><img src="${esc(pic)}" alt="Your marked-up picture"></button>`:''}${h.typed?`<p>${esc(h.typed)}</p>`:''}`;
    document.body.append(el);
    el.addEventListener('click',e=>{if(e.target.closest('[data-hint-overlay-close]'))closeHintOverlay();else if(e.target.closest('[data-hint-view]')){openSentHint(n);}});
    const place=()=>{const shown=[...view.querySelectorAll('[data-execution-viewer] .op-video,[data-execution-viewer] iframe')].find(x=>x.getBoundingClientRect().width>50),stage=shown||view.querySelector('[data-execution-viewer]');if(stage){const r=stage.getBoundingClientRect();el.style.left=`${Math.max(8,r.left+12)}px`;el.style.top=`${Math.max(76,r.top+12)}px`;el.hidden=r.bottom<90||r.top>innerHeight-60;}hintOverlay.raf=requestAnimationFrame(place);};
    hintOverlay={el,raf:0};place();
  }
  let peekTimer=0,peekFor=null;

  function closeTryPeek(){clearTimeout(peekTimer);peekFor=null;const box=document.querySelector('[data-try-peek]');if(box){box.querySelector('video')?.pause();box.remove();}}
  function openTryPeek(chip){
    const scene=chip.dataset.c2Scene,n=chip.dataset.c2Try,src=scene?scenePeekSource(scene):tryPeekSource(n);if(!src)return;
    const title=scene?(chip.textContent.replace(/[✓✕]/g,'').trim()||'Scene'):tryTitle(n);
    closeTryPeek();peekFor=chip;
    const box=document.createElement('div');box.className='c2-peek';box.dataset.tryPeek='';box.setAttribute('role','tooltip');
    const at=src.fail!=null?`${Math.floor(src.fail/60)}:${String(Math.floor(src.fail%60)).padStart(2,'0')}`:'';
    // A stop after the last saved frame has no time inside the video; the recording's end is then where it stopped.
    const where=at?` · ${src.stopped?'stopped':'event'} at ${at}`:src.stopped?' · where it stopped (end of recording)':' · its last moments';
    box.innerHTML=`<video muted playsinline preload="auto"></video><p><b>${esc(title)}</b> · ${esc(src.view)}${where} · ${src.fail!=null?`${PEEK_FRAMES} frames either side`:`last ${2*PEEK_FRAMES} frames`}</p>`;
    const video=box.querySelector('video');video.src=src.url;
    document.body.append(box);
    const r=chip.getBoundingClientRect(),w=320,h=box.offsetHeight||220;
    const left=Math.min(innerWidth-w-12,r.right+12),top=Math.max(12,Math.min(innerHeight-h-12,r.top+r.height/2-h/2));
    box.style.left=`${Math.max(12,left)}px`;box.style.top=`${top}px`;
    let from=0,to=Infinity;
    video.addEventListener('loadedmetadata',()=>{
      ({from,to}=peekWindow(src.times,src.fail,video.duration));
      if(!(to>from))to=from+0.4;
      video.currentTime=from;video.play().catch(()=>{});
    },{once:true});
    video.addEventListener('timeupdate',()=>{if(video.currentTime>=to-0.05||video.ended){video.currentTime=from;video.play().catch(()=>{});}});
    video.addEventListener('ended',()=>{video.currentTime=from;video.play().catch(()=>{});});
    requestAnimationFrame(()=>box.classList.add('on'));
  }
  {
    view.addEventListener('pointerover',e=>{
      if(e.pointerType!=='mouse')return;  // touch and pen: no hover, click opens the try as before
      const chip=e.target.closest?.('[data-c2-try],[data-c2-scene]');
      if(!chip){if(peekFor&&!e.target.closest?.('[data-try-peek]'))closeTryPeek();return;}
      if(chip===peekFor)return;
      clearTimeout(peekTimer);peekTimer=setTimeout(()=>{if(chip.isConnected&&chip.matches(':hover'))openTryPeek(chip);},180);
    });
    view.addEventListener('mouseleave',closeTryPeek);
    view.addEventListener('click',e=>{if(e.target.closest?.('[data-c2-try],[data-c2-scene]'))closeTryPeek();},true);
    globalThis.addEventListener?.('scroll',()=>{if(peekFor)closeTryPeek();},true);
  }
  // 11-20 (user: from the conversation it took two clicks): the mark is remembered, so the redraw that opening the
  // recording causes keeps it; marking a try clears the attempt mark and the reverse.
  // Opening any other replay ends the no-replay panel (a capture listener, so it runs before the click handlers that open it).
  view.addEventListener('click',e=>{if(noReplayFor.shown&&e.target.closest?.('[data-history-select],[data-attn-watch],[data-c2-attempt],[data-c2-scene],[data-operator-attempt],[data-try-watch],[data-feed-attempt]'))noReplayFor.shown=null;},true);
  // 11-27 (user): picking a practice or submission (in Conversation or anywhere) scrolls the timeline to it when it is off screen.
  function revealOnTimeline(el){const box=el?.closest('.op-attn-scroll');if(!box)return;const r=el.getBoundingClientRect(),b=box.getBoundingClientRect();
    if(r.left>=b.left+8&&r.right<=b.right-8)return;box.scrollLeft=Math.max(0,box.scrollLeft+(r.left+r.width/2)-(b.left+b.width/2));}
  // The pick usually redraws the timeline right away (and the redraw restores the old scroll), so look again after it.
  function revealSoon(sel){[0,150,600].forEach(ms=>setTimeout(()=>revealOnTimeline(view.querySelector(sel)),ms));}
  function chatMarkTry(n){const rid=currentSnapshot?.run?.run_id;if(rid){stored(`attention.flow-try:${rid}`,String(n));stored(`attention.flow-attempt:${rid}`,null);}view.querySelectorAll('.op-try-mark.selected,.op-attn-attempt.selected').forEach(g=>g.classList.remove('selected'));const sel=`.op-try-mark[data-try-number="${n}"]`;view.querySelector(sel)?.classList.add('selected');revealSoon(sel);}
  function chatMarkAttempt(id){const rid=currentSnapshot?.run?.run_id;if(!rid||!id)return;stored(`attention.flow-attempt:${rid}`,id);stored(`attention.flow-try:${rid}`,null);stored(`attention.try:${rid}`,null);view.querySelectorAll('.op-try-mark.selected,.op-attn-attempt.selected').forEach(g=>g.classList.remove('selected'));const sel=`.op-attn-attempt[data-attn-sel="${CSS.escape(id)}"]`;view.querySelector(sel)?.classList.add('selected');revealSoon(sel);}
  view.addEventListener('click',e=>{
    if(!view.querySelector('[data-c2-feed]'))return;
    const t=e.target;
    const tabButton=t.closest?.('[data-c2-tab],[data-c2-tab-open]');
    if(tabButton){e.preventDefault();chatTab=tabButton.dataset.c2Tab||tabButton.dataset.c2TabOpen;const panel=view.querySelector('[data-c2]');panel.dataset.tab=chatTab;
      if(root.classList.contains('c2-left')){leftTab=chatTab;applyLeft();return;}
      panel.querySelectorAll('[data-c2-tab]').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.c2Tab===chatTab)));
      if(panel.dataset.open!=='true')chatSetOpen(true);
      if(chatTab==='chat'&&chatPinned()){const feed=panel.querySelector('[data-c2-feed]');feed.scrollTop=feed.scrollHeight;}
      return;}
    const toggle=t.closest?.('[data-c2-toggle]');
    if(toggle){e.preventDefault();chatSetOpen(view.querySelector('[data-c2]').dataset.open!=='true');return;}
    // 11-18 (user): a try or an attempt — on the chart or in the panel — opens its video in 01 and plays it.
    const recordingOfTry=n=>[...(currentSnapshot?.attempts||[]),...(currentSnapshot?.try_attempts||[])].find(a=>String(a.try_number)===String(n))?.attempt_id;
    const attemptIdOf=n=>(currentSnapshot?.attempts||[]).find(a=>!a.try_number&&a.index+1===Number(n))?.attempt_id;
    const playAttempt=id=>{if(!id)return false;const pill=[...view.querySelectorAll('.op-pill-attempt[data-history-select]')].find(b=>b.dataset.historySelect===id);if(!pill)return false;pill.click();chatPlaySoon();return true;};
    // 11-24 (owner, devexp-916d…: Attempt 2's circle and the scene chips under both attempts did nothing): a run that died after a
    // submit has no version for it, so no attempt (and no pill, no scene strip) is built and the clicks above found nothing to press.
    // Now an attempt resolves to its replay, else to its submit execution's own recording; a scene opens its replay by id (it does not
    // need its attempt's strip); anything with nothing to play shows the no-replay panel. Never a dead click.
    const submitRecordingOf=n=>{const snap=currentSnapshot,a=snap?.agent;if(!a||typeof LiteModel==='undefined'||!LiteModel.agentFlow)return null;
      const exec=LiteModel.agentFlow(a,snap.dev_session?.versions||[]).attempts[Number(n)-1]?.submit?.execution_id;
      const t=exec&&(a.tries||[]).find(x=>x.execution_id===exec);return t?recordingOfTry(t.number)||null:null;};
    const attemptReplayOf=n=>attemptIdOf(n)||submitRecordingOf(n);
    const replayKnown=id=>[...(currentSnapshot?.attempts||[]),...(currentSnapshot?.try_attempts||[]),...(currentSnapshot?.scene_attempts||[])].some(a=>a.attempt_id===id);
    const openReplay=id=>{
      if(!id||!replayKnown(id))return false;
      if(noReplayFor.shown){noReplayFor.shown=null;}
      const button=[...view.querySelectorAll('[data-history-select]')].find(b=>b.dataset.historySelect===id);
      if(button)button.click();else{selectAgentAttempt(currentSnapshot,id);render(currentSnapshot);}
      view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start',behavior:'smooth'});chatPlaySoon();return true;};
    const attemptNo=id=>{const m=String(id||'').match(/^attempt:.*:(\d+)$/);return m?Number(m[1])+1:null;};
    const openAttempt=n=>{const id=attemptReplayOf(n);if(openReplay(id))return true;
      showNoReplay(n,{kind:'attempt',title:`Submission ${n}`,why:'The run stopped before this submission\'s recording was saved'});return false;};
    const openScene=(id,base,label)=>{const n=attemptNo(base);
      if(id===base)return n?openAttempt(n):false;
      if(openReplay(id))return true;
      const row=(currentSnapshot?.scene_attempts||[]).find(x=>x.attempt_id===id);
      showNoReplay(n||0,{kind:'scene',title:`Submission ${n||'?'} · ${label||'scene'}`,why:row?'No replay was saved for this scene':'This scene\'s record was not found'});return false;};
    // 11-24 (owner: the chat block jumped around): a try with no recording is marked on its chip and its timeline dot (dashed grey
    // circle, reason in the tooltip); clicking it shows the reason in the viewer. Nothing is ever inserted into a chip row.
    const playTry=n=>{const id=recordingOfTry(n);if(!id){showNoReplay(n);return false;}if(noReplayFor.shown){noReplayFor.shown=null;render(currentSnapshot);}if(!openTryRecording(id))return false;chatPlaySoon();return true;};
    // 11-28 (DIY hint): the frame card and the pen open the editor; a sent hint's chip (or its timeline mark) jumps the replay
    // there with the marks; its picture reopens the editor read-only.
    // 11-28 (redesign idea 4): a plan line opens that practice's replay at the moment the line ran (the code panel's own seek).
    const planRow=t.closest?.('[data-plan-try]');
    if(planRow){e.preventDefault();e.stopPropagation();const n=planRow.dataset.planTry,row=planRow.dataset.planRow;pickTryNumber(n,{toggle:false});chatMarkTry(n);playTry(n);
      const until=Date.now()+5000,seek=()=>{const el=view.querySelector(`[data-execution-viewer] .op-code-row[data-row="${row}"][role="button"]`);if(el){el.click();return;}if(Date.now()<until)setTimeout(seek,250);};setTimeout(seek,400);return;}
    const hintOpen=t.closest?.('[data-hint-open]');
    if(hintOpen){e.preventDefault();e.stopPropagation();openHintEditor(hintOpen.dataset.hintOpen,hintOpen.dataset.hintMode);return;}
    const hintView=t.closest?.('[data-hint-view]');
    if(hintView){e.preventDefault();e.stopPropagation();openSentHint(hintView.dataset.hintView);return;}
    const hintGo=t.closest?.('[data-hint-jump]');
    if(hintGo){e.preventDefault();e.stopPropagation();hintJump(hintGo.dataset.hintJump,playTry);return;}
    const hg=t.closest?.('[data-help-group]');
    if(hg){e.preventDefault();e.stopPropagation();openHelpGroup(hg);return;}
    const hrow=t.closest?.('.op-help-row[data-help-id]');
    if(hrow){e.preventDefault();e.stopPropagation();view.querySelector('.op-try-pop')?.remove();pickHelp(hrow.dataset.helpId,hrow.dataset.helpNumber);return;}
    const mark=t.closest?.('.op-try-link');
    if(mark){view.querySelector('.op-try-pop')?.remove();e.preventDefault();e.stopPropagation();chatMarkTry(mark.dataset.tryNumber);playTry(mark.dataset.tryNumber);showInConversation(`[data-feed-try-${mark.dataset.tryNumber}]`);return;}
    const help=t.closest?.('[data-attn-help]');
    if(help){const n=(help.getAttribute('aria-label')||'').match(/Help #(\d+)/)?.[1];if(n&&chatScrollTo(`[data-feed-help="${n}"]`)){e.preventDefault();e.stopPropagation();}return;}
    const att=t.closest?.('[data-attn-attempt]');
    if(att&&t.closest('.op-attn-scroll')){const rid=currentSnapshot?.run?.run_id,aid=attemptIdOf(att.dataset.attnAttempt)||`n:${att.dataset.attnAttempt}`;if(rid)chatMarkAttempt(aid);e.preventDefault();e.stopPropagation();openAttempt(att.dataset.attnAttempt);showInConversation(`[data-feed-attempt="${att.dataset.attnAttempt}"]`);return;}
    const sceneButton=t.closest?.('[data-c2-scene]');
    if(sceneButton){e.preventDefault();e.stopPropagation();const id=sceneButton.dataset.c2Scene,base=sceneButton.dataset.of;if(attemptIdOf(attemptNo(base)))chatMarkAttempt(base);
      openScene(id,base,sceneButton.textContent.replace(/[✓✕]/g,'').trim());return;}
    const tryButton=t.closest?.('[data-c2-try]');
    // 11-23 (user: chips 1 2 3 did nothing): a chip is the same as the try's dot, so it selects the try and opens its card
    // even when the try has no recording (those tries ended before the robot moved); the replay opens too when there is one.
    if(tryButton){e.preventDefault();pickTryNumber(tryButton.dataset.c2Try,{toggle:false});chatMarkTry(tryButton.dataset.c2Try);playTry(tryButton.dataset.c2Try);return;}
    const row=t.closest?.('.c2-row');
    if(row){const first=row.querySelector('[data-c2-try]');if(first){pickTryNumber(first.dataset.c2Try,{toggle:false});chatMarkTry(first.dataset.c2Try);playTry(first.dataset.c2Try);}return;}
    const card=t.closest?.('[data-feed-attempt]');
    if(card&&!t.closest('a,summary,details')){const watch=card.querySelector('[data-c2-attempt]');e.preventDefault();if(watch)chatMarkAttempt(watch.dataset.c2Attempt);else if(card.classList.contains('c2-msg'))chatMarkAttempt(attemptIdOf(card.dataset.feedAttempt)||`n:${card.dataset.feedAttempt}`);if(card.classList.contains('c2-msg'))openAttempt(card.dataset.feedAttempt);return;}
    if(t.closest?.('[data-c2-steer-send]')){e.preventDefault();sendSteer(false);return;}
    if(t.closest?.('[data-c2-steer-interrupt]')){e.preventDefault();sendSteer(true);return;}
    if(t.closest?.('[data-c2-thread-all]')){e.preventDefault();steerAll=true;lastRendered='';render(currentSnapshot);return;}
    if(t.closest?.('[data-c2-demo-send]')){const err=view.querySelector('[data-c2-demo-err]');if(err)err.textContent='This is a sample request, so nothing was sent.';}
  },true);
  // 11-18 (user: the 03 cards were too big for a dropdown): the same facts as a small list.
  function compactRunDetails(snapshot,settings,resources){
    const strip=html=>String(html||'').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
    const rows=[...String(settings).matchAll(/<div class="op-field[^"]*"><span>([^<]*)<\/span><b>([\s\S]*?)<\/b>(?:<small>([\s\S]*?)<\/small>)?/g)]
      .map(([,label,main,sub])=>`<div class="rd-row"><dt>${label}</dt><dd><b>${main}</b>${sub?`<small>${sub}</small>`:''}</dd></div>`).join('');
    const a=snapshot.agent,clock=t=>{const h=Math.floor(t/3600),m=Math.round(t%3600/60);return h?`${h} h ${m} min`:`${m} min`;};
    const budget=(label,used,limit,text)=>limit===null?`<div class="rd-row"><dt>${label}</dt><dd><b>${used} · no limit</b></dd></div>`:limit?`<div class="rd-row"><dt>${label}</dt><dd><b>${text||`${used} / ${limit}`}</b><i style="--p:${Math.min(100,used/limit*100)}%"></i></dd></div>`:'';
    const budgets=a?.limits?[budget('Versions',a.counts?.formal_versions??0,a.limits.formal_versions),budget('Practices',a.counts?.moving_executions??0,a.limits.moving_executions),
      budget('Probes',a.counts?.read_only_probes??0,a.limits.read_only_probes),budget('Help',a.counts?.help??0,a.limits.help),budget('Eval',a.counts?.eval_runs??0,a.limits.eval_runs),
      a.wall_limit?budget('Time',a.wall_seconds||0,a.wall_limit,`${clock(a.wall_seconds||0)} / ${clock(a.wall_limit)}`):''].join(''):'';
    const notes=[...String(resources).matchAll(/>((?:SDK description|Scene verification)[^<]*)</g)].map(m=>`<li>${m[1]}</li>`).join('');
    return `<h5>Setup</h5><dl>${rows}</dl>${budgets?`<h5>Used</h5><dl class="rd-budgets">${budgets}</dl>`:''}${notes?`<h5>Notes</h5><ul class="rd-notes">${notes}</ul>`:''}`;
  }
  function operatorThreeParts(regions,snapshot) {
    if(DEBUG_VIEW)return regions.join('');
    let [settings,overview,execution,request,resources]=regions;
    // A heading is one <div class="panel-title op-heading"> with no nested div; its question slot is the last <span>.
    const HEAD=/<div class="panel-title op-heading">[\s\S]*?<\/h3>([\s\S]*?)<\/div>/;
    const untitle=html=>html.replace(HEAD,'');
    const extra=html=>((html.match(HEAD)||[])[1]||'').replace(/^[\s\S]*<span>([\s\S]*)<\/span>$/,'$1');
    // The page title (task name, New run) is written in front of the setup section; it stays on top of the page.
    let title=(settings.match(/^<header class="op-page-title"[\s\S]*?<\/header>/)||[''])[0];
    settings=settings.slice(title.length);
    // 11-18 (user, ui改动 02): Stop / Pause / Resume control the whole run, so they sit beside the title's status.
    // The run-control note ("Paused · the run's time budget is not counting") becomes a short tag with the full text as its tooltip.
    const controls=(overview.match(/<div class="op-controls"[^>]*>[\s\S]*?<\/div>(?=<p data-picture-warning)/)||[''])[0];
    if(controls&&title){
      overview=overview.replace(controls,'');
      const inner=controls.replace(/^<div[^>]*>/,'').replace(/<\/div>$/,'').replace('<span class="op-controls-sp"></span>','')
        .replace(/<small data-run-control-note="([^"]*)">([^<]*)<\/small>/,(_,state,text)=>`<span class="op-title-dev op-run-note" data-run-control-note="${state}" title="${text}">${text.split(' · ')[0]}</span>`);
      if(inner.trim())title=title.replace(/<\/div><\/header>$/,`<span class="op-title-controls">${inner}</span></div></header>`);
    }
    const waiting=/data-state="waiting"/.test(request)&&/data-agent-reply|data-request-reply|<textarea/.test(request);
    const story=(overview.match(/<button type="button" class="op-agent-story-entry" data-agent-story-open>[\s\S]*?<\/button>/)||[''])[0];
    const replyExtra=waiting?extra(request):'';
    execution=execution.replace(operatorHeading('03','REPLAY &amp; ATTEMPTS',''),operatorHeading('01','REPLAY',''));
    // 11-12 (user): the attempt track sits on the heading's row, at its right, as in the Refine drawing.
    const replayHead=operatorHeading('01','REPLAY',''),track=(execution.match(/<nav class="ab-history-tabs op-tabs op-pills"[\s\S]*?<\/nav>/)||[''])[0];
    if(track&&execution.includes(replayHead+track))execution=execution.replace(replayHead+track,`<div class="op-heading-row">${replayHead}${track}</div>`);
    const chat=chatSection(snapshot,!DEBUG_VIEW&&title?compactRunDetails(snapshot,settings,resources):'');
    // 11-18 (user, b1 test): no "01 REPLAY" heading or frame. The attention block (four numbers + attempt / try / Help flow) moves
    // to the top of the replay, and its attempt circles replace the attempt pills (kept in the DOM, hidden, so keys and bindings still work).
    let b1=false;
    if(title&&chat){
      const takeBlock=(html,open)=>{const i=html.indexOf(open);if(i<0)return null;const re=/<(\/?)div\b/g;re.lastIndex=i;let depth=0,m;
        while((m=re.exec(html))){depth+=m[1]?-1:1;if(depth===0){const end=html.indexOf('>',m.index)+1;return {block:html.slice(i,end),rest:html.slice(0,i)+html.slice(end)};}}return null;};
      const took=takeBlock(overview,'<div class="op-attention"');
      if(took){
        const row=`<div class="op-heading-row">${replayHead}${track}</div>`;
        overview=took.rest;b1=true;
        execution=(execution.includes(row)?execution.replace(row,`<div class="op-b1-top">${took.block}</div><div class="op-heading-row op-b1-hide">${track}</div>`):execution.replace(replayHead,`<div class="op-b1-top">${took.block}</div>`))
          .replace('<section class="panel ab-execution-viewer"','<section class="panel ab-execution-viewer" data-b1="1"');
        // the camera tabs sit on top of the video column, not in a full-width row of their own
        execution=execution.replace(/(<div class="ab-camera-views"[\s\S]*?<\/div>)(<div class="ab-viewer-layout"><div class="ab-viewer-media">)/,'$2$1');
      }
    }
    const progress=`<section class="panel op-part op-progress-help${chat?' op-has-chat':''}"${b1?' data-b1="1"':''} data-part="progress" data-waiting="${waiting}" aria-label="Progress and help">${b1&&!waiting?'':operatorHeading('02',`HUMAN ATTENTION${waiting?' <em class="op-your-move">YOUR MOVE</em>':''}`,`${!snapshot||isTerminal(snapshot)?'':'<span data-sound-slot></span>'}${replyExtra}${chat?'':story}`)}${chat?`${untitle(overview)}${waiting?'':untitle(request)}${reuseConfirm(snapshot)}`:`${waiting?untitle(request)+untitle(overview):untitle(overview)+untitle(request)}${agentMemoryUse(snapshot)}${reuseConfirm(snapshot)}`}</section>`;
    const setup=`<section class="panel op-part op-setup-resources" data-part="setup" aria-label="Setup and resources">${operatorHeading('03','SETUP &amp; RESOURCES','')}<div class="op-part-cols">${untitle(settings)}${untitle(resources)}</div></section>`;
    // 11-18 (user, 03 split): no Setup & resources section; the same content opens from ⓘ Run details beside the title.
    // With the right panel, ⓘ Details opens its Details tab; without it (older runs) a small popover.
    // 11-25 (user): with the left column, its Details tab is the way in; no ⓘ Details button in the header.
    if(title){const details=chat?'':`<details class="op-run-details" data-run-details><summary title="Setup and resources of this run"><span aria-hidden="true">ⓘ</span> Details</summary><div class="op-run-details-body">${compactRunDetails(snapshot,settings,resources)}</div></details>`;
      return title.replace(/<\/div><\/header>$/,`${details}</div></header>`)+execution+progress+chat;}
    return title+execution+progress+setup+chat;
  }
  function workspaceHTML(snapshot,chosen) {
    // One-call keeps the original five-module content (11-10: shown in three parts).
    if(!snapshot.agent)return `${operatorThreeParts([runSettings(snapshot),runOverview(snapshot),executionViewer(snapshot),requestPanel(snapshot,chosen),resourceDetails(snapshot)],snapshot)}<p class="minor" id="ab-live-message" aria-live="polite"></p>`;
    const append=(html,extra)=>{const end=html.lastIndexOf('</section>');return html.slice(0,end)+extra+html.slice(end);};
    const regions=[runSettings(snapshot),runOverview(snapshot),executionViewer(snapshot),requestPanel(snapshot,chosen),resourceDetails(snapshot)];
      if(snapshot.memory_visibility==='validation_override')regions[0]=append(regions[0],'<p data-memory-visibility>Memory visibility override · validation</p>');
    if(snapshot.agent){
      // Agent runs record their own models; the one-call card text above assumes gpt-6-astra (10-30).
      if(snapshot.agent.eval_model)regions[0]=regions[0].replace(/(<span>Eval agent<\/span><b>)[^<]*(<\/b>)/,(_,a,b)=>`${a}${esc(snapshot.agent.eval_model)}${b}`);
      if(snapshot.agent.advisor_model)regions[0]=regions[0].replace('an automatic advisor answers',`an automatic advisor answers · ${esc(snapshot.agent.advisor_model)}`);
      if(snapshot.lobby)regions[0]=Lobby.setupForOthers(snapshot,regions[0]);
      regions[1]=regions[1].replace('</h3><span>', '</h3><button type="button" class="op-agent-story-entry" data-agent-story-open>See the full story <span aria-hidden="true">→</span></button><span>');
      regions[1]=append(regions[1],agentFullStory(snapshot));
      regions[3]=regions[3].replace('This run has ended. Recorded work and replies remain available.','This run has ended. The help the robot received is listed below.');
      // 11-10 run page: no download link on an Agent run (user); the report stays at /api/dev-v2/experiments/<id>/report.
      regions[4]=regions[4].replace(/<a href="[^"]*\/export\.csv"[^>]*>Download data \(CSV\)<\/a>/,'');
    }
    return operatorThreeParts(regions,snapshot)+'<p class="minor" id="ab-live-message" aria-live="polite"></p>';
  }
  // 11-24 (a run's page froze: nothing answered until a reload): render() sets the page HTML and then binds everything in one long run of
  // statements, so one exception left every later handler unbound. Each bind/refresh step is now its own: a failing one is logged with its
  // name and noted on the page, and the rest still runs.
  const renderStepErrors=new Map();
  function step(name,fn){
    try{fn();}
    catch(error){
      console.error('[attention] render failed',name,error);
      renderStepErrors.set(name,String(error&&error.message||error));
      try{
        let note=view.querySelector('[data-render-step-error]');
        if(!note){note=document.createElement('p');note.className='minor';note.dataset.renderStepError='';note.setAttribute('role','status');view.append(note);}
        note.textContent=`Part of this page could not be drawn (${[...renderStepErrors.keys()].join(', ')}). The rest works; reload if something does not respond.`;
      }catch(_){}
    }
  }
  function render(snapshot) {
    renderStepErrors.clear();
    if(snapshot?.agent&&snapshot.run?.run_id)pickLatestOnEntry(snapshot);
    stopGuidancePreview(); activeGuidancePreview = null;
    Lobby.beforeRender(view);
    if(snapshot.dev_v2)snapshot.lobby=Lobby.card(snapshot.dev_v2.experiment_id)||undefined;
    Lobby.markView(snapshot);
    const devDraft=view.querySelector('[data-dev-guidance] textarea,[data-agent-reply] textarea,[data-c2-steer-input]');
    const devDraftFocus=devDraft&&document.activeElement===devDraft?[devDraft.selectionStart,devDraft.selectionEnd,devDraft.selectionDirection]:null;
    const previousRun = currentSnapshot?.run?.run_id;
    const overviewFocus=document.activeElement?.hasAttribute("data-overview-toggle")?"[data-overview-toggle]":document.activeElement?.hasAttribute("data-overview-drag")?"[data-overview-drag]":null;
    const activeGraph=document.activeElement;
    const graphFocus=activeGraph?.dataset.flowId?['data-flow-id',activeGraph.dataset.flowId]:
      activeGraph?.dataset.skillNode?['data-skill-node',activeGraph.dataset.skillNode]:null;
    const graphScroll = [...view.querySelectorAll('.ab-flow-scroll')].map(e=>[e.scrollLeft,e.scrollTop]);
    const attentionScroll=view.querySelector('.op-attn-scroll')?.scrollLeft||0;
    const attentionFocus=activeGraph?.dataset.attnHelp?['data-attn-help',activeGraph.dataset.attnHelp]:
      activeGraph?.dataset.attnFilter?['data-attn-filter',activeGraph.dataset.attnFilter]:null;
    const expandedDetails = [...view.querySelectorAll('[data-persist-detail][open]')].map(e => e.dataset.persistDetail);
    const focusedDetail = view.contains(document.activeElement) && document.activeElement?.tagName === 'SUMMARY'
      ? detailIdentity(document.activeElement.parentElement) : null;
    const oldInput = view.querySelector('#ab-hint-content');
    if (oldInput?.dataset.draftKey) {
      draftCache.set(oldInput.dataset.draftKey, oldInput.value);
      stored(oldInput.dataset.draftKey, oldInput.value);
    }
    const hintSelectFocus=document.activeElement?.matches?.('[data-hint-arm],[data-hint-phase]')
      ? document.activeElement.hasAttribute('data-hint-arm')?'arm':'phase':null;
    const focused = document.activeElement === oldInput && oldInput;
    const selection = focused ? [oldInput.selectionStart, oldInput.selectionEnd, oldInput.selectionDirection]
      : deferredSelection && deferredSelection.key === oldInput?.dataset.draftKey ? deferredSelection.range : null;
    deferredSelection = null;
    const expandedEvents = [...view.querySelectorAll('[data-history-event][open]')].map(e => e.querySelector('summary')?.textContent);
    const expandedBudgetRun = view.querySelector('[data-budget-history][open]')?.dataset.budgetRun;
    const expandedEvalRun = view.querySelector('[data-eval-details][open]')?.dataset.evalRun;
    saveReplayPositions();
    const videos = new Map([...view.querySelectorAll('video')].map(video => [video.dataset.replayKey, video]));
    const previousPreview = view.querySelector('#ab-camera-frame[data-live-stream-key]');
    currentSnapshot = snapshot;
    updateMemoryLink(snapshot);
    // The comparison caveat is for the lab; on Remote every run is a test run, so the tag says nothing a visitor can use.
    devTag.hidden = !snapshot.dev_session || DEBUG_VIEW || root.dataset.remote==='1';
    renderSidebar();
    const run = snapshot.run;
    const savedRun=previousRun!==run.run_id?runViewState.get(run.run_id):null;
    if(savedRun?.request)selectedRequest=savedRun.request;
    const sortedRequests = [...snapshot.requests].sort((a, b) => Number(b.created_at) - Number(a.created_at));
    if (!sortedRequests.some(item => item.request_id === selectedRequest)) {
      selectedRequest = sortedRequests.find(item => item.state === 'pending')?.request_id || sortedRequests[0]?.request_id || null;
    }
    const active = actionableRequests(snapshot);
    const chosen = active.find(item => item.request_id === selectedRequest) || active[0];
    // 11-22 (user): a manager viewing another run has controls, so omit the watch-only banner.
    const html = workspaceHTML(snapshot,chosen), banner = snapshot.lobby?.real&&snapshot.lobby.manage&&!snapshot.lobby.mine?'':Lobby.banner(snapshot,taskName) || '';
    // An Agent run's poll often changes nothing on the page (a quota timestamp, say). Leave the page alone then.
    // An empty lastRendered means an action asked for a redraw, to reset what it disabled.
    const clock = /(<em data-count-to=")[\d.]+(" data-count-seconds="1">)([^<]*)(<\/em>)/g;
    // Counters move on every reach check (about every 12 s): the resource meters and the counts inside the
    // full-story dialog. Redrawing the whole page for that reloaded the replay video (a black flash) and lost
    // the scroll place, so those pieces are compared on their own and patched in place.
    const PATCHED='[data-dev-budget-key],dialog.op-agent-story';
    let parts=null, rest=html;
    try{
      const sheet=document.createElement('template');sheet.innerHTML=html;
      const found=[...sheet.content.querySelectorAll(PATCHED)];
      parts=found.map(e=>e.innerHTML);found.forEach(e=>{e.innerHTML='';});rest=sheet.innerHTML;
    }catch(_){parts=null;rest=html;}
    const drawn = rest.replace(clock,'$1$2$4')+banner+JSON.stringify(snapshot.dev_v2?.planner||null);
    if (snapshot.agent && lastRendered && previousRun === run.run_id && drawn === lastDrawn) {
      const shown=parts?[...view.querySelectorAll(PATCHED)]:[];
      if(parts&&lastParts&&shown.length===parts.length)shown.forEach((el,i)=>{
        if(parts[i].replace(clock,'$1$2$4')===lastParts[i].replace(clock,'$1$2$4'))return;  // a ticking clock is patched below
        const at=el.scrollTop;el.innerHTML=parts[i];el.scrollTop=at;
        if(el.agentStoryClose)el.querySelector('[data-agent-story-close]')?.addEventListener('click',el.agentStoryClose);
      });
      lastParts=parts;
      const times=[...html.matchAll(clock)].map(row=>row[3]);
      view.querySelectorAll('em[data-count-seconds="1"]').forEach((el,index)=>{if(times[index]!=null)el.textContent=times[index];});
      refreshAttemptDag(snapshot);refreshFlowDetail(snapshot);refreshMoreDialog();
      return;
    }
    lastDrawn = drawn; lastParts = parts;
    const scrolled = [...view.querySelectorAll('[data-core-region] *')].filter(e=>e.scrollTop||e.scrollLeft).map(e=>[e.className,e.scrollTop,e.scrollLeft]);
    const previousHeld = view.querySelector('img[data-held-frame]');
    // Panels rise in when the page opens, not on every redraw.
    if(previousRun)view.setAttribute('data-settled','');
    // A redraw of the same run must not move the reader: hold the page's height while the content is swapped
    // (a replay video is re-attached a moment later) and put the scroll place back.
    if(previousRun===run.run_id){
      const pageY=window.scrollY;view.style.minHeight=view.offsetHeight+'px';
      requestAnimationFrame(()=>{view.style.minHeight='';if(Math.abs(window.scrollY-pageY)>1)window.scrollTo(0,pageY);});
    }
    const oldFeed=view.querySelector('[data-c2-feed]'),feedState=oldFeed?{top:oldFeed.scrollTop,bottom:oldFeed.scrollHeight-oldFeed.scrollTop-oldFeed.clientHeight<40}:null;
    view.innerHTML = html;
    step('chat position',()=>{const feed=view.querySelector('[data-c2-feed]');if(feed)feed.scrollTop=chatPinned()||!feedState||feedState.bottom?feed.scrollHeight:feedState.top;chatLayout();});
    view.querySelector('[data-sound-slot]')?.remove();  // 11-25: the bell is in the top bar
    if(banner)view.insertAdjacentHTML('afterbegin',banner);
    // 11-26 (user): whose run / Read-only sits right of the main title, not in the top bar.
    {const ro=view.querySelector(':scope>[data-lobby-readonly]'),h1=view.querySelector('[data-page-title] h1');
      if(ro&&h1){ro.classList.add('lb-readonly-by-title');h1.after(ro);h1.parentElement.classList.add('op-title-with-ro');}}
    {const held=view.querySelector('img[data-held-frame]');if(held&&previousHeld&&held.getAttribute('src')===previousHeld.getAttribute('src'))held.replaceWith(previousHeld);}
    step('bindAttentionEfficiency',()=>bindAttentionEfficiency(snapshot));
    if(snapshot.agent)step('bindAgentStory',()=>bindAgentStory(snapshot));
    const requestRegion=view.querySelector('[data-core-region="request"]');
    if(requestRegion){requestRegion.id='request';requestRegion.tabIndex=-1;}
    step('updateWaitCountdown',()=>updateWaitCountdown());
    if(snapshot.dev_v2?.planner){
      const region=view.querySelector('[data-core-region="request"]');
      region?.insertAdjacentHTML('beforeend',plannerPanel(snapshot));
      const pending=snapshot.dev_v2.planner.requests.some(r=>r.request_type==='approval'&&r.state==='waiting');
      if(pending&&region){region.dataset.state='waiting';const action=region.querySelector('.op-action');if(action){action.className='op-action need';action.innerHTML='<h4>A robot action needs your decision</h4><p>Review the exact source and bounded permission below. Recorded public preparation is available below; the action remains blocked.</p>';}}
    }
    step('bindAttentionPanels',()=>bindAttentionPanels(snapshot, chosen));
    step('bindPlanner',()=>bindPlanner(snapshot));
    step('mountPolicyController',()=>mountPolicyController());
    if (snapshot.dev_session) view.querySelector('[data-execution-viewer]').insertAdjacentHTML('beforeend',`${DEBUG_VIEW ? devVersionHistory(snapshot.dev_session) : ''}`);
    if (previousRun === run.run_id) view.querySelectorAll('.ab-flow-scroll').forEach((e,i)=>{if(graphScroll[i]){e.scrollLeft=graphScroll[i][0];e.scrollTop=graphScroll[i][1];}});
    if(previousRun===run.run_id){
      const strip=view.querySelector('.op-attn-scroll');if(strip)strip.scrollLeft=attentionScroll;
      if(attentionFocus)[...view.querySelectorAll(`[${attentionFocus[0]}]`)].find(e=>e.getAttribute(attentionFocus[0])===attentionFocus[1])?.focus({preventScroll:true});
    }
    step('bindTaskFlow',()=>bindTaskFlow(snapshot));
    view.querySelectorAll('[data-operator-attempt]').forEach(button=>button.addEventListener('click',()=>{selectAgentAttempt(snapshot,button.dataset.operatorAttempt);stored(`attention.history:${snapshot.run.run_id}`,button.dataset.operatorAttempt);render(currentSnapshot);view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}));
    view.querySelectorAll('[data-operator-help]').forEach(button=>button.addEventListener('click',()=>view.querySelector('[data-core-region="request"]')?.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'})));
    if(previousRun===run.run_id&&graphFocus) {
      [...view.querySelectorAll(`[${graphFocus[0]}]`)].find(e=>e.getAttribute(graphFocus[0])===graphFocus[1])?.focus({preventScroll:true});
    }
    if (previousRun === run.run_id) view.querySelectorAll('[data-persist-detail]').forEach(e => {
      e.open = expandedDetails.includes(e.dataset.persistDetail);
    });
    view.querySelectorAll('[data-history-event]').forEach(e => { if (expandedEvents.includes(e.querySelector('summary')?.textContent)) e.open = true; });
    if (expandedBudgetRun === run.run_id) {
      const budgetDetails = view.querySelector('[data-budget-history]');
      if (budgetDetails) budgetDetails.open = true;
    }
    if (expandedEvalRun === run.run_id) {
      const evalDetails = view.querySelector('[data-eval-details]');
      if (evalDetails) evalDetails.open = true;
    }
    if (previousRun === run.run_id && focusedDetail) {
      [...view.querySelectorAll('details')].find(e => detailIdentity(e) === focusedDetail)?.querySelector(':scope > summary')?.focus({preventScroll:true});
    }
    const input = view.querySelector('#ab-hint-content');
    if (input && chosen) {
      const key = `attention.draft:${run.run_id}:${chosen.request_id}`;
      input.dataset.draftKey = key;
      input.value = draftCache.get(key) ?? stored(key) ?? '';
      input.addEventListener('input', () => { draftCache.set(key, input.value); stored(key, input.value); });
      for (const part of ['arm','phase']) {
        const select = view.querySelector(`[data-hint-${part}]`);if(!select)continue;
        const scopeKey=key+':scope:'+part, saved=stored(scopeKey);if(saved)select.value=saved;
        select.addEventListener('change',()=>stored(scopeKey,select.value));
      }
      if (selection && oldInput.dataset.draftKey === key) { input.focus(); input.setSelectionRange(...selection); }
      if(savedRun?.hint?.key===key){input.value=savedRun.hint.value;input.setSelectionRange(...savedRun.hint.range);if(savedRun.hint.focused)input.focus({preventScroll:true});}
      if(hintSelectFocus&&oldInput?.dataset.draftKey===key&&previousRun===run.run_id)view.querySelector(`[data-hint-${hintSelectFocus}]`)?.focus({preventScroll:true});
      bindGuidancePreview(snapshot,chosen,input);
    }
    view.querySelectorAll('[data-hint-preset]').forEach(button => button.addEventListener('click', () => {
      const draft = input || view.querySelector('[data-dev-guidance] textarea,[data-agent-reply] textarea');
      if (!draft) return;
      draft.value = button.dataset.presetText;
      draft.dispatchEvent(new Event('input', {bubbles:true}));
      draft.focus();
    }));
    const drawnKeys=new Set([...view.querySelectorAll('video')].map(v=>v.dataset.replayKey));
    const replaySlots=[...videos.values()].filter(v=>v.hasAttribute('data-history-replay')&&!drawnKeys.has(v.dataset.replayKey));
    view.querySelectorAll('video').forEach(video => {
      const previous = videos.get(video.dataset.replayKey);
      // 11-24 (user: a black flash on every try/attempt pick): another try's replay reuses the replay <video> already on
      // screen; only its source changes, and its last frame stays up until the new recording has a picture.
      if (!previous) { if (video.hasAttribute('data-history-replay')) swapReplayVideo(video, replaySlots); return; }
      {
        if(previous.getAttribute('src')!==video.getAttribute('src')) {
          const time=previous.currentTime, paused=previous.paused, rate=previous.playbackRate;
          const selected=replaySelections.get(previous.dataset.replayKey);
          replaySelections.set(previous.dataset.replayKey,{...(selected||{}),seconds:time,pending:true,mode:selected?.mode||'cursor'});
          previous.dataset.replayRestoring='true';
          previous.pause(); previous.src=video.getAttribute('src'); previous.load(); previous.playbackRate=rate;
          const expected=previous.src;
          previous.addEventListener('seeked',()=>{if(previous.src===expected&&!paused)previous.play().catch(()=>{});},{once:true});
        }
        video.replaceWith(previous);
      }
    });
    for(const previous of videos.values())if(!previous.isConnected)previous.pause();
    step('bindReplayTimeline',()=>bindReplayTimeline(snapshot));
    step('bindIndustrialReplayControls',()=>bindIndustrialReplayControls());
    step('bindOperatorPresentation',()=>bindOperatorPresentation());
    step('bindTrim',()=>bindTrim(snapshot));
    step('bindSelectedMomentControls',()=>bindSelectedMomentControls(snapshot));
    step('bindOperatorEnhancements',()=>bindOperatorEnhancements(snapshot,previousRun!==run.run_id));
    const replayForPolicy=view.querySelector('video[data-history-replay]');if(replayForPolicy)updateReplayPolicy(snapshot,replayForPolicy);
    view.querySelectorAll('[data-policy-marker-seconds]').forEach(b=>b.addEventListener('click',()=>{const v=view.querySelector('video[data-history-replay]');if(v&&b.dataset.policyMarkerSeconds!==''){v.pause();v.currentTime=Number(b.dataset.policyMarkerSeconds);}}));
    view.querySelectorAll('[data-free-view]').forEach(button=>button.addEventListener('click',()=>openInlineFreeView(button.dataset.freeView,attemptLabelNow(button))));
    view.querySelectorAll('[data-camera-view]').forEach(button=>{
      button.addEventListener('pointerdown',event=>event.preventDefault());
      button.addEventListener('click',()=>{closeInlineFreeView();cameraChoices.set(cameraContext(snapshot),button.dataset.cameraView);render(snapshot);});
    });
    step('keepInlineFreeView',()=>keepInlineFreeView());
    step('openDefaultFreeView',()=>openDefaultFreeView(snapshot));
    view.querySelector('[data-overview-open-sidebar]')?.addEventListener('click',()=>{sidebarOpen=true;sidebarLayout();});
    step('bindDevGuidance',()=>bindDevGuidance(snapshot));
    step('bindAgentReply',()=>bindAgentReply(snapshot));
    step('bindAgentHistory',()=>bindAgentHistory(snapshot));
    step('syncHelpAlert',()=>syncHelpAlert());
    if(devDraftFocus){const input=view.querySelector('[data-dev-guidance] textarea,[data-agent-reply] textarea,[data-c2-steer-input]');if(input){input.focus({preventScroll:true});input.setSelectionRange(...devDraftFocus);}}
    if(previousRun===run.run_id)for(const [name,top,left] of scrolled){const box=[...view.querySelectorAll('[data-core-region] *')].find(e=>e.className===name);if(box){box.scrollTop=top;box.scrollLeft=left;}}
    step('refreshAttemptDag',()=>refreshAttemptDag(snapshot));
    step('refreshFlowDetail',()=>refreshFlowDetail(snapshot));
    step('refreshMoreDialog',()=>refreshMoreDialog());
    if (chosen && pendingControls.has(chosen.request_id)) view.querySelectorAll('[data-respond], [data-defer-request], [data-cancel-request]').forEach(button => { button.disabled = true; });
    view.querySelector('#ab-live-run')?.addEventListener('change' , event => {
      dismissRequestAlert();
      selectedRun = event.target.value;
      selectedRequest = null;
      const url = new URL(location.href);
      url.searchParams.set('run', selectedRun);
      history.replaceState(null, '', url);
      lastRendered = '';
      refresh();
    });

    view.querySelector('[data-answer-current]')?.addEventListener('click', event => {
      selectedRequest = event.currentTarget.dataset.answerCurrent;
      render(currentSnapshot);
      const input = view.querySelector('#ab-hint-content');
      view.querySelector('.detail')?.scrollIntoView({block:'start'});
      input?.focus({preventScroll:true});
    });

    step('bindHistorySelection',()=>bindHistorySelection(snapshot));
    step('Lobby.bindHelp',()=>Lobby.bindHelp(view,snapshot));step('Lobby.bindBanner',()=>Lobby.bindBanner(view));
    view.querySelectorAll('video[data-held-video]').forEach(video => {
      if(video.dataset.seeking)return;video.dataset.seeking='1';
      const toEnd=()=>{video.currentTime=Math.max(0,video.duration-.05);};
      if(video.readyState>=1)toEnd();else video.addEventListener('loadedmetadata',toEnd,{once:true});
    });
    view.querySelectorAll('video[data-starting-video]').forEach(video => {
      const holdFirstFrame = () => { video.pause(); video.currentTime = 0; };
      video.addEventListener('loadedmetadata', holdFirstFrame, {once:true});
      video.addEventListener('loadeddata', () => video.pause());
      if (video.readyState >= 1) holdFirstFrame();
    });
    view.querySelectorAll('[data-request-replay]').forEach(link => link.addEventListener('click', event => {
      event.preventDefault();
      const attemptId = link.dataset.replayAttempt;
      if (!snapshot.attempts.some(a => a.attempt_id === attemptId)) return;
      stored(`attention.history:${run.run_id}`, attemptId);
      const index = Number(link.dataset.requestReplay);
      render(currentSnapshot);
      view.querySelector(`[data-execution-viewer] summary[data-replay-event="${index}"]`)?.click();
      view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
    }));
    const placeholder = view.querySelector('#ab-camera-frame[data-live-stream-key]');
    if (previousPreview && placeholder?.dataset.liveStreamKey === previousPreview.dataset.liveStreamKey) {
      placeholder.replaceWith(previousPreview);
    } else {
      if (previousPreview) stopPreviewFrames(previousPreview);
      if (placeholder) startPreviewFrames(placeholder, snapshot.station, previewKey(snapshot));
    }
    const cameraFrame = view.querySelector('#ab-camera-frame');
    const resolution = view.querySelector('[data-camera-resolution]');
    const updateResolution = () => {
      if (resolution && cameraFrame?.naturalWidth) resolution.textContent = cameraFrame.dataset.liveStreamKey
        ? `Source resolution ${cameraFrame.naturalWidth} × ${cameraFrame.naturalHeight} · live JPEG preview`
        : `Source resolution ${cameraFrame.naturalWidth} × ${cameraFrame.naturalHeight}${cameraFrame.naturalWidth < 1920 || cameraFrame.naturalHeight < 1080 ? ' · recorded below 1080p' : ' · 1080p or higher'}`;
      if (cameraFrame?.naturalWidth && cameraFrame.naturalWidth < 512) cameraFrame.style.maxWidth = `${Math.max(256, cameraFrame.naturalWidth)}px`;
    };
    // Reused stream elements keep one pair of listeners across snapshot renders.
    if (cameraFrame) {
      cameraFrame.onload = () => {
        updateResolution(); cameraFrame.dataset.streamError = 'false';
      };
      cameraFrame.onerror = () => {
        cameraFrame.dataset.streamError = 'true';
        if (cameraFrame.dataset.liveStreamKey) {cameraFrame.hidden = !cameraFrame.naturalWidth; showPreviewState();}
        else if (resolution) resolution.textContent = 'Saved camera image unavailable';
      };
    }
    updateResolution(); showPreviewState();
    view.querySelectorAll('[data-history-image]').forEach(image => {
      const update = () => {
        if (!image.naturalWidth) return;
        const caption = image.parentElement.querySelector('[data-media-resolution]');
        if (caption) caption.textContent = ` · source ${image.naturalWidth} × ${image.naturalHeight}`;
        if (image.naturalWidth < 512) image.style.maxWidth = `${Math.max(256, image.naturalWidth)}px`;
      };
      image.addEventListener('load', update); update();
    });

    view.querySelectorAll('[data-live-request]').forEach(button => button.addEventListener('click', () => {
      selectedRequest = button.dataset.liveRequest;
      render(currentSnapshot);
    }));
    view.querySelectorAll('[data-respond]').forEach(button => button.addEventListener('click', async () => {
      if (pendingControls.has(chosen.request_id)) return;
      pendingControls.add(chosen.request_id);
      const decision = button.dataset.respond;
      const payload = decision === 'hint'
        ? {content: view.querySelector('#ab-hint-content')?.value || ''}
        : {decision};
      if (decision === 'hint' && run.robot?.execution_arm === 'both') payload.guidance_scope = {arm:view.querySelector('[data-hint-arm]').value,phase:view.querySelector('[data-hint-phase]').value,attempt_id:chosen.attempt_id};
      button.disabled = true;
      try {
        const response = await controlFetch(`/api/requests/${encodeURIComponent(chosen.request_id)}/respond`, {
          method: 'POST', headers: {'Content-Type':'application/json',
            'X-Attention-Token': root.dataset.controlToken || ''},
          body: JSON.stringify(payload),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        submissionReceipts.set(`${run.run_id}:${chosen.request_id}`, {response_id:result.response_id, success:true});
        const key = `attention.draft:${run.run_id}:${chosen.request_id}`;
        draftCache.delete(key); stored(key, null);
        const old = view.querySelector('#ab-hint-content'); if (old?.dataset.draftKey === key) old.dataset.draftKey = '';
        lastRendered = '';
        await refresh();
      } catch (error) {
        view.querySelector('#ab-live-message').textContent = `Reply not sent: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;
        const feedback = view.querySelector('[data-core-region="request"]');
        if (feedback) {
          let failure = feedback.querySelector('[data-submission-error]');
          if (!failure) { failure = document.createElement('p'); failure.dataset.submissionError = ''; failure.setAttribute('role', 'alert'); feedback.append(failure); }
          failure.textContent = `Submission not confirmed: ${DEBUG_VIEW ? error.message : plainError(error.message)}. No evidence of adoption.`;
        }
        button.disabled = false;
      } finally {
        pendingControls.delete(chosen.request_id);
      }
    }));
    async function requestAction(action, button) {
      const input = view.querySelector('#ab-hint-content');
      if (action === 'defer' && input?.dataset.draftKey) deferredSelection = {key: input.dataset.draftKey, range: [input.selectionStart, input.selectionEnd, input.selectionDirection]};
      button.disabled = true;
      try {
        const response = await controlFetch(`/api/requests/${encodeURIComponent(chosen.request_id)}/${action}`, {
          method: 'POST', headers: {'Content-Type':'application/json','X-Attention-Token': root.dataset.controlToken || ''},
          body:JSON.stringify({action:button.id==='ab-cancel-run'?'cancel':'stop'}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        lastRendered = '';
        await refresh();
      } catch (error) {
        deferredSelection = null;
        view.querySelector('#ab-live-message').textContent = `Request action failed: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;
        button.disabled = false;
      }
    }
    view.querySelectorAll('[data-ignore-request]').forEach(button => button.addEventListener('click', () => requestAction('ignore', button)));
    view.querySelectorAll('[data-defer-request]').forEach(button => button.addEventListener('click', () => requestAction('defer', button)));
    view.querySelectorAll('[data-cancel-request]').forEach(button => button.addEventListener('click', () => requestAction('cancel', button)));
    view.querySelectorAll('#ab-emergency-interrupt,#ab-cancel-run').forEach(button => button.addEventListener('click', async event => {
      const button = event.currentTarget;
      button.disabled = true;
      if (snapshot.dev_v2?.run_controls && !await confirmEndRun(snapshot.dev_v2.run_controls)) { button.disabled = false; return; }
      try {
        const response = await controlFetch(snapshot.dev_v2 ? `/api/dev-v2/experiments/${encodeURIComponent(snapshot.dev_v2.experiment_id)}/cancel` : snapshot.dev_session ? `/api/dev/sessions/${encodeURIComponent(run.run_id)}/stop` : `/api/runs/${encodeURIComponent(run.run_id)}/interrupt`, {
          method: 'POST', headers: {'Content-Type':'application/json','X-Attention-Token': root.dataset.controlToken || ''},
          body:JSON.stringify(snapshot.dev_session?{}:{action:button.id==='ab-cancel-run'?'cancel':'stop'}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        view.querySelector('#ab-live-message').textContent = 'Stop request recorded; awaiting executor confirmation.';
        lastRendered = '';
        await refresh();
      } catch (error) {
        view.querySelector('#ab-live-message').textContent = `Stop request failed: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;
        button.disabled = false;
      }
    }));
    view.querySelector('[data-dev-resume]')?.addEventListener('click',async event=>{
      const button=event.currentTarget;button.disabled=true;
      try {
        const response=await controlFetch(snapshot.dev_v2?`/api/dev-v2/experiments/${encodeURIComponent(snapshot.dev_v2.experiment_id)}/run`:`/api/dev/sessions/${encodeURIComponent(run.run_id)}/resume`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
        const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
        lastRendered='';await refresh();
      } catch(error) {view.querySelector('#ab-live-message').textContent=`Start / continue failed: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;button.disabled=false;}
    });
    view.querySelector('[data-dev-pause]')?.addEventListener('click',async event=>{
      const button=event.currentTarget;button.disabled=true;
      try {
        const response=await controlFetch(`/api/dev-v2/experiments/${encodeURIComponent(snapshot.dev_v2.experiment_id)}/pause`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
        const result=await response.json();if(!response.ok)throw new Error(result.error||`HTTP ${response.status}`);
        lastRendered='';await refresh();
      } catch(error) {view.querySelector('#ab-live-message').textContent=`Pause failed: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;button.disabled=false;}
    });
    step('mountPolicyController',()=>mountPolicyController());
    step('bindLaunch',()=>bindLaunch());step('openRequestedLaunch',()=>openRequestedLaunch());
    view.querySelector('[data-open-more]')?.addEventListener('click',openMore);
    view.querySelectorAll('[data-open-flow-node]').forEach(button=>button.addEventListener('click',()=>openFlowDetail(currentSnapshot,button.dataset.openFlowNode)));
    step('bindOverview',()=>bindOverview(snapshot));
    connectionState(root.dataset.connection !== 'disconnected');
    if(previousRun===run.run_id&&overviewFocus)view.querySelector(overviewFocus)?.focus({preventScroll:true});
  }

  function updateAgentClock() {
    const clock=view.querySelector('[data-agent-reply-countdown]');if(!clock)return;
    // 11-12: since the run page has three parts (11-10) a waiting reply's countdown sits in the 02 heading, outside
    // .op-reply-live; reading .style of null threw during every refresh, and the page showed "could not load run data".
    const left=Math.max(0,Number(clock.dataset.deadline)-Date.now()/1000),whole=Math.ceil(left),panel=clock.closest('.op-reply-live')||view.querySelector('.op-reply-live');
    // 11-24 (user): Only you waits until a reply (the harness sets a wait of days), so it counts up, not down.
    if(Number(clock.dataset.seconds)>86400){
      const waited=Math.max(0,Math.floor(Number(clock.dataset.seconds)-left)),h=Math.floor(waited/3600),m=Math.floor(waited%3600/60),s=waited%60;
      clock.textContent=`waiting ${h?`${h}:${String(m).padStart(2,'0')}`:m}:${String(s).padStart(2,'0')}`;
      if(panel){panel.style.setProperty('--reply-left','1');panel.dataset.urgent='false';}
      return;
    }
    clock.textContent=`${Math.floor(whole/60)}:${String(whole%60).padStart(2,'0')}`;
    if(!panel)return;
    panel.style.setProperty('--reply-left',Math.min(1,left/Number(clock.dataset.seconds)).toFixed(3));
    panel.dataset.urgent=String(left<=20);
  }
  function updateReplyClock() {
    if (!currentSnapshot) return;
    if (requestAlertKey && !actionableRequests(currentSnapshot).some(request =>
      `attention.request-alert:${JSON.stringify([currentSnapshot.run.run_id,request.request_id])}` === requestAlertKey)) dismissRequestAlert();
    updateAgentClock();
    const deadline = view.querySelector('[data-reply-countdown]');
    if (!deadline || deadline.dataset.expired === 'true') return;
    const request = currentSnapshot.requests.find(r => r.request_id ===
      (actionableRequests(currentSnapshot).find(r => r.request_id === selectedRequest)?.request_id ||
       actionableRequests(currentSnapshot)[0]?.request_id)) ||
      currentSnapshot.requests.find(r => r.state === 'pending' && replyExpired(r));
    if (!request) return;
    if (replyExpired(request)) { render(currentSnapshot); return; }
    deadline.textContent = countdown(request);
    const top = view.querySelector('[data-status-countdown]');
    if (top) top.textContent = countdown(request);
  }
  let lastWaitRequest=null;
  function updateWaitCountdown() {
    const actions=root.querySelector('.op-top-actions');
    if(!actions)return;
    const request=waitingRequest(currentSnapshot),runId=currentSnapshot?.run?.run_id;
    if(request)lastWaitRequest={...request,runId};
    if(!request&&lastWaitRequest&&(lastWaitRequest.runId!==runId||Date.now()<Number(lastWaitRequest.deadline)*1000))lastWaitRequest=null;
    const active=request||lastWaitRequest;
    const existing=actions.querySelector('#wait-countdown');
    const total=active?Math.max(1,Number(active.deadline)-Number(active.created||active.deadline)):0;
    const state=active?waitCountdown(active.deadline,Date.now(),total):null;
    if(!state||state.gone){existing?.remove();if(state?.gone)lastWaitRequest=null;return;}
    const anchor=existing||document.createElement('a');
    if(!existing){anchor.id='wait-countdown';anchor.setAttribute('role','timer');anchor.href='#request';
      anchor.innerHTML='<svg viewBox="0 0 22 22" width="22" height="22" aria-hidden="true"><circle class="op-wait-ring-bg" cx="11" cy="11" r="9"/><circle class="op-wait-ring" cx="11" cy="11" r="9"/></svg><span class="op-wait-label"></span><time></time>';
      anchor.addEventListener('click',event=>{event.preventDefault();const region=view.querySelector('#request');region?.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});region?.focus({preventScroll:true});});
      actions.insertBefore(anchor,actions.querySelector('.op-alerts'));}
    anchor.dataset.remainingSeconds=String(state.remaining);anchor.dataset.late=String(state.late);
    anchor.querySelector('.op-wait-label').textContent=state.ended?'Reply window ended':'Waiting for your reply';
    anchor.querySelector('time').textContent=state.ended?'':`${Math.floor(state.remaining/60)}:${String(state.remaining%60).padStart(2,'0')}`;
    anchor.querySelector('.op-wait-ring').style.strokeDashoffset=String(state.dashoffset);
  }

  function bindOrchestratorControls(scope=view) {
    scope.querySelector('[data-dag-dispatch]')?.addEventListener('click', async event => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const response = await controlFetch('/api/orchestrator/dispatch', {
          method: 'POST', headers: {'Content-Type': 'application/json',
            'X-Attention-Token': root.dataset.controlToken || ''},
          body: JSON.stringify({graph: orchestrator.graph}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
        dagActionMessage = result.spawned.length ? `Dispatched: ${result.spawned.join(' · ')}` : 'Automatic dispatch started; no new ready nodes.';
        lastRendered = '';
        await refresh();
      } catch (error) {
        dagActionMessage = `Dispatch failed: ${DEBUG_VIEW ? error.message : plainError(error.message)}`;
        if (currentSnapshot) render(currentSnapshot);
        else renderNoRuns();
      }
    });
    scope.querySelectorAll('[data-dag-skill]').forEach(button => button.addEventListener('click', () => {
      selectedSkill = button.dataset.dagSkill;
      if (currentSnapshot) render(currentSnapshot);
      else renderNoRuns();
      scope.querySelector('.work-detail')?.scrollIntoView({block:'nearest'});
    }));
    scope.querySelectorAll('[data-session-filter]').forEach(button => button.addEventListener('click', () => {
      sessionFilter = button.dataset.sessionFilter;
      if (currentSnapshot) render(currentSnapshot);
      else renderNoRuns();
    }));
    scope.querySelectorAll('[data-run-filter]').forEach(button => button.addEventListener('click', () => {
      runFilter = button.dataset.runFilter;
      if (currentSnapshot) render(currentSnapshot);
      else renderNoRuns();
    }));
    scope.querySelectorAll('[data-session-index]').forEach(button => button.addEventListener('click', () => openSession(Number(button.dataset.sessionIndex))));
    scope.querySelector('#ab-graph-form')?.addEventListener('submit', event => {
      event.preventDefault();
      const value = String(new FormData(event.currentTarget).get('graph') || '').trim();
      if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(value)) return;
      graphOverride = value;
      historyLoadedAt = 0;
      sessionHistory = [];
      historyGraph = null;
      const url = new URL(location.href);
      url.searchParams.set('graph', value);
      history.replaceState(null, '', url);
      refresh();
    });
  }

  function renderNoRuns(){
    // 11-25 (user): with no run selected the run list is the page's content, so it starts open (not behind Tasks).
    if(!sidebarOpen&&!matchMedia('(max-width:760px)').matches){sidebarOpen=true;sidebarLayout();}
    renderInactive(null);
  }
  function renderInactive(launch = null) {
    stopGuidancePreview(); activeGuidancePreview = null;
    dismissRequestAlert();
    saveReplayPositions();
    if(activeAttemptDag||attemptDagDialog.open)closeAttemptDag();
    if(activeFlowDetail||flowDetailDialog.open)closeFlowDetail();
    if(moreDialog.open&&(activeMoreRun!=='empty'||launch))closeMore();
    const phase = launch ? 'launching' : 'empty';
    const expanded = view.querySelector('[data-core-region=status]')?.dataset.phase === phase
      ? [...view.querySelectorAll('[data-persist-detail][open]')].map(e => e.dataset.persistDetail) : [];
    const preview = view.querySelector('#ab-camera-frame[data-live-stream-key]');
    if (preview) stopPreviewFrames(preview);
    view.querySelectorAll('video').forEach(v => v.pause());
    currentSnapshot = null; runNotice.hidden = true;devTag.hidden=true;updateWaitCountdown();
    const title = launch ? launch.state === 'failed' ? 'Launch failed' : 'Waiting for run registration' : 'No Attention runs';
    lastDrawn = '';
    // 11-25 (user): with no run selected (and none starting) the right side stays empty; the list on the left is the page.
    if (!DEBUG_VIEW && !launch) {
      // Only New run stays, where it sits on a run page (Home's "start a run" link opens it too).
      view.innerHTML = `<div class="op-no-run" data-core-region="status" data-phase="empty" aria-label="No run selected"><div class="op-page-title">${launchButton(null,true)}</div></div>`;
      document.title = 'HAIL'; bindLaunch(); openRequestedLaunch(); refreshMoreDialog();
      return;
    }
    view.innerHTML = `${DEBUG_VIEW ? `${runSettings(null,launch)}<section class="panel ab-run-overview" data-core-region="status" data-phase="${launch ? 'launching' : 'empty'}" aria-label="Task Status & Progress"><div class="ab-status-panel-heading" aria-hidden="true">Task Status & Progress</div><div class="ab-status-head"><h2>${title}</h2>${!launch ? launchButton() : '<button data-dismiss-launch>View existing runs</button>'}${moreButton()}<button id="ab-cancel-run" type="button" disabled>Cancel run</button><button class="danger" id="ab-emergency-interrupt" disabled title="No executing run">■ Emergency stop</button></div><div class="ab-status-main"><div class="ab-action-needed" data-action-needed data-needed="no" role="status" data-connected-needed="no" data-connected-text="✓ No action required">✓ No action required</div></div><p>${launch ? `${esc(pendingLaunch)} · ${esc(launch.reason || 'Launch request accepted; waiting for the executor to create the run.')}` : 'Use New run to choose a robot, task and Dev iteration budgets.'}</p></section>
      <section class="panel" data-core-region="execution"><h3>Execution & History</h3><p class="minor">Waiting for a run and execution frames.</p></section>
      <section class="panel ab-current-request" data-core-region="request" data-state="idle"><div class="panel-title"><h3>Current Request & Reply</h3></div><p class="ab-idle-request">No action required</p></section>
      ${resourceDetails()}<p id="ab-live-message" class="minor" aria-live="polite"></p>` : `${operatorThreeParts([runSettings(null,launch),`<section class="panel ab-run-overview" data-core-region="status" data-phase="${phase}">${operatorHeading('02','STATUS &amp; PROGRESS','')}${launch?(launch.state==='failed'?'<div class="op-outcome failed" role="status"><strong>✕ NOT STARTED</strong><div><p>The run could not be started.</p><p>Nothing was run. You can retry.</p></div></div>':'<div class="op-outcome running" role="status"><strong>● STARTING</strong><div><p>Setting up the simulator. This usually takes a few seconds.</p><p>Waiting for run registration</p></div></div>'):'<div class="op-outcome" role="status"><strong>○ NO RUN SELECTED</strong><div><p>Choose a task from the list on the left, or start a new run.</p></div></div>'}<div class="op-controls">${!launch?launchButton():'<button data-dismiss-launch>View existing runs</button>'}</div></section>`,`<section class="panel ab-execution-viewer" data-core-region="execution" data-execution-viewer>${operatorHeading('03','REPLAY &amp; ATTEMPTS','')}${launch&&launch.state!=='failed'?`<div class="op-stage op-launch-stage" data-op-stage="launch" data-state="loading">${loadingOverlay('live')}</div>`:`<div class="op-idle"><b>${launch?'The run could not start':'Nothing to show yet'}</b><p>${launch?'Close this message and retry, or pick another task.':'Pick a task on the left, or start a new run to watch the robot live.'}</p></div>`}</section>`,`<section class="panel ab-current-request" data-core-region="request">${operatorHeading('04','HELP &amp; REPLIES','')}<p>✓ Nothing to do</p></section>`,resourceDetails()],null)}<p id="ab-live-message" class="minor" aria-live="polite"></p>`}`;
    view.querySelector('[data-dismiss-launch]')?.addEventListener('click', () => { pendingLaunch = null; stored('attention.pending-launch', null); lastRendered = ''; refresh(); });
    view.querySelectorAll('[data-persist-detail]').forEach(e => { e.open = expanded.includes(e.dataset.persistDetail); });
    mountPolicyController();
    if(!DEBUG_VIEW){document.title=launch?'◌ Starting · HAIL':'HAIL';initStages();}
    bindLaunch();openRequestedLaunch();view.querySelector('[data-open-more]')?.addEventListener('click',openMore);refreshMoreDialog();
  }
  // Dev workspace projection: read-only, version-bound display data.
  const devEvidenceCache = new Map();
  function devFile(session, uri) {
    if(session.agent && typeof uri==='string' && uri.startsWith('agent-view/')) {
      const name=uri.slice('agent-view/'.length);
      if(name.split('/').some(p=>!p||p.startsWith('.')||p.includes('\\')))return null;
      return `/api/dev-v2/experiments/${encodeURIComponent(session.experiment_id)}/cells/${encodeURIComponent(session.key)}/agent/files/${name.split('/').map(encodeURIComponent).join('/')}`;
    }
    const prefix = session.artifact_dir + '/';
    if (typeof uri !== 'string' || !uri.startsWith(prefix)) return null;
    const parts = uri.slice(prefix.length).split('/');
    if (parts.some(p => !p || p.startsWith('.') || p.includes('\\'))) return null;
    const base=session.channel==='dev_v2'?`/api/dev-v2/experiments/${encodeURIComponent(session.experiment_id)}/cells/${encodeURIComponent(session.key)}`:`/api/dev/sessions/${encodeURIComponent(session.session_id)}`;
    return `${base}/files/${parts.map(encodeURIComponent).join('/')}`;
  }
  async function readDevEvidence(session, ref) {
    const url = devFile(session, ref?.uri);
    if (!url || !/^[a-f0-9]{64}$/.test(ref.sha256)) throw new Error('Invalid evidence reference');
    // 11-20: Remote limits requests per person (all visitors without an invite share one allowance). A big run reads
    // many evidence files at once; on 429 wait and try again instead of failing the whole page.
    let response;
    for (let tries=0;;tries++) {
      response = await fetch(url, {cache:'no-store'});
      if (response.status !== 429 || tries >= 6) break;
      await new Promise(r=>setTimeout(r, 600*(tries+1)+Math.random()*400));
    }
    if (!response.ok) throw new Error(`Evidence HTTP ${response.status}`);
    const bytes = await response.arrayBuffer();
    const digest = [...new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))].map(n => n.toString(16).padStart(2,'0')).join('');
    if (digest !== ref.sha256) throw new Error('Evidence digest mismatch');
    return JSON.parse(new TextDecoder().decode(bytes));
  }
  // Extra camera angles (side, top, both wrists) for an attempt: display evidence beside the recording. Optional:
  // runs from before this existed, or a failed capture, simply have no manifest and show the single view.
  const CAMERA_VIEW_VIDEO = /^advisor_replay(_[a-z_]+)?\.mp4$/;
  async function readCameraViews(session, artifactDir) {
    try {
      const url = devFile(session, artifactDir + '/camera_views.json');
      if (!url) return null;
      const response = await fetch(url, {cache:'no-store'});
      if (!response.ok) return null;
      const manifest = await response.json();
      const rows = Object.entries(manifest?.views || {}).filter(([key,row]) => /^[a-z_]+$/.test(key) && row?.status === 'saved' && CAMERA_VIEW_VIDEO.test(row.video || ''));
      // The manifest is written with sorted keys; the picker always reads overview, side, top, left wrist, right wrist.
      const order = ['external','side','top','left_wrist','right_wrist'], rank = key => order.includes(key) ? order.indexOf(key) : order.length;
      rows.sort((a,b) => rank(a[0]) - rank(b[0]));
      return rows.length > 1 ? Object.fromEntries(rows) : null;
    } catch (_) { return null; }
  }
  async function devWorkspaceSnapshot(s) {
    const cfg = s.locked.config, v2=s.channel==='dev_v2', nativeRun=v2?'run:'+s.key:'run:attention-'+s.session_id;
    const attempts = [], traces = {}, outcomes = {}, dags = {}, gaps = [];
    const executions = s.jobs.filter(j => j.kind === 'execute').sort((a,b) => a.version-b.version);
    // 11-22 (user: "怎么这么慢"): evidence used to be read one attempt and one file after another (about 3 requests
    // per attempt, each a full round trip through the tunnel), so a long run took 10-17 s before the page showed.
    // Now every attempt is read at once (at most 6 in flight, to stay under Remote's per-person rate limit); inside an
    // attempt, trace and camera views are read together. A read already in flight is shared, not sent twice.
    const loadPacket = async job => {
      if (s.first_screen && !s.first_screen.versions.has(job.version)) return {packet:null, deferred:true};  // read after the first screen
      const version = s.versions.find(v => v.version === job.version);
      const attemptId = v2?`attempt:${s.key}:${job.version-1}`:`attempt:attention-${s.session_id}:${job.version-1}`;
      const configDigest=v2?version?.config_sha256:s.locked.config_sha256;
      const receipt = job.receipt || job.review_evidence;
      if (!receipt?.bundle) return {packet:null};
      const key = JSON.stringify([s.session_id,job.version,receipt.bundle.sha256,receipt.trace?.sha256,configDigest,version?.source.sha256]);
      let pending = devEvidenceCache.get(key);
      if (!pending) {
        pending = (async () => {
          const early = receipt.trace ? readDevEvidence(s, receipt.trace) : null;
          early?.catch(() => {});
          const bundle = await readDevEvidence(s, receipt.bundle);
          const [trace, views] = await Promise.all([early || readDevEvidence(s, bundle.artifacts?.trace), v2 ? readCameraViews(s, bundle.artifact_dir) : null]);
          const bound = value => value.run_id === nativeRun && value.attempt_id === attemptId && value.config_sha256 === configDigest && value.policy_sha256 === version?.source.sha256;
          if (!bound(bundle) || !bound(trace) || bundle.dev_version !== job.version || bundle.formal_eligible !== false) throw new Error('Execution evidence identity mismatch');
          const recording = bundle.recording;
          if (recording && (recording.run_id !== nativeRun || recording.attempt_id !== attemptId)) throw new Error('Recording identity mismatch');
          return {bundle,trace,views};
        })();
        devEvidenceCache.set(key, pending);
        pending.catch(() => devEvidenceCache.delete(key));
      }
      try { return {packet: await pending}; } catch (error) { return {packet:null, error}; }
    };
    const loaded = new Array(executions.length);
    { let next = 0; const lane = async () => { while (next < executions.length) { const i = next++; loaded[i] = await loadPacket(executions[i]); } };
      await Promise.all(Array.from({length: Math.min(6, executions.length)}, lane)); }
    for (const [jobIndex, job] of executions.entries()) {
      const version = s.versions.find(v => v.version === job.version);
      const attemptId = v2?`attempt:${s.key}:${job.version-1}`:`attempt:attention-${s.session_id}:${job.version-1}`;
      const receipt = job.receipt || job.review_evidence;
      const packet = loaded[jobIndex].packet;
      if (loaded[jobIndex].error) gaps.push(`v${job.version}: ${loaded[jobIndex].error.message}`);
      const bundle = packet?.bundle, raw = packet?.trace;
      const settled = job.state === 'settled';
      const status = settled ? ({completed:'succeeded',failed:'failed',cancelled:'cancelled',timed_out:'timed_out'}[receipt.execution_status] || 'unknown') : job.state === 'claimed' && (!v2 || !s.lifecycle || s.lifecycle.phase==='sdk') ? 'running' : 'unknown';
      attempts.push({attempt_id:attemptId,index:job.version-1,status,started_at:null,ended_at:null,status_source:'Persisted Dev dispatch and settlement',dev_version:job.version});
      const traceId = `${s.session_id}:v${job.version}`;
      if (packet) {
        const recording = bundle.recording;
        const videoPath = recording?.video || recording?.video_path || recording?.video_uri || (recording?.video_saved ? bundle.artifact_dir + '/advisor_replay.mp4' : null);
        const videoUrl = devFile(s, typeof videoPath === 'string' ? videoPath : videoPath?.uri || videoPath?.path);
        const events = (raw.sdk_events || []).map((event,index) => ({...event,event_id:`${traceId}:${index}`,sequence:index,event_type:'sdk.call',operation:[event.source,event.operation].filter(Boolean).join('.')}));
        const error = raw.error;
        const cameraViews = packet.views;
        const viewRows = cameraViews ? Object.fromEntries(Object.entries(cameraViews).map(([key,row]) => [key,{name:row.label || key,width:row.width,height:row.height}])) : null;
        const extraVideos = cameraViews ? Object.entries(cameraViews).filter(([key]) => key !== 'external').map(([key,row]) => ({kind:'advisor_replay_'+key,mime_type:'video/mp4',media_url:devFile(s, bundle.artifact_dir + '/' + row.video),evidence_id:(recording?.frame_manifest_sha256 || '')+':'+key})).filter(e => e.media_url) : [];
        traces[traceId] = {trace_id:traceId,execution_id:bundle.artifact_dir?.split('/').at(-1),attempt_id:attemptId,events,recording:viewRows?{...recording,views:viewRows}:recording,
          failure:error?{stage:'execution',error_type:typeof error === 'object'?error.type||'ExecutionError':'ExecutionError',message:typeof error === 'string'?error:error.message||JSON.stringify(error)}:null,
          evidence:videoUrl&&recording?.video_saved?[{kind:'advisor_replay',mime_type:'video/mp4',media_url:videoUrl,evidence_id:recording.frame_manifest_sha256},...extraVideos]:[]};
        if(recording?.video_saved && trimUsable(recording.trim,viewRows))attachTrim(traces[traceId],recording.trim,s);
        const native = bundle.native_evaluator;
        if (native?.run_id === nativeRun && native.attempt_id === attemptId && native.evaluated === true && typeof bundle.native_success === 'boolean') outcomes[attemptId] = {evaluated:true,native_success:bundle.native_success};
        // "completed" only means the program ran to its end; the simulator's own check decides success.
        if (status === 'succeeded' && outcomes[attemptId]?.native_success === false) attempts[attempts.length-1].status = 'failed';
        // End time is not fabricated. A separate persisted completion flag permits
        // the existing current-view replay without inventing an epoch timestamp.
        attempts.at(-1).execution_complete = settled;
        attempts.at(-1).attention_policy = v2?bundle.policy_id:bundle.attention_policy;
      }
      dags[attemptId] = {status:'bound',run_id:s.session_id,attempt_id:attemptId,dag:{graph_id:`dev-policy:${s.session_id}:v${job.version}`,revision:version?.source.sha256,root_skill:'policy',nodes:[{node_id:'policy',name:'generated_policy',label:`Policy v${job.version}`,description:'Complete generated policy. Individual SDK calls appear in the action timeline.',dependencies:[],development_status:version?.valid?'done':'failed',execution_status:status==='running'?'running':settled?'executed':'unknown',goal_status:outcomes[attemptId]?.evaluated?(outcomes[attemptId].native_success?'succeeded':'failed'):'unconfirmed',evidence_source:'persisted_attempt',event_ids:(traces[traceId]?.events||[]).map(e=>e.event_id)}]}};
    }
    const terminal = ['stopped','budget_exhausted','failed','needs_review','completed','cancelled','not_started'].includes(s.state);
    const latest = attempts.at(-1), latestOutcome = outcomes[latest?.attempt_id];
    const resources = Object.fromEntries(Object.keys(s.budget).map(key => [key,{limit:s.budget[key],used:s.used[key],reserved:s.reserved[key],remaining:s.remaining[key]}]));
    return {dev_session:s,dev_evidence_gaps:gaps,attention_control:s.attention_control,
      run:{run_id:s.session_id,suite:cfg.suite||'robocasa365',task_id:cfg.task_id,seed:cfg.seed,execution_profile:cfg.embodiment==='franka'?'franka':cfg.execution_settings?.profile||'legacy',created_at:s.created_at,name_suffix:s.name_suffix,history_deleted_at:s.history_deleted_at,status:s.state==='stopped'?'cancelled':terminal?'completed':'running',locked:true,robot:{model:cfg.robot,execution_arm:cfg.execution_arm||'right'},robot_configuration:{controller:cfg.controller,config_sha256:s.locked.config_sha256,base:cfg.base_mode==='stationary'?{capability:'stationary'}:null},developer_model:s.model,evaluator_model:'native_evaluator',execution_target:'robocasa365_sim',policy_id:s.attention_control?.active_policy||'autonomous',assistance_mode:'autonomous',formal_eligible:false},
      attempts,traces,attempt_dags:dags,requests:[],responses:{},request_lifecycle:{},response_evidence:{},response_uses:{},resources,work_items:s.state==='needs_review'?[{state:'blocked'}]:[],budget_events:[],
      station:{status:terminal?'ended':'running',camera_url:null,...(s.preview_station||{}),camera_attempt_id:latest?.attempt_id,latest_execution:null,interrupt:s.stop_requested?{state:s.state==='stopped'?'stopped':'requested'}:null},
      task_plan:{max_attempts:s.budget.executions,definition:{description:cfg.task_prompt}},
      eval:{status:latestOutcome?'completed':'unavailable',native_success:latestOutcome?.native_success??null,native_outcomes:outcomes,stopped_reason:s.reason,attempt_ids:attempts.map(a=>a.attempt_id)}};
  }
  // End Dev workspace projection.

  function devOverview(snapshot) {
    const s = snapshot.dev_session;
    const execute = s.jobs.find(j => j.kind === 'execute' && j.state === 'claimed');
    const model = s.jobs.find(j => j.kind === 'model' && j.state === 'claimed');
    const advisor = snapshot.dev_v2 && s.jobs.find(j=>j.kind==='advisor'&&j.state==='claimed');
    const terminal = isTerminal(snapshot);
    const needsGuidance=s.attention_control?.hint?.state==='pending'&&!s.attention_control.read_only;
    const phase = needsGuidance?'waiting':s.state === 'needs_review' ? 'review' : s.stop_requested ? 'stopping' : terminal ? 'ended' : execute ? 'running' : model ? 'developing' : 'preparing';
    const title = needsGuidance?`Waiting for your guidance before version ${s.attention_control.hint.version}`:s.state === 'needs_review' ? 'Execution outcome requires review' : s.state === 'stopping' || (s.stop_requested && !terminal) ? 'Stop requested · awaiting executor confirmation' : terminal ? (s.state==='not_started'?'Ready to start':devEndSummary(s).title) : advisor ? `Advisor preparing guidance for v${advisor.version}` : execute ? `Simulator executing v${execute.version}` : model ? `Model generating v${model.version}` : 'Ready to start the next iteration';
    return `${DEBUG_VIEW ? `<section class="panel ab-run-overview" data-core-region="status" data-run-overview="${esc(s.session_id)}" data-phase="${phase}" aria-label="Task Status & Progress">
      <div class="ab-status-panel-heading" aria-hidden="true">Task Status & Progress</div>
      <div class="ab-status-head"><button type="button" class="ab-overview-drag" data-overview-drag hidden aria-label="Move floating task bar">⠿</button><div><span class="label">RoboCasa365 · Dev automatic iteration${snapshot.dev_v2?` · ${s.locked?.config?.model_source==='byok'?'Your own API key':s.locked?.config?.model_source==='codex'?'Codex subscription (gpt-6-astra, high effort)':'PARCC (GLM + Qwen)'}`:''}</span><h2>${esc(taskDisplayName(snapshot.run))}</h2></div><div class="ab-status-controls"><button type="button" data-overview-open-sidebar>Tasks</button>${launchButton()}${moreButton()}<button class="danger" id="ab-emergency-interrupt" type="button" ${terminal||s.state==='stopping'?'disabled':''}>■ Stop Dev session</button><button type="button" data-dev-resume ${(snapshot.dev_v2?s.state==='not_started':['ready','stopped'].includes(s.state))?'':'disabled'}>Resume session</button><button type="button" class="ab-overview-toggle" data-overview-toggle aria-expanded="true" aria-controls="ab-overview-details">Collapse progress</button></div></div>
      <div class="ab-status-main"><div class="ab-action-needed" data-action-needed data-needed="${needsGuidance||s.state==='needs_review'?'yes':'no'}" data-connected-needed="${needsGuidance||s.state==='needs_review'?'yes':'no'}" data-connected-text="${needsGuidance?'Reply required · Dev iteration paused':s.state==='needs_review'?'Review required':terminal?'No pending reply':'No human reply required'}" role="status">${needsGuidance?'Reply required · Dev iteration paused':s.state==='needs_review'?'Review required':terminal?'No pending reply':'No human reply required'}</div><div class="ab-phase-copy"><strong>${esc(title)}</strong><span data-attempt-count>Version ${s.versions.at(-1)?.version||'—'} · ${s.used.executions} / ${s.budget.executions} executions</span></div></div>
      <div id="ab-overview-details" data-overview-details>${taskFlow(snapshot)}<div class="ab-status-meta"><span>Simulator</span><span>Automatic policy revision</span><span>${esc(s.model)}</span></div></div>
      <div class="ab-status-alerts">${s.reason?`<details data-run-stop-reason><summary>End details</summary><p>${esc(s.reason)}</p></details>`:''}${snapshot.dev_v2?'<p class="minor" data-v2-reproducibility-warning>Independent results are display only. Scene reproducibility across resets is unverified. These development records do not certify a fair policy comparison.</p>':''}${snapshot.dev_evidence_gaps.length?`<p data-dev-evidence-gap>Some execution evidence is unavailable: ${esc(snapshot.dev_evidence_gaps.join(' · '))}. No outcome is inferred.</p>`:''}<p data-picture-warning hidden></p></div></section>` : operatorOverview(snapshot)}`;
  }

  function devVersionHistory(s) {
    const link = (ref,title) => devFile(s,ref?.uri) ? `<a href="${esc(devFile(s,ref.uri))}" target="_blank" rel="noopener">${esc(title)}</a>` : '';
    return `<details data-dev-revisions data-persist-detail="dev-revisions:${esc(s.session_id)}"><summary>Policy revisions · ${s.versions.length} versions</summary>${s.versions.map(v=>`<details data-dev-version="${v.version}" data-persist-detail="dev-version:${esc(s.session_id)}:${v.version}"><summary>v${v.version} · ${esc(v.actual_model||s.model||'Model not recorded')} · ${v.valid?'Validated source':'Source validation failed'}</summary><p>${esc(v.reason)}</p>${v.validation_error?`<p>${esc(v.validation_error)}</p>`:''}<p>${link(v.source,'Complete source')} · ${link(v.diff,'Diff')} · ${link(v.model_input,'Model input')} · ${link(v.model_output,'Model output')}</p><p class="minor">Source SHA256: ${esc(v.source.sha256)}</p></details>`).join('')||'<p>No model version published yet.</p>'}</details>`;
  }
  function renderDev(snapshot) {
    selectedRun = snapshot.run.run_id;
    render(snapshot);
  }
  // Adapt persisted Dev v2 records to the original five-region workspace.
  // Agent additions live inside the original five regions.
  function enterAgentWorkspace(snapshot) {
    const index=devSessions.findIndex(s=>s.session_id===snapshot.dev_session.session_id);
    if(index>=0)devSessions[index]={...devSessions[index],...snapshot.dev_session};
    // 11-18: only on a wide screen, and never against the person's own choice (it reopened the list on a laptop)
    if(currentSnapshot?.run?.run_id!==snapshot.run.run_id&&!matchMedia('(max-width:1499px)').matches&&preference('attention.sidebar-open')!=='false'){sidebarOpen=true;sidebarLayout();}
  }
  function bindHistorySelection(snapshot) {
    view.querySelectorAll('[data-history-select]:not(.op-attn-watch)').forEach(button => button.addEventListener('click', () => {
      selectAgentAttempt(snapshot,button.dataset.historySelect);
      stored(`attention.history:${snapshot.run.run_id}`, button.dataset.historySelect);
      render(currentSnapshot);
      view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});
    }));
    // 11-10 run page: "5 tries ▾" opens the list of trial runs that led up to an attempt.
    view.querySelectorAll('[data-tries-toggle]').forEach(toggle => {
      const list=toggle.nextElementSibling;
      const close=()=>{list.hidden=true;toggle.setAttribute('aria-expanded','false');};
      toggle.addEventListener('click',event=>{
        event.stopPropagation();
        const open=list.hidden;
        view.querySelectorAll('[data-tries-toggle][aria-expanded="true"]').forEach(other=>{if(other!==toggle){other.nextElementSibling.hidden=true;other.setAttribute('aria-expanded','false');}});
        list.hidden=!open;toggle.setAttribute('aria-expanded',String(open));
        // 11-12: the track now sits at the right of the heading, so a list that opened to the right was cut off by the
        // panel. Keep it inside the panel: slide it left by what sticks out, never past the panel's left edge.
        if(open&&list.getBoundingClientRect){
          list.style.left='0px';list.style.maxWidth='';
          const frame=(toggle.closest('.panel')||view).getBoundingClientRect(),pad=12,box=list.getBoundingClientRect();
          list.style.maxWidth=`${Math.max(200,Math.floor(frame.width-2*pad))}px`;
          const over=list.getBoundingClientRect().right-(frame.right-pad);
          if(over>0)list.style.left=`${-Math.min(over,Math.max(0,box.left-(frame.left+pad)))}px`;
        }
        if(open)(list.querySelector('[aria-selected="true"]')||list.querySelector('button:not([disabled])'))?.focus();
      });
      list.addEventListener('keydown',event=>{
        const options=[...list.querySelectorAll('button:not([disabled])')],at=options.indexOf(document.activeElement);
        if(event.key==='Escape'){event.preventDefault();close();toggle.focus();}
        else if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();event.stopPropagation();options[(at+(event.key==='ArrowDown'?1:-1)+options.length)%options.length]?.focus();}
        else if(event.key==='ArrowLeft'||event.key==='ArrowRight')event.stopPropagation();
      });
    });
    if(!bindHistorySelection.outside&&typeof document!=='undefined'){
      bindHistorySelection.outside=true;
      document.addEventListener('click',event=>view.querySelectorAll('[data-tries-toggle][aria-expanded="true"]').forEach(toggle=>{
        const list=toggle.nextElementSibling;if(list.contains(event.target)||toggle.contains(event.target))return;
        list.hidden=true;toggle.setAttribute('aria-expanded','false');
      }));
    }
  }
  function selectAgentAttempt(snapshot,id) {
    if(!snapshot.agent)return;
    stored(`attention.efficiency.help:${snapshot.run.run_id}`,null);
    stored(`attention.history:${snapshot.run.run_id}`,id);
  }
  function agentActivityCaption(activity={}) {
    return [activity.checks?`${activity.checks} check${activity.checks===1?'':'s'}`:'',activity.previews?`${activity.previews} preview${activity.previews===1?'':'s'}`:''].filter(Boolean).join(' · ');
  }
  function agentTrialLegend(trials=[]) {
    // Only the trial-run kinds that occurred (10-30).
    return (trials.some(t=>t.color!=='red')?'<span><i class="op-agent-trial grey"></i>Trial run, kept going</span>':'')
      +(trials.some(t=>t.color==='red')?'<span><i class="op-agent-trial red"></i>Trial run stopped by a safety limit</span>':'');
  }
  // 11-18 (user, ui改动 02): "11 tries · 7 fatal SDK fault · 2 move refused · 1 ran through" — counts by cause, most first.
  // Each try's own reason is one click away on the chart.
  function agentTrySummary(activity={}) {
    const trials=activity.trials||[];if(!trials.length)return '';
    const counts=new Map();
    for(const t of trials){const cause=/^trial completed$/i.test(t.cause||'')?'ran through':(t.cause||(t.color==='red'?'stopped':'ran through'));counts.set(cause,(counts.get(cause)||0)+1);}
    const parts=[...counts].sort((a,b)=>b[1]-a[1]).map(([c,n])=>`${n} ${esc(c)}`);
    return `<span class="op-agent-chip op-try-summary" title="Click a practice on the chart for its reason"><b>${trials.length} ${trials.length===1?'practice':'practices'}</b> · ${parts.join(' · ')}</span>`;
  }
  function agentTrialChips(activity={}) {
    return (activity.trials||[]).map(t=>`<span class="op-agent-chip"><i class="op-agent-trial ${t.color==='red'?'red':'grey'}" aria-hidden="true"></i>1 trial run · ${esc(t.cause)}</span>`).join('');
  }
  // Tries since the last submitted attempt belong to no version yet, so they wait before the next attempt.
  function pickHelp(id,number){
    const snap=currentSnapshot,runId=snap?.run?.run_id;if(!runId)return;
    stored(`attention.efficiency.help:${runId}`,id);stored(`attention.flow-attempt:${runId}`,null);stored(`attention.flow-try:${runId}`,null);
    const panel=view.querySelector('[data-attention-efficiency]');
    if(panel){const scroll=panel.querySelector('.op-attn-scroll')?.scrollLeft||0;panel.outerHTML=attentionEfficiency(snap);const strip=view.querySelector('[data-attention-efficiency] .op-attn-scroll');if(strip)strip.scrollLeft=scroll;bindAttentionEfficiency(snap);}
    if(number)chatScrollTo(`[data-feed-help="${number}"]`);
  }
  function openHelpGroup(group){
    const old=view.querySelector('.op-try-pop');const same=old&&old.dataset.for===group.dataset.helpGroup;old?.remove();if(same)return;
    let rows=[];try{rows=JSON.parse(group.dataset.helpGroup);}catch(_){return;}
    const picked=stored(`attention.efficiency.help:${currentSnapshot?.run?.run_id}`);
    const pop=document.createElement('div');pop.className='op-try-pop op-help-pop';pop.dataset.for=group.dataset.helpGroup;pop.setAttribute('role','listbox');pop.setAttribute('aria-label','Help requests');
    pop.innerHTML='<div class="op-try-pop-head">Help requests</div>'+rows.map(r=>`<button type="button" role="option" class="op-help-row" data-who="${r.who==='Person replied'?'person':'auto'}" data-help-id="${esc(r.id)}" data-help-number="${esc(r.number)}" aria-selected="${r.id===picked}"><i aria-hidden="true"></i><b>Help #${esc(r.number)}</b><em>${esc(r.cost)}</em><small>${r.after!=null?`after Practice ${esc(tryNo(r.after))} · `:''}${esc(r.who)}</small></button>`).join('');
    view.append(pop);
    const cr=group.querySelector('rect')?.getBoundingClientRect()||group.getBoundingClientRect(),room=innerHeight-cr.bottom-14;
    pop.style.left=`${Math.max(8,Math.min(cr.left+cr.width/2-150,innerWidth-308))}px`;pop.style.top=`${cr.bottom+6}px`;pop.style.maxHeight=`${Math.max(160,Math.min(320,room))}px`;
    const away=e=>{if(e.type==='scroll'&&e.target!==document&&!e.target?.contains?.(group))return;pop.remove();removeEventListener('scroll',away,true);removeEventListener('resize',away);};
    addEventListener('scroll',away,true);addEventListener('resize',away);
    const close=e=>{if(e.type==='keydown'&&e.key!=='Escape')return;if(e.type==='pointerdown'&&(pop.contains(e.target)||group.contains(e.target)))return;pop.remove();document.removeEventListener('pointerdown',close,true);document.removeEventListener('keydown',close);};
    document.addEventListener('pointerdown',close,true);document.addEventListener('keydown',close);
  }
  function helpTryNumber(snapshot,r){
    const tries=snapshot.agent?.tries||[],h=r?.help||{};
    const t=(h.after_execution_id&&tries.find(t=>t.execution_id===h.after_execution_id))
      ||(h.content&&tries.find(t=>t.help?.content&&t.help.content===h.content));
    return t?t.number:null;
  }
  // 11-23: ONE structure for attempts and tries (LiteModel.agentFlow, built from the tries and the timeline alone). The chat ("Before
  // Attempt N · K tries") and this timeline both read it; version records only add results, so a late or missing version cannot
  // hide a try or an attempt again (it did twice: Eval still running, and a submit with no recorded version).
  function agentFlowOf(snapshot) {
    return snapshot.agent&&typeof LiteModel!=='undefined'?LiteModel.agentFlow(snapshot.agent,snapshot.dev_session?.versions||[]):{attempts:[],current:{tries:[],requests:[]},multiScene:false};
  }
  // The part of the flow drawn in the gap before attempt `index`: that attempt's tries, or (in the gap of the next attempt) the tries since the last one.
  // How a Try is named wherever the page names one: the flow's label (LiteModel.agentFlow), looked up by its execution number.
  const flowByAgent=new WeakMap();
  function tryInfo(number) {
    try {
      const agent=currentSnapshot&&currentSnapshot.agent;if(!agent||!LiteModel.agentFlow)return null;
      let flow=flowByAgent.get(agent);if(!flow){flow=LiteModel.agentFlow(agent,currentSnapshot.dev_session?.versions||[]);flowByAgent.set(agent,flow);}
      return flow.info.get('e'+String(number).padStart(6,'0'))||null;
    } catch(_) { return null; }
  }
  function tryNo(number) {const i=tryInfo(number);return i?i.tryNo:number;}
  function tryTitle(number) {const i=tryInfo(number);return i?`Practice ${i.tryNo}${i.of>1?` · scene ${i.scene}/${i.of}`:''}`:`Practice ${number}`;}
  function flowPartFor(flow,index) {
    return flow.attempts[index]||(index===flow.attempts.length?flow.current:null);
  }
  // One dot per scene; the dots of one Try sit in one light capsule, with a clear gap between capsules. Tries are numbered by
  // request ("Tries 1–3 · 7 scenes"); a dot's hover names its scene and seed, and its click opens that scene's replay.
  function agentCapsuleInterval(snapshot,model,x) {
    const {a,capsules,activity,before,gapA,gapB}=x;
    const dots=capsules.reduce((n,c)=>n+c.scenes.length,0),cy=model.baseline,pad=5,between=12;
    // Padding only where a capsule is drawn, and a gap only next to one: single-scene Tries sit exactly as they always did.
    const extraBefore=ci=>ci&&(capsules[ci].scenes.length>1||capsules[ci-1].scenes.length>1)?between:0,padOf=c=>c.scenes.length>1?2*pad:0;
    const spacing=Math.min(18,Math.max(4,((gapB-gapA)-60-capsules.reduce((n,c,i)=>n+padOf(c)+extraBefore(i),0))/Math.max(1,dots)));
    const r=Math.max(3,Math.min(7,spacing/2-1));
    let at=(gapA+gapB)/2-capsules.reduce((n,c,i)=>n+c.scenes.length*spacing+padOf(c)+extraBefore(i),0)/2;
    const known=new Map((activity.trials||[]).filter(t=>t.execution_id).map(t=>[t.execution_id,t]));
    // Scene 1 runs the run's own seed; the other scenes use the run's frozen extra seeds (shown once a version has reported them).
    const extraSeeds=(Object.values(snapshot.agent?.scenes||{}).find(list=>Array.isArray(list)&&list.length)||[]).map(s=>s.seed);
    // Franka draws all three scenes from the run's one base seed (its scenes list carries scene indexes, not seeds).
    const franka=snapshot.dev_session?.locked?.config?.embodiment==='franka'||snapshot.dev_session?.execution_profile==='franka'||snapshot.rawExperiment?.selection?.embodiment==='franka';
    const runSeed=snapshot.run?.seed??snapshot.rawCell?.seed,baseSeed=franka&&Number(runSeed)===0?null:runSeed;
    // 11-24 (owner: every Franka try said seed 0): 0 is the gateway's placeholder for the seed the server draws, never shown.
    const seedOf=k=>k===1||franka?baseSeed:extraSeeds[k-2];
    // 11-24 (owner): a try with no recording looks the same here as its chat chip: a dashed grey hollow circle, the reason in its hover.
    const recorded=new Set([...(snapshot.attempts||[]),...(snapshot.try_attempts||[])].filter(a=>a.try_number!=null).map(a=>String(a.try_number)));
    const noReplayWhyOf=t=>String(t.no_video||'No replay for this practice');
    const parts=capsules.map((c,ci)=>{
      at+=extraBefore(ci);
      const n=c.scenes.length,x0=at,ord=c.label;
      if(n>1)at+=pad;
      const marks=c.scenes.map((t,k)=>{
        const trial=known.get(t.execution_id),red=trial?trial.color==='red':!t.ok,cx=at+spacing/2,seed=seedOf(k+1),why=trial?.cause||t.why;
        at+=spacing;
        const norec=Array.isArray(snapshot.try_attempts)&&!recorded.has(String(t.number));  // only when the page knows the recordings
        const tip=`Practice ${ord}${n>1?` · scene ${k+1}/${n}`:''}${seed==null?'':` · scene seed ${seed}`} · ${before} · ${red?'stopped by a safety limit':'execution completed'}${red&&why?': '+why:''}${norec?` · ${noReplayWhyOf(t)}`:''} · click for details`;
        const glyph=norec?'':r>=5?(red?`<path class="op-try-glyph" d="M ${cx-r*.45} ${cy-r*.45} L ${cx+r*.45} ${cy+r*.45} M ${cx+r*.45} ${cy-r*.45} L ${cx-r*.45} ${cy+r*.45}"/>`:`<circle class="op-try-dot" cx="${cx}" cy="${cy}" r="${(r*.32).toFixed(2)}"/>`):'';
        (model.tryX||(model.tryX=new Map())).set(t.number,cx);
        const picked=String(t.number)===stored(`attention.flow-try:${snapshot.run.run_id}`)||String(t.number)===stored(`attention.try:${snapshot.run.run_id}`);
        return `<g class="op-try-mark ${red?'red':'ok'}${norec?' norec':''} op-try-link${picked?' selected':''}" data-try-number="${esc(t.number)}" role="button" tabindex="0" aria-label="${esc(tip)}"><title>${esc(tip)}</title><circle cx="${cx}" cy="${cy}" r="${r}"/>${glyph}<text class="op-try-pick-label" x="${cx}" y="${cy-r-7}" text-anchor="middle" aria-hidden="true">${esc(`P${ord}`)}</text></g>`;
      }).join('');
      let capsule='';
      if(n>1){at+=pad;capsule=`<rect class="op-try-capsule" x="${x0}" y="${cy-r-4}" width="${at-x0}" height="${2*r+8}" rx="${r+4}" aria-hidden="true"/>`;}
      return capsule+marks;
    }).join('');
    const ords=capsules.map(c=>c.label),label=ords.length===1?`Practice ${ords[0]}`:`Practices ${Math.min(...ords)}–${Math.max(...ords)}`;
    const caption=dots>capsules.length?`${label} · ${dots} scenes`:label,extra=agentActivityCaption(activity);
    return `<g data-agent-interval="${a.index+1}">${parts}<text class="op-agent-activity op-try-caption" x="${(gapA+gapB)/2}" y="${model.baseline+26}" text-anchor="middle">${extra?`<title>${esc(extra)}</title>`:''}${caption}</text></g>`;
  }
  // 11-25 (user): elapsed times along the flow, roughly where things happened: Start and every submission, and a practice
  // where there is room (not every practice). Times count from the run's start; the points are not drawn to time scale.
  const FLOW_TIME_GAP=52;
  function flowClock(sec){return `${Math.max(0,Math.round(sec/60))} min`;}  // 11-25 (user): minutes since the start, so it does not read as a clock time
  function flowTimeMarks(snapshot,model,x,y) {
    if(!snapshot.agent||!snapshot.rawCell||typeof LiteModel==='undefined')return '';
    let m;try{m=LiteModel.build({view:snapshot.rawCell,exp:snapshot.rawExperiment||{},now:Date.now()/1000});}catch(_){return '';}
    const t0=Number(m.start);if(!Number.isFinite(t0)||t0<=0)return '';
    const firstAt=new Map();
    for(const r of snapshot.rawCell.agent?.timeline||[])if(r?.execution_id&&Number.isFinite(r.at)&&r.at>0&&!(firstAt.get(r.execution_id)<=r.at))firstAt.set(r.execution_id,r.at);
    const must=[{x:model.startX??model.left-160,t:t0}];
    model.attempts.forEach((a,i)=>{const end=Number(m.attempts[i]?.end);if(Number.isFinite(end)&&end>=t0)must.push({x:x(a.index),t:end});});
    const chosen=[...must];
    const practices=[...(model.tryX||new Map())].map(([n,px])=>({x:px,t:firstAt.get('e'+String(n).padStart(6,'0'))})).filter(p=>Number.isFinite(p.t)&&p.t>=t0).sort((a,b)=>a.x-b.x);
    for(const p of practices)if(chosen.every(c=>Math.abs(c.x-p.x)>=FLOW_TIME_GAP))chosen.push(p);
    return chosen.map(c=>`<text class="op-attn-time" x="${c.x}" y="${y}" text-anchor="middle">${flowClock(c.t-t0)}</text>`).join('');
  }
  function agentActivityMarks(snapshot,model) {
    // 11-18 (user, ui改动 02): each try is a small Attempt-style circle (dot = ran through / ✕ = stopped by a safety limit; no ✓, a try that
    // ran is not a solved task), 11-23: one per scene, the scenes of one Try in one capsule (see agentCapsuleInterval).
    const flow=agentFlowOf(snapshot);
    return model.attempts.map((a,index)=>{
      const part=flowPartFor(flow,a.index),version=snapshot.dev_session.versions.find(v=>v.version===a.index+1);
      const gapA=model.xs?(index?model.xs[index-1]:model.startX):model.left+index*model.step-(index?model.step:160),gapB=model.xs?model.xs[index]:model.left+index*model.step;
      if(!part||!part.tries.length)return `<g data-agent-interval="${a.index+1}"></g>`;
      // The version record, when there is one, only adds the reason and the checks/previews caption.
      return agentCapsuleInterval(snapshot,model,{a,capsules:part.requests,activity:version?.before_attempt||{},before:part===flow.current?'before the next submission':`before Submission ${a.index+1}`,gapA,gapB});
    }).join('');
  }
  function agentPlainHelpReason(help) {
    // A delivered hint stays delivered even if its bookkeeping recorded an error (invalid_usage).
    if(help?.delivered===true)return 'The advisor delivered a hint.';
    const reason=String(help?.reason||'');
    if(/evaluation-derived|eval.*boundary/i.test(reason))return 'The question quoted evaluation text, so it was refused before reaching the advisor.';
    if(/budget|limit|quota/i.test(reason))return 'The help request exceeded the available budget.';
    if(/unavailable|error|invalid|failed/i.test(reason))return 'The advisor could not deliver a reply.';
    return help?.delivered?'The advisor delivered a hint.':'No reply was delivered.';
  }
  function agentHintPreview(content) {
    const plain=content.split('\n').filter(line=>!/RuntimeError:|Traceback|(?:stdout|stderr|state_log|trace)\.(?:txt|json)/i.test(line)).join(' ').replace(/\b(?:e\d{6,}|v\d{4,}|[a-f0-9]{32,})\b/g,'').replace(/\s+/g,' ').trim();
    return plain.length>220?plain.slice(0,217).replace(/\s+\S*$/,'')+'…':plain;
  }
  function agentPolicyText(code) {
    const text={
      pending_ask:'Must ask before next submission',
      ask_required:'Submission held: ask first (no charge)',
      forced_fallback:'Asked automatically',
      stuck_within_version:'The same failure repeated in this version',
      same_failure_after_code_change:'The same failure continued after a code change',
      unchanged_repeated_failure:'Unchanged code repeated the previous failure',
      cause_unresolved:'The cause remains unresolved',
      request_after_each_failure:'Help is requested after each failed submission',
      retry_threshold_reached:'The retry limit was reached',
      budget_matched_random_slot:'This submission was selected for random help',
      trusted_memory_matches:'Saved guidance matches this situation',
      agent_requested:'The agent asked for help',
      eval_failed:'The submission failed its review',
      wall_stop:'time limit reached',
      quota_stop:'quota limit reached',
      quota_unavailable:'quota unavailable',
      quota_unreadable_after_probe:'quota reading unavailable after the weekly reset probe',
      assistance_budget_exhausted:'help budget exhausted',
      public_view_unavailable:'the help context is unavailable',
      run_end:'the run ended',
      session_failure:'the session failed',
      fatal:'a fatal error stopped the run',
      cancel:'the run was cancelled',
      pause:'the run was paused',
      next_submit:'before the next submission'
    };
    return Object.hasOwn(text,code)?text[code]:String(code??'');
  }
  function agentPolicyCode(code) {
    return `<span title="${esc(code)}">${esc(agentPolicyText(code))}</span>`;
  }
  function agentFallbackNotice(fallback) {
    const blocked=fallback.forced_fallback_blocked,trigger=fallback.fallback_trigger;
    const raw=blocked?`forced_fallback_blocked: ${blocked}`:`forced_fallback${trigger?' · '+trigger:''}`;
    const text=blocked?`Automatic ask skipped: ${agentPolicyText(blocked)} (no charge)`:`Asked automatically${trigger?' · '+agentPolicyText(trigger):''}`;
    return `<span title="${esc(raw)}">${esc(text)}</span>`;
  }
  // 11-10 run page: a help card is the reply itself. Try, ask kind, delivery, fee and reason are dropped;
  // a help that never reached the robot still says so, so a failure cannot hide behind an empty card.
  function agentHelpCard(help,number) {
    const delivered=help.delivered===true,content=String(help.content||'');
    const v2=help.agent_policy_version==='agent-policy-v2';
    const why=help.forced_fallback_blocked?agentFallbackNotice(help):v2?((help.reason||help.decision?.reason||help.status)?agentPolicyCode(help.reason||help.decision?.reason||help.status):''):esc(agentPlainHelpReason(help));
    const missing=delivered?'':`<p class="op-agent-undelivered" data-agent-help-undelivered>Not delivered${why?` · ${why}`:''}</p>`;
    // Design Q1 (11-10): a quiet number column ("HELP / #1"), a thin rule, then the reply at reading width.
    return `<div class="op-help-q" data-agent-help-card${v2?` data-agent-help-id="${esc(help.help_id)}"`:''} aria-label="Help #${number}"><div class="op-help-q-num" aria-hidden="true"><span>Help</span><b>#${number}</b></div><div class="op-help-q-body">${missing}${content?`<p class="op-agent-hint">${esc(content)}</p>`:delivered?'<p class="op-agent-hint op-help-q-empty">No reply text was recorded.</p>':''}</div></div>`;
  }
  // Few tries read better as sentences; many fit only as ticks.
  function storyListed(tries) {return tries.length<=8;}
  function storyKind(kind) {return {reach:"Can't reach",hold:"Can't hold",other:'Other',done:'Ran without errors'}[kind];}
  function tryName(id) {
    const found=/^e0*(\d+)$/.exec(String(id||''));
    return found?tryTitle(Number(found[1])):String(id||'');
  }
  function storyParts(tries) {
    const parts=[];let run=[];
    const flush=()=>{if(run.length)parts.push({tries:run});run=[];};
    let helps=0;
    tries.forEach(t=>{if(t.submitted){flush();parts.push({attempt:t});}else run.push(t);if(t.help){flush();parts.push({help:t,number:++helps});}});
    flush();return parts;
  }
  function storyCounts(tries) {
    const counts={};tries.forEach(t=>{counts[t.kind]=(counts[t.kind]||0)+1;});
    return Object.keys(counts).sort((a,b)=>counts[b]-counts[a]).map(kind=>[kind,counts[kind]]);
  }
  function tryLabel(t) {return `${t.submitted?`Submission ${t.attempt} · `:''}${tryTitle(t.number)} · ${t.why}`;}
  function agentStory(agent) {
    const tries=agent.tries||[];
    if(!tries.length)return '';
    const cards=storyParts(tries).map((part,index)=>{
      if(part.help)return `<button type="button" class="op-story-card op-story-help" data-story-part="${index}"><small>After ${tryTitle(part.help.number)}</small>Help ${part.number}<small>${part.help.help.provider==='human'?'Person replied':part.help.help.provider==='human_assisted'?'Assisted reply':'AI advisor'}</small></button>`;
      if(part.attempt){const t=part.attempt,result=t.passed===true?'Passed':t.passed===false?'Not passed':'No review';
        return `<button type="button" class="op-story-card op-story-attempt" data-story-part="${index}"><small>${tryTitle(t.number)}</small>Submission ${t.attempt}<small>${result}</small></button>`;}
      const counts=storyCounts(part.tries),first=part.tries[0].number,last=part.tries.at(-1).number;
      return `<button type="button" class="op-story-card" data-story-part="${index}" style="--weight:${Math.max(2,Math.sqrt(part.tries.length)).toFixed(2)}"><small>${first===last?`Practice ${tryNo(first)}`:`Practice ${tryNo(first)}–${tryNo(last)}`}</small><b>${storyListed(part.tries)?`${part.tries.length} ${part.tries.length===1?'practice':'practices'}`:esc(storyKind(counts[0][0]))}</b><span class="op-story-mini">${counts.map(([kind,n])=>`<i data-kind="${kind}" style="flex:${n}"></i>`).join('')}</span></button>`;
    }).join('');
    return `<div class="op-story" data-agent-history><div class="op-story-row">${cards}</div><div class="op-story-drawer" data-story-drawer></div><div class="op-story-caption" data-story-caption role="status"></div></div>`;
  }
  let storyOpen=null,storyPinned=false,storyListRun=null,storyScroll=null;
  function bindAgentHistory(snapshot) {
    const root=view.querySelector('[data-agent-history]');if(!root)return;
    const parts=storyParts(snapshot.agent.tries),row=root.querySelector('.op-story-row'),drawer=root.querySelector('[data-story-drawer]'),caption=root.querySelector('[data-story-caption]');
    // The story row scrolls sideways once it is full: it follows the newest card unless the person scrolled back to read.
    if(row){
      const pinned=storyScroll&&storyScroll.run===snapshot.run.run_id&&!storyScroll.atEnd;
      row.scrollLeft=pinned?storyScroll.left:row.scrollWidth;
      row.addEventListener('scroll',()=>{storyScroll={run:snapshot.run.run_id,left:row.scrollLeft,atEnd:row.scrollLeft+row.clientWidth>=row.scrollWidth-4};},{passive:true});
    }
    const calm=matchMedia('(prefers-reduced-motion:reduce)').matches;
    let timer=0,closing=0,frame=0,pointer=null,ticks=[],rest=[],now=[],aim=[];
    const say=t=>{caption.textContent='';if(!t)return;const name=document.createElement('b');name.textContent=t.submitted?`Submission ${t.attempt} · ${tryTitle(t.number)}`:tryTitle(t.number);caption.append(name,document.createTextNode(t.why));
};
    const paint=()=>drawer.classList.contains('list')||ticks.forEach((tick,i)=>{tick.style.height=20+34*now[i]+'px';tick.style.width=7+7*now[i]+'px';});
    const step=()=>{let moving=false;now.forEach((value,i)=>{const gap=aim[i]-value;if(Math.abs(gap)>.002){now[i]+=gap*.26;moving=true;}else now[i]=aim[i];});paint();frame=moving?requestAnimationFrame(step):0;};
    const wake=()=>{rest.forEach((x,i)=>{const far=pointer==null||calm?Infinity:(pointer-x)/52;aim[i]=Math.exp(-far*far);});if(!frame)frame=requestAnimationFrame(step);};
    const place=card=>{if(matchMedia('(max-width:640px)').matches)card.after(drawer);else row.after(drawer);};
    function open(index) {
      const card=row.querySelector(`[data-story-part="${index}"]`),part=parts[index];if(!card||!part)return;
      if(storyOpen===index&&drawer.classList.contains('open'))return;
      storyOpen=index;row.querySelectorAll('.op-story-card').forEach(c=>c.classList.toggle('open',c===card));place(card);
      drawer.textContent='';drawer.classList.remove('list');delete drawer.dataset.pick;ticks=[];rest=[];now=[];aim=[];pointer=null;
      const col=(cols,title,text)=>{if(!text)return;const box=document.createElement('div'),head=document.createElement('b'),body=document.createElement('p');head.textContent=title;body.textContent=text;box.append(head,body);cols.append(box);};
      if(part.help){const h=part.help.help,cols=document.createElement('div');cols.className='op-story-cols';col(cols,'Why it asked',h.why);col(cols,h.provider==='human'?'Your reply':h.provider==='human_assisted'?'Assisted reply (not a person)':'The advisor said',h.content);drawer.append(cols);drawer.classList.add('open','note');say(null);return;}
      if(part.attempt){const t=part.attempt,verdict=document.createElement('span');verdict.className='op-story-verdict'+(t.passed===true?' ok':'');verdict.textContent=t.passed===true?'Passed':t.passed===false?'Not passed':'No review';
        const cols=document.createElement('div');cols.className='op-story-cols';
        if(t.passed===null)col(cols,'What happened',t.review_error==='timeout'?'The review timed out, so this submission has no verdict.':'No review was recorded for this submission.');else col(cols,t.passed?'What happened':'What went wrong',t.wrong||t.review||t.why);if(t.passed===false)col(cols,'Next',t.next);drawer.append(verdict,cols);drawer.classList.add('open','note');say(null);return;}
      drawer.classList.remove('note');
      const first=part.tries[0].number,last=part.tries.at(-1).number,summary=document.createElement('div');summary.className='op-story-summary';const range=document.createElement('b');range.textContent=first===last?`Practice ${tryNo(first)}`:`Practice ${tryNo(first)}–${tryNo(last)}`;summary.append(range);let pinned=null;
      storyCounts(part.tries).forEach(([kind,count])=>{const chip=document.createElement('button');chip.type='button';chip.innerHTML=`<i data-kind="${kind}"></i>${esc(storyKind(kind))} <b>${count}</b>`;
        chip.addEventListener('mouseenter',()=>{drawer.dataset.pick=kind;});chip.addEventListener('mouseleave',()=>{if(pinned)drawer.dataset.pick=pinned;else delete drawer.dataset.pick;});
        chip.addEventListener('click',()=>{pinned=pinned===kind?null:kind;summary.querySelectorAll('button').forEach(b=>b.classList.toggle('pin',b===chip&&pinned===kind));if(pinned)drawer.dataset.pick=pinned;else delete drawer.dataset.pick;});summary.append(chip);});
      const listed=storyListed(part.tries),line=document.createElement('div');line.className=listed?'op-story-list':'op-story-ticks';
      ticks=part.tries.map(t=>{const tick=document.createElement('button');tick.type='button';tick.dataset.kind=t.kind;if(listed)tick.innerHTML=`<b>${tryTitle(t.number)}</b><i data-kind="${esc(t.kind)}"></i><span>${esc(t.why)}</span>`;if(t.help)tick.classList.add('help');tick.setAttribute('aria-label',`${tryTitle(t.number)}: ${t.why}`);tick.addEventListener('mouseenter',()=>say(t));tick.addEventListener('focus',()=>say(t));tick.addEventListener('click',()=>{ticks.forEach(k=>k.classList.toggle('on',k===tick));say(t);const shown=t.submitted?currentSnapshot.attempts.find(a=>a.index===t.attempt-1):currentSnapshot.try_attempts?.find(a=>a.try_number===t.number);if(shown){stored(`attention.history:${snapshot.run.run_id}`,shown.attempt_id);render(currentSnapshot);view.querySelector('[data-execution-viewer]')?.scrollIntoView({block:'start'});}});line.append(tick);return tick;});
      drawer.append(...(listed?[line]:[summary,line]));drawer.classList.add('open');drawer.classList.toggle('list',listed);now=ticks.map(()=>0);aim=ticks.map(()=>0);
      const box=drawer.getBoundingClientRect();rest=ticks.map(k=>{const r=k.getBoundingClientRect();return r.left-box.left+r.width/2;});
    }
    function close(){storyOpen=null;drawer.classList.remove('open','note');row.querySelectorAll('.op-story-card').forEach(c=>c.classList.remove('open'));}
    const keep=()=>clearTimeout(closing),later=()=>{keep();if(!storyPinned)closing=setTimeout(close,500);};
    row.querySelectorAll('.op-story-card').forEach(card=>{const index=Number(card.dataset.storyPart);
      card.addEventListener('mouseenter',()=>{keep();clearTimeout(timer);if(!storyPinned)timer=setTimeout(()=>open(index),160);});
      card.addEventListener('mouseleave',()=>{clearTimeout(timer);later();});
      card.addEventListener('click',()=>{clearTimeout(timer);keep();if(storyPinned&&storyOpen===index){storyPinned=false;close();return;}storyPinned=true;open(index);});});
    drawer.addEventListener('mouseenter',keep);
    drawer.addEventListener('mouseleave',()=>{pointer=null;wake();later();});
    drawer.addEventListener('pointermove',event=>{pointer=event.clientX-drawer.getBoundingClientRect().left;wake();});
    if(storyOpen!=null){const last=storyOpen;storyOpen=null;open(last);}
    else if(storyListRun!==snapshot.run.run_id&&parts.at(-1)?.tries&&storyListed(parts.at(-1).tries)){storyListRun=snapshot.run.run_id;storyPinned=true;open(parts.length-1);}
  }
  // 11-18 (user: disliked the checkbox row and the skip/advisor footer): skip is the last quick reply; no 代填 tick
  // anywhere (user: use the Remote look everywhere). The hidden, never-checked input keeps the form's assisted field false.
  function agentReplyForm(wait) {
    const draft=stored('attention.agent-reply:'+wait.execution_id)||'';
    return `<form class="op-reply" data-agent-reply data-cell="${esc(wait.cell)}" data-execution-id="${esc(wait.execution_id)}"><div class="op-reply-ask"><div class="op-reply-face"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="4" y="8" width="16" height="11" rx="3"/><path d="M12 8V4"/><circle cx="12" cy="3" r="1"/><path d="M9 13v1M15 13v1"/></svg></div><div class="op-reply-bubble"><small>Robot</small>${esc(wait.question)}</div></div>${operatorQuickReplies().replace(/<\/div>$/,`${HumanReply.skipButton(currentSnapshot?.agent?.help_mode==='human_only'?'Skip — no hint this time':'Not sure — let the AI answer')}</div>`)}<div class="op-reply-compose"><textarea name="content" maxlength="2000" rows="1" required aria-label="Your reply" placeholder="Write a short tip…">${esc(draft)}</textarea><button class="op-reply-send" type="submit" aria-label="Send reply"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg></button></div><input type="checkbox" name="assisted" hidden><p data-agent-reply-message role="status"></p></form>`;
  }
  function agentPolicyHelp(snapshot) {
    const agent=snapshot.agent,rows=attentionLedger(snapshot).rows;
    const pending=agent.pending_ask,fallback=agent.forced_fallback;
    const notices=[pending?`${agentPolicyCode('pending_ask')} · ${agentPolicyCode(pending.reason)} <small>${esc(tryName(pending.execution_id))}</small>`:'',
      ...(agent.ask_required||[]).map(r=>`${agentPolicyCode('ask_required')} <small>${esc(r.id)}</small>`),
      fallback?`${agentFallbackNotice(fallback)} <small>${esc(tryName(fallback.execution_id))}</small>`:''].filter(Boolean);
    // On Remote everyone can read a run; only its owner is asked. The reply form also decides the page-wide alert.
    const wait=root.dataset.remote==='1'&&snapshot.lobby?.mine!==true?null:agent.human_wait,heading=wait?operatorHeading('04','YOUR MOVE',`<b data-agent-reply-countdown data-deadline="${wait.deadline_at}" data-seconds="${wait.seconds}"></b>`):operatorHeading('04','HELP &amp; REPLIES','');
    return `<section class="panel detail ab-current-request${wait?' op-reply-live':''}" data-core-region="request" data-state="${wait?'waiting':'idle'}" aria-label="Help and replies">${heading}${wait?agentReplyForm(wait):''}${DEBUG_VIEW?agentStory(agent):''}<div data-agent-policy-status>${notices.map(n=>`<p role="status">${n}</p>`).join('')}${agent.active_help?'<p role="status">Advisor request pending</p>':''}</div>${!rows.length&&!(agent.tries||[]).length?'<p>No help requests recorded.</p>':''}</section>`;
  }
  function agentAttemptCard(version,before=true,snapshot=null) {
    const story=version.story||{},activity=version.before_attempt||{},help=version.help_content;
    const passed=version.evaluator_review?.passed;
    const result=`${version.native_success===true?'Solved':'Not solved'} · Eval ${passed===true?'pass':passed===false?'fail':version.eval_unavailable?'did not run':'unavailable'}`;
    return `<div data-agent-attempt-card="${version.version}"><div class="op-agent-card-head"><b>Submission ${version.version}</b><span class="op-agent-chip ${version.native_success===true?'solved':'failed'}">${esc(result)}</span>${passed===false&&agentStoryReason(version)?`<span class="op-agent-chip failed" data-agent-failure-reason>${esc(agentStoryReason(version))}</span>`:''}${version.eval_unavailable?`<span class="op-agent-chip refused" data-eval-did-not-run>Eval did not run · ${esc(version.eval_unavailable)}</span>`:''}${snapshot?continueButton(snapshot,version.version):''}</div>${before?`<div class="op-agent-before"><span>Before this submission</span>${help?`<span class="op-agent-chip ${help.delivered?'advisor':'refused'}">${help.delivered?`${help.provider==='human'?'Person replied':help.provider==='human_assisted'?'Assisted reply':'Advisor hint'} · ${helpMin(help.provider==='human_assisted'?0:Number(help.hint_human_seconds)||0)}`:'help not delivered'}</span>`:''}${agentTrySummary(activity)}</div>`:''}</div>`;
  }
  function agentTryCard(snapshot,number) {
    const tries=snapshot.agent?.tries||[],t=tries.find(x=>x.number===number);if(!t)return '';
    const next=tries.find(x=>x.submitted&&x.number>number),before=next?`before Submission ${next.attempt}`:'before the next submission';
    const rec=[...(snapshot.attempts||[]),...(snapshot.try_attempts||[])].find(a=>a.try_number===number);
    const state=t.ok?'<span class="op-try-state">Execution completed</span>':'<span class="op-try-state stopped">Stopped</span>';
    const watch=rec?`<button type="button" class="op-try-watch" data-try-watch="${esc(rec.attempt_id)}">Watch <span aria-hidden="true">→</span></button>`:'<small class="op-try-norec">No recording</small>';
    const help=t.help?`<p class="op-try-help"><b>${t.help.provider==='human'?'Person replied':t.help.provider==='human_assisted'?'Assisted reply':'Advisor hint'} before this practice</b> · ${esc(t.help.why||'')}</p>`:'';
    // 11-18 (user: "too ugly"): one tidy row — title + state on the left, Watch → and × on the right, never wrapping apart.
    return `<div class="op-try-card${t.ok?'':' stopped'}" data-try-card="${esc(number)}"><div class="op-try-head"><div class="op-try-title"><b>${esc(tryTitle(number))}</b><small>${esc(before)}</small>${state}</div><div class="op-try-actions">${watch}</div></div><p class="op-try-why">${esc(t.why||'No reason was recorded.')}</p>${help}</div>`;
  }
  function agentTimelineDetail(snapshot,helpRow) {
    if(chatActive(snapshot))return '';  // 11-18 experiment: the conversation below the chart is the detail
    if(helpRow)return agentHelpCard(helpRow.help,attentionLedger(snapshot).rows.findIndex(r=>r.id===helpRow.id)+1);
    const tryNumber=Number(stored(`attention.try:${snapshot.run.run_id}`));
    if(tryNumber){const card=agentTryCard(snapshot,tryNumber);if(card)return card;}
    const attempt=snapshot.attempts.find(a=>a.attempt_id===stored(`attention.history:${snapshot.run.run_id}`));
    const version=snapshot.dev_session.versions.find(v=>v.version===attempt?.dev_version);
    return version?agentAttemptCard(version,true,snapshot):'';  // 11-18: no instruction text; the marks have tooltips
  }
  function agentFullStory(snapshot) {
    const versions=snapshot.dev_session.versions,rows=attentionLedger(snapshot).rows;
    const row=(label,body,kind='')=>`<li class="op-agent-story-row ${kind}"><div class="op-agent-story-node">${label}</div><div>${body}</div></li>`;
    const work=activity=>row('Explore &amp; practice',`<div class="op-agent-before">${(activity.exploration||[]).map(text=>`<span>${esc(text)}</span>`).join('')}${agentActivityCaption(activity)?`<span>${esc(agentActivityCaption(activity))}</span>`:''}${agentTrialChips(activity)}</div>`);
    const activities=[...versions.map(v=>v.before_attempt||{}),snapshot.dev_v2?.trailing_activity||{}];
    const frankaRun=snapshot.dev_session?.locked?.config?.embodiment==='franka'||snapshot.rawExperiment?.selection?.embodiment==='franka';
    let flow=row('Start',`Seed ${esc(frankaRun&&Number(snapshot.run.seed)===0?'not recorded':snapshot.run.seed??'not recorded')}`);
    for(const [index,help] of rows.entries())if(help.nextIndex===0)flow+=row('Help',agentHelpCard(help.help,index+1));
    for(const version of versions){
      flow+=work(version.before_attempt||{});
      flow+=row(`<span class="op-agent-story-circle" aria-hidden="true">${version.native_success===true?'✓':'✕'}</span><b>Submission ${version.version}</b>`,agentAttemptCard(version,false,snapshot),version.native_success===true?'solved':'failed');
      for(const [index,help] of rows.entries())if(help.nextIndex===version.version)flow+=row('Help',agentHelpCard(help.help,index+1));
    }
    if(snapshot.dev_v2?.trailing_activity)flow+=work(snapshot.dev_v2.trailing_activity);
    const ledger=attentionLedger(snapshot);
    flow+=row(ledger.terminal?(ledger.solved?'Completed':'Ended'):'In progress',`${versions.length} of ${ledger.maximum} submissions`,ledger.solved?'solved':'');
    return `<dialog class="op-agent-story" data-agent-story aria-labelledby="agent-story-title"><header><h3 id="agent-story-title">How the run got there</h3><button type="button" data-agent-story-close aria-label="Close full story">Close ×</button></header><p>${versions.length} submissions · ${activities.reduce((n,a)=>n+(a.trials?.length||0),0)} trial runs · ${activities.reduce((n,a)=>n+(a.checks||0),0)} reach checks · ${rows.length} help requests</p><ol>${flow}</ol>${agentTrialLegend(activities.flatMap(a=>a.trials||[]))?`<div class="op-attn-legend">${agentTrialLegend(activities.flatMap(a=>a.trials||[]))}</div>`:''}</dialog>`;
  }
  function bindAgentStory(snapshot) {
    const dialog=view.querySelector('[data-agent-story]'),entry=view.querySelector('[data-agent-story-open]');
    if(!dialog||!entry)return;
    const key=`attention.agent-story:${snapshot.run.run_id}`;
    const close=()=>{stored(key,null);dialog.close();entry.focus({preventScroll:true});};
    dialog.agentStoryClose=close;
    entry.addEventListener('click',()=>{stored(key,'open');dialog.showModal();});
    dialog.querySelector('[data-agent-story-close]').addEventListener('click',close);
    dialog.addEventListener('cancel',event=>{event.preventDefault();close();});
    dialog.addEventListener('scroll',()=>stored(key+':scroll',String(dialog.scrollTop)));
    if(stored(key)==='open'){dialog.showModal();dialog.scrollTop=Number(stored(key+':scroll'))||0;}
  }
  function agentReplayEvents(events,version) {
    if(version.evaluator_review?.passed!==false&&version.native_success!==false)return events;
    // Sensor reads after the final action do not mean execution continued.
    const last=events.findLastIndex(event=>!['started','running'].includes(event.status)
      && !/^(sensors\.|.*\.(?:get_observation|get_state|get_full_state|state)$)/.test(event.operation||''));
    return events.map((event,index)=>index===last&&(event.status==='rejected'||event.rejected===true||event.result?.rejected===true)
      ? {...event,recorded_status:event.status,status:'failed',error:event.error||{message:event.result?.reason||event.reason||'Move refused'}}:event);
  }
  // 11-27 (owner: "Fix first-screen loading"): a run with many versions read every version's packets and every try's and
  // scene's replay before the page could show (EASY15b stack_bowls: 16 versions, 191 requests, 10-11 s cold), which also
  // held every deploy at the page performance gate. The first screen now reads only the newest FIRST_SCREEN_VERSIONS
  // executed versions (packets, frames, their extra scenes) and the newest FIRST_SCREEN_TRIES tries; the page then reads
  // the rest in the background and redraws with everything. scripts/attentionbench/perf_check.py reads both numbers here.
  const FIRST_SCREEN_VERSIONS=2,FIRST_SCREEN_TRIES=4;
  function firstScreenScope(cell){
    const compat=cell.dev_v2_compat||{};
    const executed=new Set((compat.jobs||[]).filter(j=>j.kind==='execute'&&(j.receipt||j.review_evidence)?.bundle).map(j=>j.version));
    const versions=(compat.versions||[]).map(v=>v.version).filter(v=>executed.has(v)).sort((a,b)=>a-b).slice(-FIRST_SCREEN_VERSIONS);
    const tries=(cell.agent?.tries||[]).map(t=>t.number).sort((a,b)=>a-b).slice(-FIRST_SCREEN_TRIES);
    const total=(compat.versions||[]).length+(cell.agent?.tries||[]).length;
    return total>FIRST_SCREEN_VERSIONS+FIRST_SCREEN_TRIES?{versions:new Set(versions),tries:new Set(tries)}:null;
  }
  async function agentWorkspaceSnapshot(s,cell,experiment,{firstScreen=null}={}) {
    const compat=cell.dev_v2_compat;
    const session={...s,first_screen:firstScreen,agent:cell.agent,first_success:cell.first_success||s.first_success,
      best_scene:cell.best_scene||s.best_scene,pending_seed_drawn:!!cell.pending_seed_drawn,
      tiers_unknown:!!cell.tiers_unknown,locked:{...s.locked,config:{...s.locked.config,eval_agent:{enabled:true}}}};
    const snapshot=await devV2WorkspaceSnapshot(session,compat,experiment);
    snapshot.agent=cell.agent;
    for(const version of snapshot.dev_session.versions||[]){
      if(version.scenes_total!==3)continue;
      const attempt=snapshot.attempts.find(a=>a.dev_version===version.version);
      if(!attempt)continue;
      const passed=version.scenes_passed===3;
      if(snapshot.eval?.native_outcomes?.[attempt.attempt_id])snapshot.eval.native_outcomes[attempt.attempt_id].native_success=passed;
      if(!passed&&attempt.status==='succeeded')attempt.status='failed';
      for(const node of snapshot.attempt_dags?.[attempt.attempt_id]?.dag?.nodes||[])node.goal_status=passed?'succeeded':'failed';
    }
    const latest=snapshot.attempts.at(-1);
    if(latest&&snapshot.eval?.native_outcomes?.[latest.attempt_id])
      snapshot.eval.native_success=snapshot.eval.native_outcomes[latest.attempt_id].native_success;
    if(compat.memory_visibility==='validation_override')snapshot.memory_visibility=compat.memory_visibility;
    snapshot.task_plan.max_attempts=cell.agent.limits.formal_versions;
    snapshot.requests=[];snapshot.responses={};snapshot.response_evidence={};
    for(const interval of compat.help_intervals||[]){
      const help=interval.help_content,before=snapshot.attempts.find(a=>a.dev_version===interval.after_version);
      const id=interval.help_id?`${cell.key}:${interval.help_id}`:`${cell.key}:v${interval.version}:help`,responseId=help.delivered?id+':response':null;
      snapshot.requests.push({request_id:id,response_id:responseId,run_id:s.session_id,attempt_id:before?.attempt_id,
        request_type:'hint',state:help.delivered?'answered':['pending','dispatching'].includes(help.status)?'pending':'rejected',mode:'automatic',created_at:interval.reserved_at,
        reason:(help.delivered?help.decision?.reason:help.reason)||'Recorded assistance',request_view:interval.request_view,agent_help:help});
      if(help.delivered)snapshot.responses[responseId]={response_id:responseId,request_id:id,responder:help.provider==='human_assisted'?'human_assisted':help.provider==='human'?'human':'advisor_proxy',response_type:'hint',content:help.content||'',created_at:interval.settled_at};
    }
    snapshot.attention_control.read_only=true;
    // While a try runs its frames are live; between tries the page shows the latest try's recording.
    const agentCell=`/api/dev-v2/experiments/${encodeURIComponent(cell.experiment_id)}/cells/${encodeURIComponent(cell.key)}`;
    snapshot.agent.files_base=agentCell+'/agent/files/';
    const liveView=(key,name)=>[key,{name,preview_url:`${agentCell}/live/frame${key==='external'?'':`?view=${key}`}`,state_url:`${agentCell}/live${key==='external'?'':`?view=${key}`}`}];
    Object.assign(snapshot.station,cell.agent.executing?{camera_url:agentCell+'/live/frame',camera_preview_url:agentCell+'/live/frame',camera_state_url:agentCell+'/live',camera_views:Object.fromEntries((isFrankaSession(s)?[['external','Overview'],['side','Side'],['top','Top-down'],['left_wrist','Wrist']]:[['external','Overview'],['side','Side'],['top','Top-down'],['left_wrist','Left wrist'],['right_wrist','Right wrist']]).map(row=>liveView(...row))),camera_monitor_v2:true,camera_combined:true,camera_monitor_terminal:false,camera_monitor_identity:`${cell.key}:${cell.agent.executing}`}
      :{camera_url:null,camera_preview_url:null,camera_state_url:null,camera_views:null,camera_monitor_v2:false,camera_combined:false});
    await Promise.all([addAgentTries(snapshot,cell,session),addAgentScenes(snapshot,cell,session)]);
    // 11-22: each attempt's frame list is read all at once up front (it was read one attempt after another).
    const inScope=v=>!firstScreen||firstScreen.versions.has(v.version);
    for(const v of snapshot.dev_session.versions){if(!v.frames||!inScope(v))continue;const k=JSON.stringify(['agent-frames',cell.key,v.frames.sha256]);if(devEvidenceCache.get(k))continue;
      const p=readDevEvidence(snapshot.dev_session,v.frames);devEvidenceCache.set(k,p);p.catch(()=>devEvidenceCache.delete(k));}
    for(const version of snapshot.dev_session.versions){
      const trace=Object.values(snapshot.traces).find(t=>t.attempt_id===`attempt:${cell.key}:${version.version-1}`);
      if(trace)trace.events=agentReplayEvents(trace.events,version);
      if(!trace||!version.frames||!inScope(version))continue;
      for(const media of trace.evidence){
        const name=media.kind==='advisor_replay'?'advisor_replay.mp4':`${media.kind}.mp4`;
        if(version.replays?.[name])media.media_url=devFile(snapshot.dev_session,version.replays[name].uri);
      }
      try {
        const key=JSON.stringify(['agent-frames',cell.key,version.frames.sha256]);
        let frames=await devEvidenceCache.get(key);
        if(!frames){frames=await readDevEvidence(snapshot.dev_session,version.frames);devEvidenceCache.set(key,frames);}
        const first=new Map();for(const frame of frames)if(!first.has(frame.view))first.set(frame.view,frame);
        // Parity with one-call: a recorded still is only a fallback for a view with no video.
        const videoFor=view=>version.replays?.[view==='overview'?'advisor_replay.mp4':`advisor_replay_${view}.mp4`];
        for(const [view,frame] of first)if(!videoFor(view))trace.evidence.push({kind:view==='overview'?'recording_frame':`recording_frame_${view}`,mime_type:isFrankaSession(s)&&frame.filename.endsWith('.jpg')?'image/jpeg':'image/png',media_url:devFile(snapshot.dev_session,`agent-view/executions/${version.execution_id}/${frame.filename}`),sha256:frame.sha256});
      } catch(error){snapshot.dev_evidence_gaps.push(`v${version.version} frames: ${error.message}`);}
    }
    return snapshot;
  }
  // A try that was never submitted has no attempt, so it joins the replay panel beside them: it must not count as the run's latest attempt.
  const agentTryReplays=new Map(),agentTryFetches=new Map();
  function videoOnlyReplay(t) {
    return {recording:{video_saved:true},views:{external:{status:'saved',label:'Overview',video:'advisor_replay.mp4'}},
      replays:{'advisor_replay.mp4':{uri:t.video,sha256:String(t.video).split('/')[2]||null}},sdk_events:[],error:null};
  }
  async function addAgentTries(snapshot,cell,session) {
    // 11-24: a submit whose version was never recorded (the run died after it) has no attempt; its own recording stays playable as a try.
    const versioned=new Set((cell.dev_v2_compat?.versions||[]).map(v=>v.execution_id).filter(Boolean));
    const tries=(cell.agent.tries||[]).filter(t=>t.video&&(!t.submitted||!versioned.has(t.execution_id)));
    const scope=session.first_screen;
    await Promise.all(tries.filter(t=>!scope||scope.tries.has(t.number)).filter(t=>tryReplayDue(agentTryReplays.get(t.video),agentTryFetches.get(t.video),Date.now())).map(async t=>{
      const now=Date.now(),fetched=agentTryFetches.get(t.video)||{first:now};fetched.last=now;agentTryFetches.set(t.video,fetched);
      const response=await fetch(`${snapshot.agent.files_base}compat/${t.execution_id}/replay.json`,{cache:'no-store'}).catch(()=>null);
      if(response?.ok)agentTryReplays.set(t.video,await response.json());
    }));
    snapshot.try_attempts=[];
    for(const t of tries) {
      // 11-24: the story row says the try has a recording (t.video, keyed by its digest). If its replay.json cannot be read, the try is
      // still playable from that one file; the page keeps asking for replay.json (views, trim) and uses it when it arrives.
      const raw=agentTryReplays.get(t.video)||videoOnlyReplay(t);
      const attemptId=`try:${cell.key}:${t.number}`,traceId=`${session.session_id}:${t.execution_id}`;
      const saved=Object.entries(raw.views||{}).filter(([key,row])=>row?.status==='saved'&&raw.replays?.[row.video]);
      if(isFrankaSession(session)&&!saved.some(([key])=>key==='external')&&raw.replays?.['advisor_replay.mp4'])saved.unshift(['external',{label:'Recorded camera',video:'advisor_replay.mp4',width:raw.recording?.source_width,height:raw.recording?.source_height}]);
      const order=['external','side','top','left_wrist','right_wrist'];saved.sort((a,b)=>order.indexOf(a[0])-order.indexOf(b[0]));
      const views=saved.length?Object.fromEntries(saved.map(([key,row])=>[key,{name:row.label||key,width:row.width,height:row.height}])):null;
      const evidence=saved.map(([key,row])=>({kind:key==='external'?'advisor_replay':`advisor_replay_${key}`,mime_type:'video/mp4',media_url:devFile(session,raw.replays[row.video].uri),evidence_id:raw.replays[row.video].sha256}));
      const events=(raw.sdk_events||[]).map((event,index)=>({...event,event_id:`${traceId}:${index}`,sequence:index,event_type:'sdk.call',operation:[event.source,event.operation].filter(Boolean).join('.')}));
      snapshot.traces[traceId]={trace_id:traceId,execution_id:t.execution_id,attempt_id:attemptId,events,recording:views?{...raw.recording,views}:raw.recording,evidence,
        failure:raw.error?{stage:'execution',error_type:'ExecutionError',message:typeof raw.error==='string'?raw.error:raw.error.message||JSON.stringify(raw.error)}:null};
      if(trimUsable(raw.recording?.trim,views))attachTrim(snapshot.traces[traceId],raw.recording.trim,session);
      snapshot.try_attempts.push({attempt_id:attemptId,index:t.number-1,try_number:t.number,try_label:tryLabel(t),dev_version:0,status:t.ok?'succeeded':'failed',started_at:null,ended_at:null,execution_complete:true});
    }
  }
  // Extra-scene runs of a submitted attempt: replays for people, one per other scene, joined to their attempt by scene_of.
  const agentSceneReplays=new Map(),agentSceneFetches=new Map();
  async function addAgentScenes(snapshot,cell,session) {
    snapshot.scene_attempts=[];
    const rows=Object.entries(cell.agent.scenes||{}).flatMap(([vid,list])=>list.map(s=>({...s,version:Number(vid.slice(1))})));
    const scope=session.first_screen;
    await Promise.all(rows.filter(s=>!scope||scope.versions.has(s.version)).filter(s=>s.video&&tryReplayDue(agentSceneReplays.get(s.video),agentSceneFetches.get(s.video),Date.now())).map(async s=>{
      const now=Date.now(),fetched=agentSceneFetches.get(s.video)||{first:now};fetched.last=now;agentSceneFetches.set(s.video,fetched);
      const response=await fetch(`${snapshot.agent.files_base}compat/${s.execution_id}/replay.json`,{cache:'no-store'}).catch(()=>null);
      if(response?.ok)agentSceneReplays.set(s.video,await response.json());
    }));
    for(const s of rows) {
      const attemptId=`scene:${cell.key}:${s.execution_id}`,traceId=`${session.session_id}:${s.execution_id}`;
      snapshot.scene_attempts.push({attempt_id:attemptId,index:s.version-1,dev_version:s.version,scene_of:`attempt:${cell.key}:${s.version-1}`,scene_label:s.label,seed:s.seed,tier:s.tier,reason:s.reason,
        failed_step:s.failed_step,operation:s.operation,eval:s.eval,eval_reason:s.eval_reason,eval_rule:s.eval_rule,
        status:s.passed?'succeeded':'failed',started_at:null,ended_at:null,execution_complete:true});
      const raw=agentSceneReplays.get(s.video);if(!raw)continue;
      const saved=Object.entries(raw.views||{}).filter(([key,row])=>row?.status==='saved'&&raw.replays?.[row.video]);
      if(isFrankaSession(session)&&!saved.some(([key])=>key==='external')&&raw.replays?.['advisor_replay.mp4'])saved.unshift(['external',{label:'Recorded camera',video:'advisor_replay.mp4',width:raw.recording?.source_width,height:raw.recording?.source_height}]);
      const order=['external','side','top','left_wrist','right_wrist'];saved.sort((a,b)=>order.indexOf(a[0])-order.indexOf(b[0]));
      const views=saved.length?Object.fromEntries(saved.map(([key,row])=>[key,{name:row.label||key,width:row.width,height:row.height}])):null;
      const evidence=saved.map(([key,row])=>({kind:key==='external'?'advisor_replay':`advisor_replay_${key}`,mime_type:'video/mp4',media_url:devFile(session,raw.replays[row.video].uri),evidence_id:raw.replays[row.video].sha256}));
      const events=(raw.sdk_events||[]).map((event,index)=>({...event,event_id:`${traceId}:${index}`,sequence:index,event_type:'sdk.call',operation:[event.source,event.operation].filter(Boolean).join('.')}));
      snapshot.traces[traceId]={trace_id:traceId,execution_id:s.execution_id,attempt_id:attemptId,events,recording:views?{...raw.recording,views}:raw.recording,evidence,
        failure:raw.error?{stage:'execution',error_type:'ExecutionError',message:typeof raw.error==='string'?raw.error:raw.error.message||JSON.stringify(raw.error)}:null};
      if(trimUsable(raw.recording?.trim,views))attachTrim(snapshot.traces[traceId],raw.recording.trim,session);
    }
  }
  function devV2State(cellState, experimentState) {
    if(['needs_review','cancelled','condition_invalid','failed','stopped','budget_exhausted','not_started','paused'].includes(experimentState))
      return experimentState;
    if(['planned','running'].includes(cellState) && ['running','completed'].includes(experimentState))
      return experimentState;
    return cellState;
  }
  async function devV2WorkspaceSnapshot(s, cell, experiment) {
    const lifecycle=cell.lifecycle;
    const state=devV2State(cell.state,experiment?.state||s.experiment_state);
    const reason=experiment?.reason||cell.reason;
    const terminal = ['completed','failed','cancelled','condition_invalid','needs_review','stopped','budget_exhausted','not_started'].includes(state)
      || ['terminal','review'].includes(lifecycle?.phase);
    const reserved = Object.fromEntries(Object.keys(cell.budget).map(k => [k,0]));
    for (const job of cell.jobs.filter(j => ['reserved','claimed','needs_review'].includes(j.state))) {
      for (const [key,value] of Object.entries(job.reservation || {})) reserved[key] = (reserved[key] || 0) + value;
    }
    const budget = {...cell.budget,model_calls:cell.budget.dev_calls,tokens:cell.budget.provider_tokens,wall_seconds:(cell.ledger.goal.wall_limit??cell.ledger.goal.limits.wall_seconds)};
    const cacheHelpUsed=cell.jobs.filter(j=>j.kind==='cache'&&j.state==='settled').reduce((total,j)=>total+(j.actual?.help_count||0),0);
    const cacheHelpHeld=cell.jobs.filter(j=>j.kind==='cache'&&['reserved','claimed','needs_review'].includes(j.state)).reduce((total,j)=>total+(j.reservation?.help_count||0),0);
    const used = {...cell.used,help_count:Math.max(0,cell.used.help_count-cacheHelpUsed),model_calls:cell.used.dev_calls,tokens:cell.used.provider_tokens,wall_seconds:cell.ledger.goal.wall_used};
    reserved.help_count=Math.max(0,reserved.help_count-cacheHelpHeld);
    reserved.model_calls=reserved.dev_calls;reserved.tokens=reserved.provider_tokens;reserved.wall_seconds=0;
    const remaining = Object.fromEntries(Object.keys(budget).map(k=>[k,Math.max(0,(budget[k]||0)-(used[k]||0)-(reserved[k]||0))]));
    remaining.wall_seconds=cell.ledger.goal.wall_remaining;
    const control = {binding:{allowed_policies:launchOptions?.dev_v2?.policies||[]},active_policy:cell.policy_id,
      read_only:terminal||cell.mode!=='interactive',reason:cell.mode==='interactive'?'Switches apply before the next model version; this session is excluded from comparison.':'Frozen experimental policy; independent results are display only.'};
    const session = {...s,channel:'dev_v2',key:cell.key,experiment_id:cell.experiment_id,artifact_dir:cell.artifact_dir,
      versions:cell.versions,jobs:cell.jobs,budget,used,reserved,remaining,reason,state,lifecycle:cell.lifecycle,
      model:s.model||cell.model||launchOptions?.dev_loop?.model,attention_control:control};
    const snapshot = await devWorkspaceSnapshot(session);
    snapshot.dev_v2=cell;
    snapshot.dev_v2_selection=experiment?.selection||null;
    snapshot.memory={...(snapshot.memory||{control:launchOptions?.dev_v2?.memory?{can_operate:false}:null,ingestion:[],uses:[],records:{}}),dev_v2:cell.planner_memory||{queues:[],validations:[],retrievals:[],generations:[],receipts:[],empty:true}};
    snapshot.model_token_accounting=s.locked?.config?.model_source==='codex'
      ? {Dev:'Recorded; no token cap',Advisor:'Recorded; no token cap',Eval:'Recorded; no token cap'}
      : launchOptions?.dev_v2?.model_token_accounting || null;
    snapshot.dev_eval_enabled=s.locked?.config?.eval_agent?.enabled===true;
    snapshot.dev_session.versions=cell.versions;
    if(snapshot.dev_eval_enabled)snapshot.resources.eval_calls={used:cell.eval_usage?.eval_calls??cell.used.eval_calls??0,limit:null};
    snapshot.run.status=terminal?(['completed','failed','cancelled','condition_invalid','needs_review','stopped','budget_exhausted','not_started'].includes(state)?state:'needs_review')
      :lifecycle && lifecycle.phase!=='sdk'?lifecycle.phase:'running';
    snapshot.run.policy_id=cell.policy_id;
    snapshot.station.status=terminal?'ended':lifecycle && lifecycle.phase!=='sdk'?lifecycle.phase:'running';
    const monitorBase=`/api/dev-v2/experiments/${encodeURIComponent(cell.experiment_id)}/cells/${encodeURIComponent(cell.key)}/live`;
    const previousIdentity=v2MonitorIdentities.get(cell.key);
    const version=cell.active_version ?? cell.versions.at(-1)?.version ?? null;
    const episode=cell.active_episode || (terminal && previousIdentity?.version===version ? previousIdentity.episode : '');
    v2MonitorIdentities.set(cell.key,{episode,version});
    // Extra live angles exist only while an attempt runs; a finished run is browsed through its saved replays.
    const liveViews=terminal?null:Object.fromEntries([['external','Overview',1280,720],['side','Side',960,540],['top','Top-down',960,540],['left_wrist','Left wrist',960,540],['right_wrist','Right wrist',960,540]]
      .filter(([key])=>isFrankaSession(s)?key!=='right_wrist':!launchOptions?.dev_v2?.bridge_schema||key==='external').map(([key,name,width,height]) => [key,{name:isFrankaSession(s)&&key==='left_wrist'?'Wrist':name,width,height,preview_url:monitorBase+'/frame'+(key==='external'?'':'?view='+key),state_url:monitorBase+(key==='external'?'':'?view='+key)}]));
    if(terminal)Object.assign(snapshot.station,{camera_url:null,camera_preview_url:null,camera_state_url:null,camera_views:null,camera_monitor_v2:false,camera_monitor_terminal:true});
    else if(!lifecycle || lifecycle.phase==='sdk')Object.assign(snapshot.station,{camera_url:monitorBase+'/frame',camera_preview_url:monitorBase+'/frame',camera_views:liveViews,
      camera_state_url:monitorBase,camera_monitor_v2:true,camera_monitor_terminal:terminal,
      camera_monitor_identity:`${cell.key}:${episode}:${version}`});
    snapshot.requests=[];snapshot.responses={};
    // 11-22: the model inputs that link a help to its attempt are read all at once up front (they were read one by one).
    for(const v of cell.versions){const h=v.help_content;if(!h||h.rejected||h.provider==='cache'||typeof h.content!=='string'||!h.content||!v.model_input)continue;
      const k=JSON.stringify(['v2-input',cell.key,v.model_input.sha256]);if(devEvidenceCache.get(k))continue;
      const p=readDevEvidence(session,v.model_input);devEvidenceCache.set(k,p);p.catch(()=>devEvidenceCache.delete(k));}
    for(const version of cell.versions) {
      const help=version.help_content, decision=version.decision_content;
      if(help?.provider==='cache'||(!help && decision?.action!=='request'))continue;
      const helpJob=cell.jobs.find(j=>j.version===version.version && ['advisor','demo','cache','human'].includes(j.kind));
      const before=snapshot.attempts.find(a=>a.dev_version===version.version-1);
      const after=snapshot.attempts.find(a=>a.dev_version===version.version);
      const requestId=`${cell.key}:v${version.version}:help`,responseId=help&&!help.rejected?requestId+':response':null;
      const request={request_id:requestId,response_id:responseId,run_id:s.session_id,attempt_id:before?.attempt_id||after?.attempt_id,
        trace_id:Object.values(snapshot.traces).find(t=>t.attempt_id===before?.attempt_id)?.trace_id,
        request_type:'hint',state:help?'answered':terminal?'cancelled':'pending',mode:'automatic',created_at:helpJob?.reserved_at??null,
        reason:decision?.reason||'Recorded assistance',deadline_at:null,
        selected_moments:help?.selected_moments,localization:help?.localization,request_view:version.request_view};
      if(help?.rejected){request.state='rejected';request.reason='Advisor response rejected: '+(help.reason||'Public help boundary rejected the response');}
      snapshot.requests.push(request);
      if(help && !help.rejected) {
        snapshot.responses[responseId]={response_id:responseId,request_id:requestId,responder:devHelpResponder(help.provider),
          response_type:'hint',content:typeof help.content==='string'?help.content:JSON.stringify(help.content??''),created_at:helpJob?.settled_at??null};
        const evidence={submission:{response_id:responseId}};
        // Link only when the recorded next model input contains this exact help.
        if(!help.rejected && typeof help.content==='string' && help.content && version.model_input && after) {
          try {
            const cacheKey=JSON.stringify(['v2-input',cell.key,version.model_input.sha256]);
            let input=await devEvidenceCache.get(cacheKey);
            if(!input){input=await readDevEvidence(session,version.model_input);devEvidenceCache.set(cacheKey,input);}
            const contains=(value)=>typeof value==='string'?value.includes(help.content)||(()=>{try{return contains(JSON.parse(value));}catch(_){return false;}})():Array.isArray(value)?value.some(contains):value&&typeof value==='object'?Object.values(value).some(contains):false;
            if(contains(input.messages))evidence.association={status:'linked',attempt_id:after.attempt_id};
          }catch(error){snapshot.dev_evidence_gaps.push(`v${version.version} help input: ${error.message}`);}
        }
        if(evidence.association && snapshot.eval.native_outcomes[after.attempt_id])evidence.native_outcome={status:'verified',value:snapshot.eval.native_outcomes[after.attempt_id].native_success};
        snapshot.response_evidence[requestId]=evidence;
      }
    }
    return snapshot;
  }

  // 11-11: one request per run view at a time. The host can take 20+ s to build a view while runs are going;
  // a run switch and a background refresh share that one answer instead of asking twice.
  const cellViewFetches=new Map();
  function fetchCellView(url){
    if(!cellViewFetches.has(url)){
      const pending=fetch(url,{cache:'no-store'}).then(async response=>{if(!response.ok)throw new Error(`Dev v2 HTTP ${response.status}`);return response.json();})
        .finally(()=>cellViewFetches.delete(url));
      cellViewFetches.set(url,pending);
    }
    return cellViewFetches.get(url).then(cell=>structuredClone(cell));
  }
  async function updateV2Snapshot(s) {
    const cellBase=`/api/dev-v2/experiments/${encodeURIComponent(s.experiment_id)}/cells/${encodeURIComponent(s.key)}`;
    const ended=agentTerminalFetch.get(s.key);
    if(ended && !s.lobby && Date.now()-ended<30000 && currentSnapshot?.agent && currentSnapshot?.dev_v2?.key===s.key)return;
    const viewUrl=`${cellBase}/view`;
    const experimentPending=fetch(`/api/dev-v2/experiments/${encodeURIComponent(s.experiment_id)}`,{cache:'no-store'});
    experimentPending.catch(()=>{});
    const cell=await (typeof fetchCellView==='function'?fetchCellView(viewUrl):fetch(viewUrl,{cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error(`Dev v2 HTTP ${r.status}`);return r.json();}));
    if(selectedDev!==s.session_id)return;
    if(cell.dev_mode==='agent' && ['completed','failed','cancelled','needs_review','stopped','condition_invalid','budget_exhausted','not_started'].includes(cell.state))agentTerminalFetch.set(s.key,Date.now());
    else agentTerminalFetch.delete(s.key);
    const experimentResponse=await experimentPending;
    if(!experimentResponse.ok)throw new Error(`Dev v2 experiment HTTP ${experimentResponse.status}`);
    const experiment=await experimentResponse.json();if(selectedDev!==s.session_id)return;
    if(cell.dev_mode==='agent'){
      const fingerprint=JSON.stringify([experiment.state,experiment.reason,{...cell.agent,wall_seconds:0},cell.dev_v2_compat.versions,cell.dev_v2_compat.jobs,
        cell.pending_seed_drawn,cell.tiers_unknown,Lobby.fingerprintOf(s.experiment_id),s.lobby?.manage,s.lobby?.managed]);
      if(lastRendered===fingerprint && currentSnapshot?.agent){
        currentSnapshot.agent=cell.agent;currentSnapshot.rawCell=cell;currentSnapshot.rawExperiment=experiment;
        return;
      }
      const firstScreen=firstScreenScope(cell);
      const snapshot=await agentWorkspaceSnapshot(s,cell,experiment,{firstScreen});if(selectedDev!==s.session_id)return;
      snapshot.rawCell=cell;snapshot.rawExperiment=experiment;  // 11-18 experiment: 02 conversation (Chat02 + LiteModel)
      enterAgentWorkspace(snapshot);
      selectedRun=s.session_id;render(snapshot);lastRendered=fingerprint;
      if(firstScreen){
        // 11-27: the rest of the versions and tries, then one redraw with everything (unless the page moved on).
        agentWorkspaceSnapshot(s,cell,experiment).then(full=>{
          if(selectedDev!==s.session_id||lastRendered!==fingerprint||currentSnapshot!==snapshot)return;
          full.rawCell=cell;full.rawExperiment=experiment;render(full);
        }).catch(error=>console.warn('first screen: the rest of the run did not load',error));
      }
      if(experimentFromHash(location.hash)!==s.experiment_id){const url=new URL(location.href);url.hash=`exp=${s.experiment_id}`;history.replaceState(null,'',url);}
      return;
    }
    const quiet=goal=>({...goal,wall_used:0,wall_remaining:0});
    // The goal clock ticks on every poll, in the shared goal and in each per-goal copy; neither should force a redraw.
    const fingerprint=JSON.stringify({experiment_state:experiment.state,experiment_reason:experiment.reason,
      cell:{...cell,ledger:{...cell.ledger,goal:quiet(cell.ledger.goal),goals:Object.fromEntries(Object.entries(cell.ledger.goals||{}).map(([id,entry])=>[id,{...entry,goal:quiet(entry.goal||{})}]))}}});
    if(lastRendered===fingerprint && currentSnapshot?.dev_v2) {
      await refreshPreview();
      const wall=view.querySelector('[data-dev-budget-key="wall_seconds"]');
      if(wall)wall.innerHTML=DEBUG_VIEW?budgetCard('Goal wall time',{limit:(cell.ledger.goal.wall_limit??cell.ledger.goal.limits.wall_seconds),used:cell.ledger.goal.wall_used,reserved:0,remaining:cell.ledger.goal.wall_remaining},'s'):operatorBudgetCard('Total time',{limit:(cell.ledger.goal.wall_limit??cell.ledger.goal.limits.wall_seconds),used:cell.ledger.goal.wall_used},true);
      return;
    }
    const snapshot=await devV2WorkspaceSnapshot(s,cell,experiment);if(selectedDev!==s.session_id)return;
    selectedRun=s.session_id;render(snapshot);lastRendered=fingerprint;
    if(experimentFromHash(location.hash)!==s.experiment_id){const url=new URL(location.href);url.hash=`exp=${s.experiment_id}`;history.replaceState(null,'',url);}
  }

  // A finished agent run is immutable; re-check it every 30 s instead of every poll.
  const agentTerminalFetch=new Map();
  async function updateDevSnapshot(s) {
    if(s.channel==='dev_v2'){await updateV2Snapshot(s);return;}
    const snapshot = await devWorkspaceSnapshot(s);
    if (selectedDev !== s.session_id) return;
    const fingerprint = JSON.stringify({...snapshot,dev_session:{...s,used:{...s.used,wall_seconds:0},remaining:{...s.remaining,wall_seconds:0}},resources:{...snapshot.resources,wall_seconds:{...snapshot.resources.wall_seconds,used:0,remaining:0}}});
    if (fingerprint !== lastRendered) { renderDev(snapshot); lastRendered = fingerprint; }
    else {
      currentSnapshot = snapshot;
      const wall = view.querySelector('[data-dev-budget-key="wall_seconds"]');
      if (wall) wall.innerHTML = DEBUG_VIEW ? budgetCard('Session time',snapshot.resources.wall_seconds,'s') : operatorBudgetCard('Total time',snapshot.resources.wall_seconds,true);
    }
  }

  let orchestratorRefresh=null;
  function refreshOrchestrator() {
    if(!orchestratorRefresh)orchestratorRefresh=readOrchestrator().finally(()=>{orchestratorRefresh=null;});
    return orchestratorRefresh;
  }
  async function readOrchestrator() {
    if(orchestratorExpectedUnavailable)return;
    try {
      const response = await fetch('/api/orchestrator/snapshot', {cache:'no-store'});
      if(response.status===503){orchestratorExpectedUnavailable=true;orchestratorError='Orchestrator not configured';return;}
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      orchestrator = await response.json();
      orchestratorError = '';
      const graph = graphOverride || orchestrator.graph;
      if (graph && (historyGraph !== graph || Date.now() - historyLoadedAt > 10000)) {
        if (historyGraph !== graph) sessionHistory = [];
        const historyResponse = await fetch(`/api/orchestrator/sessions?graph=${encodeURIComponent(graph)}`, {cache:'no-store'});
        if (!historyResponse.ok) throw new Error(`Session history HTTP ${historyResponse.status}`);
        sessionHistory = (await historyResponse.json()).sessions;
        historyGraph = graph;
        historyLoadedAt = Date.now();
      }
      mergeSessions();
    } catch (error) {
      orchestratorError = `Orchestrator ${DEBUG_VIEW ? error.message : plainError(error.message)}`;
      if (!orchestrator) { sessionHistory = []; sessions = []; }
      else mergeSessions();
    }
  }

  // 11-24 (a just-started run's page stayed on its empty skeleton while 20 runs loaded the server): one request that never answers must
  // not hold the page for good. refresh() ignores new polls while one is running, so a hung load blocked every later one. A load that
  // takes longer than this stops, the page says so (with the real cause) and the next poll tries again.
  const RUN_LOAD_MS = 40000;
  function withTimeout(promise, ms, what) {
    let timer;
    const timeout = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`${what} took longer than ${Math.round(ms / 1000)} s (the server is busy)`)), ms); });
    return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
  }
  async function refresh() {
    if (document.hidden) return;
    if (refreshing) { refreshQueued = true; return; }
    refreshing = true;
    let phase = 'read';
    try {
      refreshOrchestrator().then(()=>{if(!document.hidden)renderSidebar();}).catch(error=>console.error('[attention] sidebar refresh failed:',error));
      if (!launchOptions && !launchOptionsLoading) {
        // Launch admission checks can be slow; browsing existing history does
        // not depend on them. Load choices once in the background.
        launchOptionsLoading = true;
        fetch('/api/run-options', {cache:'no-store'}).then(async response=>{
          if(response.ok){launchOptions=await response.json();lastRendered='';refresh();}
        }).catch(()=>{}).finally(()=>{launchOptionsLoading=false;});
      }
      const listResponse = await fetch('/api/runs', { cache: 'no-store' });
      if (!listResponse.ok) throw new Error(`Run list HTTP ${listResponse.status}`);
      const listed = await listResponse.json();
      runs = listed.runs;
      devSessions = listed.dev_sessions || [];
      if (typeof LiteModel !== 'undefined' && LiteModel.setPrices) LiteModel.setPrices(listed.prices?.models);  // 11-25: OpenRouter prices
      // The Remote page lists only the shared lobby's runs; the Run page lists only this machine's own.
      if (root.dataset.remote === '1') { runs = []; devSessions = devSessions.filter(d => d.lobby); }
      else devSessions = devSessions.filter(d => !d.lobby);
      devSessions = devSessions.filter(d => isFrankaSession(d) === frankaMode);
      // 11-25 (user: nothing is solved yet, show the ranking with some): ?demo=ranking adds made-up runs, marked SAMPLE, only in this page.
      if (typeof location !== 'undefined' && /[?&]demo=ranking(&|$)/.test(location.search)) devSessions = devSessions.concat(sampleRankingRuns(devSessions));
      if(frankaMode)runs=[];
      // Replay: only the recorded runs are listed; fixed runs and launches stay out of the page.
      if(!experimentRestored){
        experimentRestored=true;
        if(initialExperiment){
          const restored=restoredExperiment(location.hash,devSessions.filter(d=>!d.history_deleted_at));
          if(restored){selectedDev=devSessions.find(d=>d.experiment_id===restored).session_id;selectedRun=selectedDev;}
          else {const url=new URL(location.href);url.hash='';history.replaceState(null,'',url);}
        }else if(location.hash.startsWith('#exp=')){const url=new URL(location.href);url.hash='';history.replaceState(null,'',url);}
      }
      if(allNavigationRecords().some(r=>r.run_id===(selectedDev||selectedRun)&&r.history_deleted_at&&!recordIsActive(r))){
        selectedDev=null;selectRun(null);currentSnapshot=null;lastRendered='';
      }
      renderSidebar();
      bootDone();  // The rail and shell are usable while version evidence loads.
      if(selectedDev){
        const dev=devSessions.find(d=>d.session_id===selectedDev&&!d.history_deleted_at);
        if(dev){await withTimeout(updateDevSnapshot(dev),RUN_LOAD_MS,'Loading this run');connectionState(true);return;}
        const response=await fetch(`/api/dev/sessions/${encodeURIComponent(selectedDev)}`,{cache:'no-store'});
        if(response.ok){const session=await response.json();if(!session.history_deleted_at&&isFrankaSession(session)===frankaMode){await updateDevSnapshot(session);connectionState(true);return;}}
        selectedDev=null;
      }
      launches = listed.launches || [];
      if (pendingLaunch) {
        const launch = launches.find(item => item.launch_id === pendingLaunch);
        if (launch?.run_id && runs.some(item => item.run_id === launch.run_id)) {
          selectRun(launch.run_id); newlyLinkedRun = launch.run_id; pendingLaunch = null; stored('attention.pending-launch', null);
        } else {
          currentSnapshot = null;
          renderInactive(launch || {state:'starting'});
          connectionState(true); return;
        }
      }
      const visibleRuns=runs.filter(r=>!r.history_deleted_at||recordIsActive(r));
      const visibleDevs=devSessions.filter(d=>!d.history_deleted_at||recordIsActive(devNavigationRecord(d)));
      // 11-25 (user): opening the page (e.g. after signing in) selects no run; the list is there to pick one.
      if (!visibleRuns.length || !visibleRuns.some(item => item.run_id === selectedRun)) {
        const fingerprint = JSON.stringify({orchestrator, sessions, launches, launchOptions,
          orchestratorError, graphOverride});
        if (fingerprint !== lastRendered) {
          phase = 'render';
          renderNoRuns();
          lastRendered = fingerprint;
        }
        connectionState(true);
        return;
      }
      const response = await fetch(`/api/runs/${encodeURIComponent(selectedRun)}`, { cache: 'no-store' });
      if (!response.ok) throw new Error(`Run snapshot HTTP ${response.status}`);
      const snapshot = await response.json();
      if (selectedDev || snapshot.run.run_id !== selectedRun) return;
      const fingerprint = JSON.stringify({ snapshot, runs, launches, orchestrator: orchestrator && {
        ...orchestrator, live_sessions: (orchestrator.live_sessions || []).map(({timestamp, ...session}) => session),
      }, sessions: sessions.map(session => session.in_progress ? {...session, timestamp: null} : session),
      orchestratorError, graphOverride });
      if (fingerprint !== lastRendered) {
        phase = 'render';
        render(snapshot);
        lastRendered = fingerprint;
      }
      connectionState(true);
    } catch (error) {
      connectionState(phase === 'render');
      const message = phase === 'render'
        ? 'The page could not display run data. It will retry shortly.'
        : 'The page could not load run data. It will retry shortly.';
      const status = view.querySelector('#ab-live-message');
      noticeController?.clientError(phase === 'render' ? 'page display' : 'run data');
      bootError(message);
      if (status) { status.textContent = message; status.dataset.readError = 'true'; }
      else view.innerHTML = `<section class="panel"><h2>Could not load run data</h2><p class="lead">${esc(message)}</p><p class="minor" data-render-error>${esc(String(error?.message||error))}</p></section>`;
      // 11-18: always surface the real cause (it was swallowed, so a Remote-only failure could not be diagnosed)
      console.error('[attention] '+(phase==='render'?'render':'load')+' failed:',error);
    } finally {
      refreshing = false;
      if (refreshQueued) { refreshQueued = false; queueMicrotask(refresh); }
    }
  }

  view.innerHTML = '<div class="op-skeleton" aria-hidden="true"><i></i><i></i><i></i></div><p class="minor op-run-loading" role="status" data-run-loading>Loading this run…</p>';
  root.classList.add('ready');
  Lobby.start({changed:()=>{bootFromLobby();lastRendered='';renderSidebar();refresh();},open:experimentId=>{const go=n=>{const d=devSessions.find(x=>x.experiment_id===experimentId);if(d)navigateRecord(d.session_id);else if(n<10)setTimeout(()=>go(n+1),700);};go(0);},toast:(message,tone)=>toast(message,tone)});
  refresh();
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
  setInterval(refresh, 3000);
  setInterval(refreshPreview, 1000);
  setInterval(updateReplyClock, 1000);
  setInterval(updateWaitCountdown, 1000);
})();
