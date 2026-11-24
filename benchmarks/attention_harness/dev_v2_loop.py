"""Model→contained native execution→public feedback→full-source revision."""
from benchmarks.attention_harness.workspace_paths import get
import difflib,json,math,os,re,threading,time,inspect,subprocess,sys,signal
from pathlib import Path
from .dev_loop import immutable as write_immutable,sha,numbers,process_identity,validation_diagnostic
from .dev_help import public_screen,withhold_words,decide,AdvisorProvider,DemoProvider,HumanProvider,policy_parameters,HELP_PRICING
from .dev_tasks import get_task
from .core.dev_store import DevConflict,DevBudgetExhausted
from .parcc_client import ParccClient,ParccResponse,ParccError
from .free_models import FREE_MODELS
from .dev_planner import PlannerActionBlocked
from .dev_feedback_evidence import public_failure
from .dev_feedback_projection import input_bound as dev_input_bound, project_messages
from .formal_runner_boundary import FormalRunRequest,run_with_formal_boundary
from openarm365_dev_v2.dev_config import ROOT,SIM_PYTHON,ROBocasa,ROBOSUITE,ASSETS
from openarm365_dev_v2.runner import OpenArm365DevRunnerV2
from openarm365_dev_v2.policy_validation import validate_generated_policy
from openarm365_dev_v2.perception_boundary import public_feedback

def immutable(path,value):
    path=Path(path)
    if path.exists():
        old=path.read_text() if isinstance(value,str) else json.loads(path.read_bytes())
        if old!=value:raise DevConflict('immutable recovery artifact conflict: '+str(path))
        return {'uri':str(path.resolve()),'sha256':sha(path)}
    return write_immutable(path,value)

def checked(ref):
    if sha(ref['uri'])!=ref['sha256']:raise DevConflict('immutable evidence digest mismatch')
    from .run_storage import rehydrate
    path = Path(ref['uri'])
    return path if path.exists() else rehydrate(path)
def job_for(cell,version,kind):return next((j for j in cell['jobs'] if j['version']==version and j['kind']==kind),None)
def eval_ref(receipt):return receipt.get('eval_review') or receipt.get('review')
def screen_model_packet(packet):
    # The single named AI-opinion field is explicit protocol metadata. Screen its
    # contents normally; do not loosen public_screen's restrictions for any text.
    copy=dict(packet)
    if 'public_feedback' in copy:
        feedback=dict(copy['public_feedback'])
        review=None
        for name in ('eval_review','human_proxy_review','evaluator_review'):
            value=feedback.pop(name,None)
            if value is not None and review is None:review=value
        if review is not None:
            # Text-only reviews (no recording viewed) carry passed=None and mode='text_only'; the 2-key vision form stays valid.
            keys=set(review) if isinstance(review,dict) else set()
            if keys not in ({'passed','feedback'},{'passed','feedback','mode'},{'passed','reason'}) or not isinstance(review.get('feedback',review.get('reason')),str) or review.get('mode','vision') not in ('vision','text_only') or (type(review['passed']) is not bool and not (review['passed'] is None and review.get('mode')=='text_only')):raise ValueError('invalid AI review opinion')
            public_screen(review)
        copy['public_feedback']=feedback
    public_screen(copy)

def memory_provenance(packet):
    entries=packet.get('entries',[])
    return {'seeded_for_tests':packet.get('seeded_for_tests') is True or any(e.get('seeded_for_tests') is True for e in entries),
            'excluded_from_results':packet.get('excluded_from_results') is True or any(e.get('excluded_from_results') is True for e in entries),
            'entries':[{k:e.get(k) for k in ('memory_id','version','status','seeded_for_tests','excluded_from_results')}
                       |{k:e[k] for k in ('layer','source_task_id','match_level','trusted_here','unvalidated') if k in e}
                       for e in entries],
            **({'not_trusted_here':any(e.get('trusted_here') is False for e in entries)} if any('trusted_here' in e for e in entries) else {})}

def provider_call(store,key,version,kind,messages,owner,directory,client=None):
    # Only public packet/source fields are accepted before any reservation.
    for m in messages:
        if m['role']=='user':screen_model_packet(json.loads(m['content'])) if kind=='model' else public_screen(json.loads(m['content']))
    cell=store.cell(key);runtime=cell.get('runtime',{})
    with store.tx() as db:selection=store.get(db,'experiments',cell['experiment_id']).get('selection',{})
    source=selection.get('model_source','parcc')
    existing=job_for(cell,version,kind)
    if existing and existing['state']=='settled':
        receipt=existing['receipt'];output=json.loads(checked(receipt['response']).read_bytes())
        checked(receipt['request'])
        if cell.get('planner_features') and kind=='advisor':
            from .dev_planner import PlannerControl,advisor_scope
            control=PlannerControl(store);scope=advisor_scope(store,key,version,messages)
            row=control.request(key,version,'advisor',scope,120)
            row=control.finish_advisor(row['request_id'],response=receipt['response'],current_scope=scope)
            if not row.get('accepted'):raise PlannerActionBlocked('Advisor response no longer valid: '+row['state'])
        return output['content'],receipt['request'],receipt['response'],receipt['usage']
    if existing and existing['state'] in {'claimed','needs_review'}:raise DevConflict('existing claim cannot be redispatched')
    from .dev_experiment import MODEL
    model='gpt-6-astra' if source=='codex' else MODEL['model']
    max_tokens=cell.get('probe_max_tokens',MODEL['max_tokens'] if kind=='model' else 2048)
    input_bound=dev_input_bound(messages)
    if runtime and input_bound>runtime['max_input_bytes_per_request']:raise DevBudgetExhausted('input_bound_exceeded: '+str(input_bound))
    seconds=runtime.get('model_reserve_seconds',120) if kind=='model' else 120
    reservation={'dev_calls' if kind=='model' else 'advisor_calls':1,'provider_tokens':input_bound+max_tokens,
                 'input_tokens':input_bound,'output_tokens':max_tokens,'model_seconds':seconds}
    if kind=='advisor':reservation.update(help_count=1,help_credits=1,help_wait_seconds=seconds)
    store.reserve_check(key,reservation,model_name=model) if not existing else None
    request_body={**MODEL,'model':model,'max_tokens':max_tokens,'messages':messages,'token_reservation':reservation}
    retry_limit=5 if source=='parcc' and model in FREE_MODELS and selection.get('budget_tier','dev')=='dev' else 1
    if retry_limit>1:request_body['connectivity_retry_max_attempts']=retry_limit
    if kind in {'model','advisor'}:
        visible=json.loads(messages[-1]['content'])
        truncated=(visible.get('attention_control',{}).get('memory_truncated') if kind=='model'
                   else visible.get('memory_truncated'))
        if truncated:request_body['memory_truncated']=truncated
    if source=='codex':request_body['reasoning_effort']='high'
    if source=='codex':request_body['model_source']='codex'
    memory_path=directory/'memory-input.json'
    if kind in {'model','advisor'} and memory_path.is_file():
        memory_packet=json.loads(memory_path.read_bytes())
        request_body['memory_provenance']=memory_provenance(memory_packet)
    request=immutable(directory/(kind+'-input.json'),request_body)
    # Credential loading belongs to the configured runtime; never artifact/log it.
    if client is None and source=='codex':provider=None  # The contained worker owns the Codex call.
    elif client is None:
        credential=os.getenv('PARCC_API_KEY') or os.getenv('LITELLM_KEY')
        if not credential:
            path=get('litellm.key_file')
            if path.is_file():credential=path.read_text().strip()
        provider=ParccClient(api_key=credential,max_attempts=retry_limit,timeout_seconds=min(seconds,store.goal_for_cell(key)['wall_remaining']),stream=True)
    else:provider=client
    job=store.reserve(key,version,kind,reservation,model_name=model)
    if job.get('claimed_at') or job.get('actual'):raise DevConflict('existing model claim cannot be redispatched')
    wire=[]
    def observed(status,headers,raw):
        row={'http_status':status,'request_id':headers.get('x-request-id'),'body':json.loads(raw)};wire.append(row)
        immutable(directory/(kind+'-provider-response.json'),row)
    if hasattr(provider,'response_observer'):provider.response_observer=observed
    if hasattr(provider,'retry_observer'):
        def retried(row):
            with store.tx() as db:store.event(db,'provider_retry',{'cell':key,'version':version,'kind':kind,**row})
        provider.retry_observer=retried
    try:store.claim(job['job_id'],owner)
    except BaseException:
        if job_for(store.cell(key),version,kind)['state']=='reserved':store.release_unclaimed(job['job_id'])
        raise
    begun=time.monotonic()
    features=cell.get('planner_features');wait_row=None;prep_thread=None;prep_errors=[]
    try:
        if features and kind=='advisor':
            from .dev_planner import PlannerControl,prepare_independent,advisor_scope
            scope=advisor_scope(store,key,version,messages)
            wait_row=PlannerControl(store).request(key,version,'advisor',scope,seconds)
            public_input=json.loads(messages[-1]['content'])
            def prepare():
                try:prepare_independent(store,key,version,'advisor',public_input['previous_complete_source'],public_input['public_feedback'],directory,wait_row['request_id'],features['background_seconds'])
                except BaseException as exc:prep_errors.append(type(exc).__name__)
            prep_thread=threading.Thread(target=prepare,name='planner-public-preparation');prep_thread.start()
        try:
            if (features or source=='codex') and client is None:
                response=contained_provider(store,key,kind,request,directory,min(time.time()+seconds,time.time()+store.goal_for_cell(key)['wall_remaining'],wait_row['deadline_epoch'] if wait_row else float('inf')))
                provider_path=directory/(kind+'-provider-response.json')
                if provider_path.exists():wire.append(json.loads(provider_path.read_bytes()))
            else:response=provider.chat(model=model,messages=messages,max_tokens=max_tokens,temperature=0,reasoning_effort='high' if source=='codex' else MODEL['reasoning_effort'])
        except ParccError as exc:
            if getattr(exc,'failed_attempts',()):immutable(directory/(kind+'-attempts.json'),list(exc.failed_attempts))
            raise
        output_path=directory/(kind+'-output.json')
        if (features or source=='codex') and client is None and output_path.exists():output={'uri':str(output_path.resolve()),'sha256':sha(output_path)}
        else:
            artifact=response.artifact()
            if source=='codex':artifact.update(model_source=source,quota_before=getattr(provider,'quota_before',None),quota_after=getattr(provider,'quota_after',None))
            output=immutable(output_path,artifact)
        usage=response.usage
        total=usage.get('total_tokens');input_tokens=usage.get('prompt_tokens');output_tokens=usage.get('completion_tokens')
        if any(type(v) is not int or v<0 for v in [total,input_tokens,output_tokens]) or total!=input_tokens+output_tokens:raise DevConflict('complete actual usage missing/inconsistent; no invented cost')
        actual={**reservation,'provider_tokens':total,'input_tokens':input_tokens,'output_tokens':output_tokens,'model_seconds':time.monotonic()-begun}
        if kind=='advisor':actual['help_wait_seconds']=actual['model_seconds']
        store.settle(job['job_id'],actual,dict(request=request,response=output,usage=usage,provider_response={'uri':str(directory/(kind+'-provider-response.json')),'sha256':sha(directory/(kind+'-provider-response.json'))} if wire else None))
        if wait_row:
            row=PlannerControl(store).finish_advisor(wait_row['request_id'],response=output,current_scope=scope)
            if not row.get('accepted'):raise PlannerActionBlocked('Advisor reply rejected after '+row['state'])
        return response.content,request,output,usage
    except BaseException as exc:
        current=job_for(store.cell(key),version,kind)
        if current['state']!='settled':store.unknown(job['job_id'],f'{type(exc).__name__}: {exc}',{'request':request,'provider_response':wire[-1] if wire else None})
        raise
    finally:
        if prep_thread:prep_thread.join()
        if prep_errors:
            with store.tx() as db:store.event(db,'planner_background_error',{'cell':key,'version':version,'errors':prep_errors})


def contained_provider(store,key,kind,request,directory,deadline):
    # The provider child owns no simulator and receives no response-dependent
    # background task. Termination leaves a held claim, never an automatic retry.
    log=(directory/(kind+'-worker.log')).open('ab')
    process=None
    version=next((j['version'] for j in store.cell(key)['jobs'] if j['kind']==kind and j['state']=='claimed'),None)
    seen_retries=set()
    def collect_retries():
        for path in sorted(directory.glob(kind+'-retry-*.json')):
            if path.name in seen_retries:continue
            try:row=json.loads(path.read_bytes())
            except (OSError,ValueError):continue  # The child may still be writing this immutable file.
            if version is not None:
                with store.tx() as db:
                    store.event(db,'provider_retry',{'cell':key,'version':version,
                                                     'kind':kind,**row})
            seen_retries.add(path.name)
    try:
        source=json.loads(Path(request['uri']).read_bytes()).get('model_source','parcc')
        process=subprocess.Popen([sys.executable,'-B','-m','benchmarks.attention_harness.dev_provider_worker','--request',request['uri'],'--directory',str(directory),'--kind',kind,'--deadline',str(deadline)],cwd=ROOT,env=__import__('benchmarks.attention_harness.dev_capabilities',fromlist=['provider_environment']).provider_environment(ROOT,source),stdout=log,stderr=log,start_new_session=True)
        immutable(directory/(kind+'-owned-process.json'),process_identity(process.pid))
        while process.poll() is None:
            collect_retries()
            cell=store.cell(key)
            with store.tx() as db:exp=store.get(db,'experiments',cell['experiment_id'])
            if exp.get('cancelled') or time.time()>=deadline:raise DevConflict('provider interrupted/deadline; paid request retained for review')
            time.sleep(.05)
        collect_retries()
        if process.returncode:
            attempts_path=directory/(kind+'-attempts.json')
            if source=='parcc' and attempts_path.is_file():
                attempts=json.loads(attempts_path.read_bytes())
                if attempts:
                    model=json.loads(Path(request['uri']).read_bytes())['model']
                    raise DevConflict(f"{model} unreachable after {len(attempts)} attempts: {attempts[-1]['reason']}")
            raise DevConflict('provider child failed; paid request retained for review')
        value=json.loads((directory/(kind+'-output.json')).read_bytes())
        return ParccResponse(value['model'],value['content'],None,value['latency_seconds'],value['attempts'],value['usage'],value.get('request_id'),
                             failed_attempts=tuple(value.get('failed_attempts',())))
    finally:
        if process:
            if process.poll() is None:
                try:os.killpg(process.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
                    process.wait(timeout=2)
            with store.tx() as db:store.event(db,'planner_provider_cleanup',{'cell':key,'kind':kind,'pid':process.pid,'returncode':process.returncode,'reaped':process.poll() is not None})
        log.close()

def _public_feedback_for(cell):
    if not cell['versions']:return {},cell.get('initial_source',''),0,[]
    if cell.get('runtime',{}).get('public_failure_rule'):
        prior=[];failures=0
        for v in cell['versions']:
            job=job_for(cell,v['version'],'execute')
            if job and job['state']=='settled':f=json.loads(checked(job['receipt']['public_feedback']).read_bytes())
            else:f={'execution_status':'failed' if not v['valid'] else 'not_dispatched','public_error':v['validation_error'] or '', 'source_unexecuted':v['valid'],'action_trace':[]}
            public_screen(f)
            # No completion signal is registered in this public SDK trace.
            f={**f,**public_failure(v,f,cell['runtime']['public_failure_rule'])}
            failed=f['public_failure']
            prior.append(f);failures=failures+1 if failed else 0
        return prior[-1],checked(cell['versions'][-1]['source']).read_text(),failures,prior[:-1]
    last=cell['versions'][-1];prior=[];failures=0
    for v in cell['versions']:
        job=job_for(cell,v['version'],'execute')
        if job and job['state']=='settled':
            f=json.loads(checked(job['receipt']['public_feedback']).read_bytes());public_screen(f);prior.append(f)
            failures=failures+1 if f.get('execution_status') in {'failed','timeout','timed_out'} else 0
        elif not v['valid']:failures+=1
    execution=job_for(cell,last['version'],'execute')
    if execution and execution['state']=='settled':feedback=prior[-1]
    else:feedback={'execution_status':'failed','public_error':last['validation_error'],'action_trace':[]}
    return feedback,checked(last['source']).read_text(),failures,prior[:-1]

def feedback_for(cell):
    feedback,source,failures,prior=_public_feedback_for(cell)
    if not cell['versions']:return feedback,source,failures,prior
    verdicts=[]
    for version in cell['versions']:
        job=job_for(cell,version['version'],'eval')
        if job and job['state']=='settled' and eval_ref(job.get('receipt',{})):
            record=json.loads(checked(eval_ref(job['receipt'])).read_bytes())
            if record.get('status')=='completed' and type(record.get('passed')) is bool:
                verdicts.append(record['passed'])
            else:verdicts.append(None)
        else:verdicts.append(None)
    if verdicts[-1] is not None:
        review=requested_eval(cell)
        feedback={**feedback,'eval_review':review}
        failures=0
        for verdict in reversed(verdicts):
            if verdict is False:failures+=1
            else:break
    return feedback,source,failures,prior

def model_messages(config,previous,feedback,attention,remaining,trace_visible=True,source_size_limit_bytes=None,*,validation_memory=False,version_history=None,success_condition=None):
    from .franka365.selection import reject
    reject(config,'one-call policy generation')
    from .eval_agent import visible_review
    if validation_memory:
        if set(attention)!={'memory'} or not isinstance(attention['memory'],list) or len(attention['memory'])>1 or any(set(e)!={'content'} or not isinstance(e['content'],str) for e in attention['memory']):raise DevConflict('clean validation Memory required')
    else:attention=prompt_memory_view(attention)
    public_screen(previous);public_screen(feedback);public_screen(attention)
    # Explicit public task + SDK packet; resource paths and evaluator excluded.
    t=get_task(config['task_id']);public_cfg={k:config[k] for k in ['task_id','official_env','task_prompt','seed','robot','execution_arm','controller','layout_id','style_id','scene_id','horizon','sdk_call_limit','attempt_wall_seconds','perception_mode']}
    if 'perception_provider' in config:public_cfg['perception_provider']=config['perception_provider']
    f=dict(feedback)
    legacy=f.pop('human_proxy_review',None)
    older=f.pop('evaluator_review',None)
    legacy=legacy if legacy is not None else older
    if legacy is not None and 'eval_review' not in f:f['eval_review']=legacy
    if 'eval_review' in f:f['eval_review']=visible_review(f['eval_review'],dev=True)
    if not trace_visible:f.pop('action_trace',None)
    packet={'locked_task':public_cfg,'previous_complete_source':previous,'public_feedback':f,'attention_control':attention,'remaining_budget':remaining}
    if success_condition:
        from openarm365_dev_v2.perception_boundary import public_success_condition as eval_view
        packet['success_condition']=eval_view(success_condition)
    if source_size_limit_bytes:packet['source_size_limit_bytes']=source_size_limit_bytes
    from .dev_version_history import enabled,bounded
    if not validation_memory and enabled(config) and version_history is not None:
        packet['version_history']=bounded(version_history['entries'],version_history['omitted'])
    screen_model_packet(packet)
    opinion=''
    if 'eval_review' in f:
        opinion='\nEval agent verdict and objective reason for your previous attempt: '+json.dumps(f['eval_review'],ensure_ascii=False)
    if 'version_history' in packet:
        opinion+='\nversion_history summarizes earlier versions in this run, oldest first; use it to avoid repeating a change that already failed.'
    return [{'role':'system','content':t.system_prompt(config)+opinion},{'role':'user','content':json.dumps(packet,ensure_ascii=False,sort_keys=True)}]

def prompt_memory_view(value):
    """Project an attention packet to one bounded, guidance-only Memory view."""
    if not isinstance(value,dict):
        return value
    result=dict(value)
    help_value=result.get('help')
    if isinstance(help_value,dict) and help_value.get('provider')=='cache':
        result['help']={k:v for k,v in help_value.items() if k!='content'}
    memory=result.get('memory')
    if memory is None:
        return result
    entries=memory.get('entries',[]) if isinstance(memory,dict) else memory
    notes,truncated=compact_memory(entries)
    result['memory']=notes
    if truncated:result['memory_truncated']=truncated
    return result

def compact_memory(entries):
    """Keep the current id/version order, without exposing grant metadata.

    Layered packets already cap run notes and references separately. Only
    trusted scene notes count toward the trusted prompt cap here."""
    from .memory_layers import TRUSTED_PROMPT_CAP, layer_of
    shared=any('trusted_here' in e for e in entries)
    ordered=list(entries) if shared else sorted(entries,key=lambda e:(e.get('memory_id',''),e.get('version',0)))
    notes=[];cut=0;trusted=0;omitted=max(0,len(ordered)-3)
    for entry in ordered[:3]:
        if layer_of(entry)=='scene' and entry.get('trusted_here') is not False:
            trusted+=1
            if trusted>TRUSTED_PROMPT_CAP:
                omitted+=1
                continue
        content=entry['content']
        if len(content)>1200:
            content=content[:1200];cut+=1
        note={k:entry[k] for k in ('title','summary') if isinstance(entry.get(k),str) and entry[k]}
        if not note.get('title') or note['title'].casefold().strip() in {'note','hint','untitled','untitled note','unvalidated: note'}:
            from .memory_titles import _cut
            note['title'] = _cut(' '.join(content.split()), 80)
        for key in ('memory_id','level','applies_when','source_run','source_version'):
            if key in entry:note[key] = entry[key]
        if entry.get('note_id'):note.setdefault('memory_id',entry['note_id'])
        note.setdefault('level', 'same_task' if entry.get('match_level') in (None,'same_scene','same_task','run_note') else entry['match_level'])
        label=memory_label(entry)
        if label:note['title']=label+(note.get('title') or 'note')
        note['content']=content
        notes.append(note)
    truncated={'omitted_notes':omitted,'cut_notes':cut}
    return notes,truncated if any(truncated.values()) else None

def memory_label(entry):
    from .memory_layers import label
    return label(entry)

def hp_result(text,record):
    if not isinstance(text,str) or not text.strip():raise ValueError('empty HumanProxy hint')
    public_screen(text);return {'provider':'human_proxy','content':text,'scope':'public repair hint from a simulated human, no approval','mode':record['mode']}

def attention(store,key,version,feedback,previous,failures,prior,m,owner,directory,client):
    cell=store.cell(key);policy=cell['policy_id'];params=m['policies'].get(policy,policy_parameters(policy));remaining=max(0,cell['budget']['help_count']-cell['used']['help_count'])
    decision_path=directory/'decision.json'
    from . import dev_advisor_proxy as advisor
    config=m['configs'][f"{cell['task_id']}:{cell['seed']}"];proxy=advisor.from_config(config)
    features=cell.get('planner_features') or {}
    if proxy and features and (features.get('human_wait_seconds',0)>0 or features.get('background_seconds',0)>0 or features.get('approval_rule','generated_motion_policy')!='none'):
        raise DevConflict('Advisor is incompatible with planner waiting preparation and approval')
    from .dev_planner_memory import cell_memory,layered
    shared=layered(cell)
    memory=m['memory']
    if cell_memory(cell):
        from .dev_planner_memory import load_memory
        memory,_=load_memory(store,key,version,previous,config,cell_memory(cell),directory,shared)
    # Shared Memory (plan 0d, second revision) is delivered to every policy's Dev
    # prompt the same way and never changes a policy's help decision; only the
    # full planner still sees it, as a logged retrieve_memory decision.
    decision_memory=memory if not shared or policy=='full_trace_aware_attention_planner' else m['memory']
    from . import memory_run_notes
    run_notes=memory_run_notes.deliver(store,key,version,directory,service_entries=memory['entries']) if cell.get('run_notes') is True else []
    prompt_entries=memory_run_notes.merge(memory['entries'],run_notes, family=cell.get('memory_family') is True) if run_notes else memory['entries']
    deliver=bool(cell.get('planner_features')) or shared or bool(run_notes)
    if decision_path.exists():decision=json.loads(decision_path.read_bytes())
    else:
        eval_review=feedback.get('eval_review')
        decision=decide(policy,params,version,feedback,failures,prior,help_remaining=int(remaining),
            demo_available=remaining>0,memory=decision_memory,trace_visible=m['trace_visible'],eval_review=eval_review,
            eval_available=eval_review is not None,diagnostic_fallback=m['selection']['mode'] in ('interactive','diagnostic'))
    ref=immutable(directory/'decision.json',decision);help_record=None
    action=decision['action']
    help_path=directory/'help.json'
    if help_path.exists():
        saved=json.loads(help_path.read_bytes());help_record={'uri':str(help_path.resolve()),'sha256':sha(help_path)}
        job=next((j for j in cell['jobs'] if j['version']==version and j['kind'] in {'demo','advisor','human','cache'}),None)
        if job and job['state']=='settled':
            packet={k:v for k,v in decision.items() if k!='context'};packet['help']={k:saved[k] for k in ['provider','content','rejected'] if k in saved}
            if deliver:packet['memory']=prompt_entries
            public_screen(packet)
            return packet,ref,help_record
    if action=='use_demo':
        demo=DemoProvider().result(m['demos'][cell['task_id']]);job=store.reserve(key,version,'demo',{'help_count':1,'help_credits':1,'help_wait_seconds':0})
        if not job.get('actual'):store.claim(job['job_id'],owner)
        help_record=immutable(directory/'help.json',demo);store.settle(job['job_id'],{'help_count':1,'help_credits':1,'help_wait_seconds':0},{'help':help_record,'source':demo['source']})
    elif action=='request' and proxy is not None:
        if decision['request_type']!='hint':raise DevConflict('only hint requests are supported')
        hypothesis=cell['versions'][-1]['reason'] if cell['versions'] else None
        record=advisor_answer(store,key,version-1,version,config,proxy,owner,directory/'advisor-hint.json',client,hypothesis,decision)
        text=record['feedback'] if record['status']=='completed' else ''
        try:hint=hp_result(text,record)
        except ValueError:hint={'provider':'human_proxy','content':'','rejected':True,'reason':'public help boundary rejected response'}
        help_record=immutable(directory/'help.json',{**hint,'advisor_proxy':{'uri':str(directory/'advisor-hint.json'),'sha256':sha(directory/'advisor-hint.json')},'selected_moments':record['selected_moments'],'localization':record['localization']})
    elif action=='request':
        if decision['request_type']!='hint':raise DevConflict('only hint requests are supported')
        provider=AdvisorProvider();msgs=provider.messages(cell['task_id'],previous,feedback,m['trace_visible'],config=config)
        if cell.get('planner_features') and not shared:
            advisor_packet=json.loads(msgs[-1]['content'])
            advisor_packet['memory'],truncated=compact_memory(memory['entries'])
            if truncated:advisor_packet['memory_truncated']=truncated
            msgs[-1]['content']=json.dumps(advisor_packet,ensure_ascii=False,sort_keys=True)
        text,request,response,usage=provider_call(store,key,version,'advisor',msgs,owner,directory,client)
        # Model help is content only; never authorization.
        try:hint=provider.result(text)
        except ValueError as exc:
            # Known paid response was rejected; no injection persisted in visible help.
            hint={'provider':'advisor','content':'','rejected':True,'reason':'public help boundary rejected response'}
        help_record=immutable(directory/'help.json',{**hint,'request':request,'response':response,'usage':usage})
    elif action=='retrieve_memory' and shared:
        # Logged decision only: the notes already reach the Dev prompt, no cost.
        pass
    elif action=='retrieve_memory':
        help_record=immutable(directory/'help.json',{'provider':'cache','content':decision['memory']})
        price=m.get('help_pricing',HELP_PRICING)['cache']
        job=store.reserve(key,version,'cache',{'help_count':price['count'],'help_credits':price['credits'],'help_wait_seconds':0})
        if not job.get('claimed_at') and not job.get('actual'):store.claim(job['job_id'],owner)
        store.settle(job['job_id'],job['reservation'],{'help':help_record})
    packet={k:v for k,v in decision.items() if k!='context'}
    if help_record:
        saved=json.loads(checked(help_record).read_bytes());packet['help']={k:saved[k] for k in ['provider','content','rejected'] if k in saved}
    if deliver:packet['memory']=prompt_entries
    public_screen(packet)
    return packet,ref,help_record

def execute(store,key,version,record,config,owner,directory,runner_factory,client=None,*,memory_validation=None,gpu_measurement=False):
    from .dev_version_history import enabled as history_enabled
    # Seal the invocation decision; failed traces may lack validation consumption.
    base_yaw_visible=history_enabled(config) and not memory_validation
    cell=store.cell(key);goal=store.goal_for_cell(key);cleanup=cell.get('runtime',{}).get('startup_cleanup_seconds',25);seconds=min(config['attempt_wall_seconds'],goal['wall_remaining']-cleanup,cell['budget']['execution_seconds']-cell['used']['execution_seconds']-cleanup)
    if seconds<=20:raise DevBudgetExhausted('insufficient execution and cleanup time')
    from openarm365_dev_v2.diag_budget import diagnostic_budget
    if diagnostic_budget():
        with store.tx() as db:
            exp=store.get(db,'experiments',cell['experiment_id'])
        if exp['selection']['mode']!='diagnostic':raise DevConflict('scaled attempt requires diagnostic experiment')
    reservation={'executions':1,'sdk_calls':config['sdk_call_limit'],'control_steps':config['horizon'],'execution_seconds':seconds+cleanup}
    memory_path=Path(directory)/'memory-input.json'
    from .dev_planner_memory import cell_memory,layered
    settings=cell_memory(cell)
    if settings and memory_path.is_file():
        from .dev_planner_memory import DevMemory,client_for,memory_scope
        def recheck_memory():
            mode=cell.get('mode','experiment')
            scope=memory_scope(config,mode if layered(cell) else 'experiment')
            gateway=None if scope.get('reason') in {'scene_contract_missing','scene_contract_not_registered'} else client_for(settings)
            DevMemory(gateway,settings,config,layered=layered(cell),mode=mode,family=cell.get('memory_family') is True).recheck(json.loads(memory_path.read_bytes()))
        recheck_memory()
    approval_id=None
    if cell.get('planner_features') and cell['planner_features'].get('approval_rule')!='none':
        from .dev_planner import wait_for_approval
        approval_id=wait_for_approval(store,key,version,checked(record['source']).read_text(),config,owner,directory,cell['planner_features'],feedback_for(cell)[0],real_action=runner_factory is None)
    if approval_id:
        seconds=min(seconds,store.goal_for_cell(key)['wall_remaining']-cleanup)
        if seconds<=20:raise DevBudgetExhausted('insufficient execution time after human wait')
        reservation['execution_seconds']=seconds+cleanup
    if settings and memory_path.is_file():
        recheck_memory()
    def observe(pid):
        identity=process_identity(pid);proc=Path('/proc')/str(pid)
        canary={'identity':identity,'cmdline':(proc/'cmdline').read_bytes().replace(b'\x00',b' ').decode(),'cwd':str((proc/'cwd').resolve()),'exe':str((proc/'exe').resolve())}
        if 'openarm365_dev/' in canary['cmdline'] or 'openarm365_dev.owner' in canary['cmdline']:raise DevConflict('old native owner prohibited')
        immutable(directory/f'owned-process-{pid}.json',canary)
    def episode(path):store.update_cell(key,active_version=version,active_episode=path)
    factory=runner_factory or OpenArm365DevRunnerV2
    runner=factory(service_source_root=ROOT/'openarm365_dev_v2',sim_python=SIM_PYTHON,sim_source_root=ROBocasa,task_source_root=ROBOSUITE,asset_manifest=ASSETS,record_replay=True,independent_evaluation=True,service_process_observer=observe,episode_observer=episode,**({'memory_validation':memory_validation} if memory_validation else {}))
    canary={'module':type(runner).__module__,'file':inspect.getfile(type(runner)),'service_source_root':str(ROOT/'openarm365_dev_v2'),'simulated':runner_factory is not None}
    if runner_factory is None and (type(runner) is not OpenArm365DevRunnerV2 or type(runner).__module__!='openarm365_dev_v2.runner'):raise DevConflict('v2 runner required')
    immutable(directory/'runner-canary.json',canary)
    done=threading.Event()
    def watch():
        while not done.wait(.1):
            with store.tx() as db:exp=store.get(db,'experiments',cell['experiment_id'])
            if exp['cancelled'] or store.goal_for_cell(key)['wall_remaining']<=0:runner.cancel_event.set()
    watcher=threading.Thread(target=watch,daemon=True)
    config_path=Path(cell['artifact_dir'])/'config.json'
    request=FormalRunRequest(suite='robocasa365',task_id=config['task_id'],seed=config['seed'],policy_code_path=Path(record['source']['uri']),policy_sha256=record['source']['sha256'],config_path=config_path,config_sha256=sha(config_path),artifact_root=directory/'executions',overall_deadline_seconds=seconds+cleanup,attempt_deadline_seconds=seconds,sdk_call_limit=config['sdk_call_limit'],run_id='run:'+key,attempt_id=f'attempt:{key}:{version-1}',entry_lock=None)
    job=store.reserve(key,version,'execute',reservation)
    try:store.claim(job['job_id'],owner,approval_id=approval_id)
    except (DevConflict,DevBudgetExhausted):
        current=job_for(store.cell(key),version,'execute')
        if current['state']=='reserved':store.release_unclaimed(job['job_id'])
        if approval_id:raise PlannerActionBlocked('motion approval invalidated before dispatch')
        raise
    watcher.start()
    meter=None;measurement=None
    try:
        # Probes need independent cost evidence while retaining ordinary public
        # projection and clean-origin execution (no validation envelope).
        if (memory_validation or gpu_measurement) and runner_factory is None:
            from .gpu_meter import GpuMeter
            meter=GpuMeter().start()
        try:result=run_with_formal_boundary(request,runner=runner)
        finally:
            if meter is not None:measurement=meter.stop()
        bundle=immutable(directory/'bundle.json',{**result,'channel':'diagnostic' if result.get('diagnostic_budget_override') else 'dev_v2','formal_eligible':False,'dev_version':version,'policy_id':cell['policy_id'],'config_lock':{'uri':str(config_path),'sha256':sha(config_path)},'public_base_yaw_visible':base_yaw_visible})
        if result.get('infrastructure_failure') or result.get('outcome_unknown'):raise DevConflict('native infrastructure/dispatch unknown; no revision/retry')
        trace=json.loads(checked(result['artifacts']['trace']).read_bytes());projected={'schema_version':'attentionbench.dev-public-feedback.v1','execution_status':'condition_invalid','public_error':'scene_contract_mismatch','action_trace':[]} if result['status']=='condition_invalid' else public_feedback(trace,base_yaw_visible=base_yaw_visible)
        episode_root=Path(result['artifact_dir'])
        for label in ['initial','final']:
            path=episode_root/(label+'_public_observation.json')
            if path.exists():
                obs=json.loads(path.read_bytes());public_screen(obs)
                from openarm365_dev_v2.perception_boundary import public_observation
                projected[label+'_observation']=public_observation(obs)
        public_screen(projected);feedback=immutable(directory/'public-feedback.json',projected)
        receipt=json.loads(checked(result['artifacts']['sandbox_receipt']).read_bytes())
        actual={'executions':1,'sdk_calls':receipt['sdk_call_budget']['dispatched'],'control_steps':receipt['control_steps'],'execution_seconds':receipt['elapsed_seconds']}
        gpu={}
        if measurement is not None:
            gpu['gpu_measurement']=immutable(directory/'gpu-measurement.json',dict(measurement,source='harness_gpu_meter',cell=key,version=version,bundle_sha256=bundle['sha256'],attempt_id=result['attempt_id']))
        labels={k:receipt[k] for k in ('execution_profile','execution_settings_source','planner_lock_sha256','deployment_kind') if k in receipt}
        identities = sorted(episode_root.rglob('loaded_identity.json'))
        if identities:
            loaded_identity = json.loads(identities[-1].read_bytes())
            for field in ('host_fingerprint_sha256', 'host_drift'):
                if field in loaded_identity:
                    labels[field] = loaded_identity[field]
        if labels.get('deployment_kind')=='dev-local':labels['formal_eligible']=False
        store.settle(job['job_id'],actual,{**gpu,**labels,**({'diagnostic':True,'diagnostic_budget_override':result['diagnostic_budget_override']} if result.get('diagnostic_budget_override') else {}),**({'dev_tier_budget':result['dev_tier_budget']} if result.get('dev_tier_budget') else {}),'bundle':bundle,'scene_condition':result.get('scene_condition'),'public_feedback':feedback,'trace':result['artifacts']['trace'],'native_result':result['artifacts']['native_result'],'recording':result['recording'],'execution_status':result['status']})
        import logging
        log=logging.getLogger(__name__).warning
        try:
            from . import replay_trim
            replay_trim.build_safe(episode_root,log)
        except Exception as exc:log('replay_trim failed: %s',exc)
        memory_path=directory/'memory-input.json'
        if ((cell.get('planner_features') or layered(cell)) and memory_path.exists()) or cell.get('run_notes') is True:
            from .dev_planner_memory import journal_result
            journal_result(store,key,version,json.loads(memory_path.read_bytes()) if memory_path.exists() else {},record['source'],feedback,directory)
        if cell.get('run_notes') is True:
            from .memory_run_notes import outcomes
            outcomes(store,key,version,directory,projected)
        if result['status']!='condition_invalid':
            # Any asking policy: an effective AdvisorProxy answer becomes a
            # provisional proposal for the offline importer. Never fails the run.
            from .memory_provisional import stage_safely
            stage_safely(store,key,version,directory)
        if result['status']=='condition_invalid':store.update_cell(key,state='condition_invalid',reason='scene_contract_mismatch',scene_condition=result.get('scene_condition'))
    except BaseException as exc:
        current=job_for(store.cell(key),version,'execute')
        if current['state']!='settled':store.unknown(job['job_id'],f'{type(exc).__name__}: {exc}',{'bundle':bundle} if 'bundle' in locals() else None)
        raise
    finally:
        done.set();watcher.join(2);store.update_cell(key,active_episode=None,active_version=None)

class HumanProxyInvalid(Exception):
    """Eval vision was unavailable after retries: the cell is condition_invalid."""

def proxy_client(client,config=None,model=None):
    if client is not None:return client
    if (config or {}).get('model_source')=='codex':
        from .codex_client import CodexClient
        return CodexClient(timeout_seconds=90)
    credential=os.getenv('PARCC_API_KEY') or os.getenv('LITELLM_KEY')
    if not credential:
        path=get('litellm.key_file')
        if path.is_file():credential=path.read_text().strip()
    return ParccClient(api_key=credential,max_attempts=5 if (config or {}).get('budget_tier')=='dev' and model in FREE_MODELS else 1,timeout_seconds=90,stream=True)

def proxy_retry_events(provider,store,key,version,kind):
    if hasattr(provider,'retry_observer'):
        def retried(row):
            with store.tx() as db:store.event(db,'provider_retry',{'cell':key,'version':version,'kind':kind,**row})
        provider.retry_observer=retried
    return provider

def eval_answer(store,key,version,config,owner,artifact,client,*,allow_unavailable=False,success_condition=None):
    """Automatic, non-attention Eval after a settled execution."""
    from . import eval_agent as eva
    from .v2_evaluator import build_eval_evidence
    cell=store.cell(key);existing=job_for(cell,version,'eval')
    if existing and existing['state']=='settled':return json.loads(checked(eval_ref(existing['receipt'])).read_bytes())
    if existing and existing['state'] in {'claimed','needs_review'}:raise DevConflict('existing Eval claim cannot be redispatched')
    execution=job_for(cell,version,'execute')
    if not execution or execution['state']!='settled':raise DevConflict('Eval needs a settled execution')
    bundle=json.loads(checked(execution['receipt']['bundle']).read_bytes())
    evidence=build_eval_evidence(bundle['artifact_dir'],config)
    if success_condition:
        from openarm365_dev_v2.perception_boundary import public_success_condition as eval_view
        evidence['success_condition']=eval_view(success_condition)
    bound=len(json.dumps({k:v for k,v in evidence.items() if k!='frames'},ensure_ascii=False).encode())+len(evidence['frames'])*eva.FRAME_TOKEN_BOUND+4096
    seconds=120
    reservation={'eval_calls':1,'provider_tokens':bound+eva.MAX_TOKENS,'input_tokens':bound,'output_tokens':eva.MAX_TOKENS,'model_seconds':seconds}
    unmetered=eva.is_unmetered(config.get('eval_agent'))
    store.reserve_check(key,reservation,unmetered_eval=unmetered) if not existing else None
    job=store.reserve(key,version,'eval',reservation,unmetered_eval=unmetered,model_name=config['eval_agent']['model']);store.claim(job['job_id'],owner)
    try:
        provider=proxy_retry_events(proxy_client(client,config,config['eval_agent']['model']),store,key,version,'eval')
        record=eva.ask(evidence,eva.from_config(config),provider,cache_dir=Path(cell['artifact_dir']).parent.parent/'eval-cache')
        immutable(artifact,record)
        actual=dict(reservation);usage=record['usage']
        if record['cache_hit']:actual.update(provider_tokens=0,input_tokens=0,output_tokens=0,model_seconds=0)
        elif all(type(usage.get(k)) is int and usage[k]>=0 for k in ('total_tokens','prompt_tokens','completion_tokens')) and usage['total_tokens']==usage['prompt_tokens']+usage['completion_tokens']:
            actual.update(provider_tokens=usage['total_tokens'],input_tokens=usage['prompt_tokens'],output_tokens=usage['completion_tokens'],model_seconds=min(seconds,record['latency_seconds']))
        store.settle(job['job_id'],actual,{'eval_review':{'uri':str(artifact),'sha256':sha(artifact)},'cache_hit':record['cache_hit']})
        return record
    except eva.EvalUnavailable as exc:
        record={'schema_version':'attentionbench.eval-agent.v2','status':'unavailable_diagnostic' if allow_unavailable else 'invalid_vision_unavailable',
            'passed':None,'feedback':'Eval vision unavailable; public failure fallback' if allow_unavailable else '',
            'error':str(exc)[:300],'mode':'unavailable','model':config['eval_agent']['model'],'frames':[],'usage':{}}
        if exc.raw_answer_excerpt is not None:
            # Diagnostic data stays in the Eval artifact; public projections only use verdict fields.
            record.update(raw_answer_excerpt=exc.raw_answer_excerpt,finish_reason=exc.finish_reason,usage=exc.usage)
        immutable(artifact,record)
        store.settle(job['job_id'],job['reservation'],{'eval_review':{'uri':str(artifact),'sha256':sha(artifact)},'usage_accounting':'reservation_retained'})
        if not allow_unavailable:raise HumanProxyInvalid(str(exc))
        return record
    except BaseException as exc:
        store.unknown(job['job_id'],f'{type(exc).__name__}: {exc}',None)
        raise


def events_for_moment_selection(episode_dir, trace, exec_version):
    """Make private selection copies; never change the public feedback rows."""
    from .event_timing import derive_event_times
    derived = derive_event_times(episode_dir, trace)
    events = []
    for i, (row, result) in enumerate(zip(trace, derived)):
        copy = {**row, 'event_id': f'v{exec_version}:{i}'}
        stamp = row.get('timestamp')
        if result['status'] == 'derived':
            # The control-step derivation wins: a wall-clock stamp can fall after the last recorded frame
            # (planning or a rejected call takes time while the simulator does not step), which would be
            # reported as outside the sampled range although the scene is unchanged since the last frame.
            copy.update(timestamp=result['timestamp'], timestamp_basis='relative',
                        physical_sequence=result['physical_sequence'])
        elif (row.get('timestamp_basis') == 'relative' and type(stamp) in (int, float)
                and math.isfinite(stamp) and stamp >= 0):
            pass  # No derivation possible: an existing public relative timestamp is still usable.
        else:
            copy.pop('timestamp', None)
            copy.pop('timestamp_basis', None)
            copy['event_timing_reason'] = result['reason']
        events.append(copy)
    return events


def advisor_answer(store,key,exec_version,job_version,config,proxy,owner,artifact,client,hypothesis,decision):
    from . import dev_advisor_proxy as advisor
    from .v2_evaluator import build_eval_evidence
    from .moment_localization import select_moments,validate_selected_moments
    cell=store.cell(key);existing=job_for(cell,job_version,'advisor')
    if existing and existing['state']=='settled':return json.loads(checked(existing['receipt'].get('advisor_answer') or existing['receipt']['review']).read_bytes())
    if existing and existing['state'] in {'claimed','needs_review'}:raise DevConflict('existing Advisor claim cannot be redispatched')
    execution=job_for(cell,exec_version,'execute')
    if not execution or execution['state']!='settled':raise DevConflict('hint needs a settled execution')
    bundle=json.loads(checked(execution['receipt']['bundle']).read_bytes());evidence=build_eval_evidence(bundle['artifact_dir'],config)
    episode_root=Path(bundle['artifact_dir'])
    if hypothesis:
        hypothesis=withhold_words(hypothesis);public_screen(hypothesis);evidence['agent_hypothesis']=hypothesis[:1500]
    trace=evidence.get('public_feedback',{}).get('action_trace',[])
    event_ids=decision.get('event_ids',[])
    if cell['policy_id']=='full_trace_aware_attention_planner' and event_ids:
        events=events_for_moment_selection(bundle['artifact_dir'],trace,exec_version)
        timing=execution['receipt'].get('recording',{}).get('replay_timing')
        episode_root=Path(bundle['artifact_dir'])
        views=['external']+[view for view in ('left_wrist','right_wrist','side','top') if (episode_root/'recording_views'/view/'frames.jsonl').is_file()]
        def journal(path):
            try:return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
            except (OSError,ValueError):return []
        base_rows=journal(episode_root/'recording_frames'/'frames.jsonl');view_map={}
        views=['external']+[view for view in views[1:] if journal(episode_root/'recording_views'/view/'frames.jsonl')]
        if timing and len(base_rows)==len(timing.get('frame_trace_seconds',[])):
            for view in views[1:]:
                rows=journal(episode_root/'recording_views'/view/'frames.jsonl')
                if not rows:continue
                view_map[view]={}
                for index,base in enumerate(base_rows):
                    best=min(enumerate(rows),key=lambda pair:abs(pair[1].get('physical_sequence',0)-base.get('physical_sequence',0)))
                    view_map[view][index]={'frame_index':best[0],'video_seconds':timing['frame_video_seconds'][index],'trace_seconds':best[1].get('trace_seconds',timing['frame_trace_seconds'][index])}
        # A wrist-view index has no time meaning until its sample correspondence is known.
        views=['external']+[view for view in views[1:] if view in view_map]
        selected,localization=select_moments(events,event_ids,timing,available_views=views,max_frames=proxy['max_selected_frames'],view_index_map=view_map)
    else:selected,localization=[],{'status':'generic_fallback','reason':'policy_uses_full_trace' if cell['policy_id']!='full_trace_aware_attention_planner' else 'no_selected_events'}
    selected_frames=[]
    if localization['status']=='targeted':
        for moment in selected:
            folder=episode_root/'recording_frames' if moment['view']=='external' else episode_root/'recording_views'/moment['view']
            rows=base_rows if moment['view']=='external' else journal(folder/'frames.jsonl')
            if moment['frame_index']>=len(rows) or not isinstance(rows[moment['frame_index']].get('file'),str):
                selected=[];localization={'status':'generic_fallback','reason':'selected_frame_missing'};break
            path=folder/rows[moment['frame_index']]['file']
            if path.is_symlink() or not path.is_file() or path.parent!=folder:
                selected=[];localization={'status':'generic_fallback','reason':'selected_frame_missing'};break
            selected_frames.append({'moment_id':moment['moment_id'],'filename':str(path.relative_to(episode_root)),
                'view':moment['view'],'sha256':sha(path)})
    if localization['status']=='targeted' and proxy['mode']=='vision':
        import base64,io
        from PIL import Image
        visual=[]
        for row in selected_frames:
            path=episode_root/row['filename']
            raw=path.read_bytes()
            with Image.open(io.BytesIO(raw)) as source:
                picture=source.convert('RGB')
                if picture.width>768:picture=picture.resize((768,max(1,round(picture.height*768/picture.width))))
                output=io.BytesIO();picture.save(output,format='JPEG',quality=80)
            visual.append({**row,'data_url':'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()})
        evidence['frames']=visual
    elif localization['status']=='targeted':evidence['frames']=selected_frames
    else:selected_frames=[]
    validate_selected_moments(selected,localization)
    evidence['selected_moments']=selected;evidence['localization']=localization
    if localization['status']=='targeted':
        evidence['public_feedback']['action_trace']=[row for i,row in enumerate(trace) if f'v{exec_version}:{i}' in event_ids]
    evidence['question']=question_for(decision.get('context',{}).get('assessment'))
    if proxy['mode']=='vision':
        from .dev_request_view import build_request_view,shown_words,READ_WPS,WRITE_WPS
        timing=execution['receipt'].get('recording',{}).get('replay_timing') or {}
        video_times=timing.get('frame_video_seconds') or []
        # Views are synchronized: count the displayed timeline once, not once
        # per camera. A targeted request spans its selected samples plus one
        # sample interval; a generic request offers the whole replay timeline.
        if localization['status']=='targeted' and selected:
            sample_step=min((b-a for a,b in zip(video_times,video_times[1:])),default=0)
            shown_video_seconds=max(m['video_seconds'] for m in selected)-min(m['video_seconds'] for m in selected)+sample_step
        else:shown_video_seconds=max(video_times,default=(execution.get('actual') or {}).get('execution_seconds',0))
        version_row=next((v for v in cell['versions'] if v['version']==exec_version),None)
        diff=checked(version_row['diff']).read_text() if version_row else ''
        review=requested_eval(cell)
        request_view=build_request_view(task=evidence['task'],question=evidence['question'],reasoning='',
            frames=evidence['frames'][:proxy['max_selected_frames']],events=trace,
            failure=evidence.get('public_feedback',{}).get('public_error',''),diff=diff,
            eval_review=review,localization=localization,shown_video_seconds=shown_video_seconds)
        evidence=request_view
        view_ref=immutable(artifact.parent/'advisor-input.json',request_view)
    public_screen({k:v for k,v in evidence.items() if k!='frames'})
    bound=advisor.worst_case_input_bound(evidence);seconds=120
    recording_seconds=(execution.get('actual') or {}).get('execution_seconds',0)
    # The visual Advisor allows at most MAX_TOKENS output tokens. At roughly
    # 0.75 English words/token, 1024 tokens reserve 768 answer words.
    answer_word_reserve=math.ceil(advisor.MAX_TOKENS*0.75)
    logical=(shown_video_seconds+shown_words(evidence)/READ_WPS+answer_word_reserve/WRITE_WPS) if proxy['mode']=='vision' else advisor.logical_seconds(recording_seconds,proxy,selected_moments=selected,targeted=localization['status']=='targeted')
    reservation={'advisor_calls':1,'provider_tokens':bound+advisor.MAX_TOKENS,'input_tokens':bound,'output_tokens':advisor.MAX_TOKENS,'model_seconds':seconds,'help_count':1,'help_credits':1,'help_wait_seconds':seconds,'hint_human_seconds':logical}
    store.reserve_check(key,reservation,model_name=proxy['model']) if not existing else None
    job=store.reserve(key,job_version,'advisor',reservation,model_name=proxy['model']);store.claim(job['job_id'],owner)
    try:
        provider=proxy_retry_events(proxy_client(client,config,proxy['model']),store,key,job_version,'advisor')
        record=advisor.ask(evidence,proxy,provider,cache_dir=Path(cell['artifact_dir']).parent.parent/'advisor-cache')
        actual_logical=record.get('hint_human_seconds',logical)
        record.update(requested=True,request_type='hint',selected_moments=selected,selected_frame_manifest=selected_frames,localization=localization,question=evidence['question'],logical_human_seconds=actual_logical,recording_seconds=recording_seconds,answer_latency_seconds=proxy['answer_latency_seconds'])
        if proxy['mode']=='vision':record['request_view']=view_ref
        immutable(artifact,record)
        actual=dict(reservation);actual['hint_human_seconds']=actual_logical;usage=record['usage']
        if record['cache_hit']:actual.update(provider_tokens=0,input_tokens=0,output_tokens=0,model_seconds=0,help_wait_seconds=0)
        elif all(type(usage.get(k)) is int and usage[k]>=0 for k in ('total_tokens','prompt_tokens','completion_tokens')) and usage['total_tokens']==usage['prompt_tokens']+usage['completion_tokens']:
            actual.update(provider_tokens=usage['total_tokens'],input_tokens=usage['prompt_tokens'],output_tokens=usage['completion_tokens'],model_seconds=min(seconds,record['latency_seconds']),help_wait_seconds=min(seconds,record['latency_seconds']))
        store.settle(job['job_id'],actual,{'advisor_answer':{'uri':str(artifact),'sha256':sha(artifact)},'cache_hit':record['cache_hit'],
            **({'request_view':view_ref} if proxy['mode']=='vision' else {}),
            **{k:record[k] for k in ('shown_video_seconds','shown_words','answer_words','read_wps','write_wps') if k in record}})
        return record
    except advisor.AdvisorUnavailable as exc:
        record={'schema_version':'attentionbench.advisor-proxy.v3','status':'invalid_vision_unavailable',
                'model':proxy['model'],'mode':'vision','feedback':'','error':str(exc)[:300],
                'frames':[{k:f[k] for k in ('view','sha256','filename')} for f in evidence['frames']]}
        immutable(artifact,record)
        store.settle(job['job_id'],job['reservation'],{'advisor_answer':{'uri':str(artifact),'sha256':sha(artifact)},'usage_accounting':'reservation_retained'})
        raise HumanProxyInvalid('advisor_vision_unavailable: '+str(exc))
    except BaseException as exc:
        store.unknown(job['job_id'],f'{type(exc).__name__}: {exc}',None)
        raise


def question_for(assessment):
    category=(assessment or {}).get('failure_type','unknown') if isinstance(assessment,dict) else 'unknown'
    templates={'code_validation':'Which public SDK or syntax error should the next code version fix?',
        'sdk_usage':'Which SDK call or argument should the next version correct?',
        'planning_execution':'Which motion command should the next version revise?',
        'task_incomplete':'What task step should the next version complete?',
        'grasp':'What change to the grasp call should the next version try?',
        'placement':'What change to the placement call should the next version try?',
        'transport':'What change to the transport call should the next version try?',
        'perception':'What public observation should the next version use to locate the target?',
        'unknown':'Which trace-grounded repair should the next version try?'}
    return templates.get(category,'Which trace-grounded repair should the next version try?')


def requested_eval(cell):
    """Read only the automatic Eval job; legacy requested reviews are not verdicts."""
    if not cell['versions']:return None
    last=cell['versions'][-1];job=job_for(cell,last['version'],'eval')
    if job and job['state']=='settled' and eval_ref(job.get('receipt',{})):
        value=json.loads(checked(eval_ref(job['receipt'])).read_bytes())
        if value.get('status')=='completed':
            from .eval_agent import visible_review
            return visible_review(value)
    return None

def run_cell(store,exp,m,key,through_version,owner,*,client=None,runner_factory=None):
    if m.get('dev_mode')=='agent':
        from .dev_agent_loop import run_agent_cell
        return run_agent_cell(store,exp,m,key,through_version,owner,client=client,runner_factory=runner_factory)
    from .dev_experiment import verify_manifest
    cell=store.cell(key);root=Path(exp['artifact_dir'])/'cells'/key;root.mkdir(parents=True,exist_ok=True)
    config=m['configs'][f"{cell['task_id']}:{cell['seed']}"];source=m['initial_sources'][cell['task_id']]['source']
    condition=m.get('success_conditions',{}).get(f"{cell['task_id']}:{cell['seed']}") if config.get('execution_settings',{}).get('profile')=='r5-fixture-20261031' else None
    if condition:
        from openarm365_dev_v2.perception_boundary import public_success_condition as eval_view
        immutable(root/'docs/success_condition.json',eval_view(condition))
    created=cell.get('created_at') or time.time()
    store.update_cell(key,state='running',owner=owner,created_at=created,artifact_dir=str(root),initial_source=source)
    if not (root/'config.json').exists():immutable(root/'config.json',config)
    if not (root/'session-lock.json').exists():immutable(root/'session-lock.json',{'cell':key,'manifest':exp['manifest'],'config':{'uri':str(root/'config.json'),'sha256':sha(root/'config.json')},'initial_source_sha256':m['initial_sources'][cell['task_id']]['sha256'],'budget':cell['budget'],'model':m['model'],'formal_eligible':False})
    try:
        if cell.get('planner_features'):store.start_cell_clock(key)
        while True:
            verify_manifest(exp);cell=store.cell(key)
            from .dev_disk import pause_if_low
            pause_if_low(store,cell['experiment_id'])
            with store.tx() as db:current=store.get(db,'experiments',cell['experiment_id'])
            if cell['state']=='condition_invalid':return
            if current['cancelled']:store.update_cell(key,state='cancelled',reason='operator_cancel');return
            # Step boundary: the previous step settled and the next has not started.
            if current.get('pause_requested_at'):store.update_cell(key,state='planned',reason='operator_paused');return
            # Task boundary only. Any interactive switch makes a mixed session.
            if cell.get('pending_policy'):
                store.update_cell(key,policy_id=cell['pending_policy'],pending_policy=None,policy_segments=cell['policy_segments']+[cell['pending_policy']])
                cell=store.cell(key)
            last=cell['versions'][-1] if cell['versions'] else None
            if last and last['valid'] and ('goal_id' not in m or sum(j['kind']=='execute' and j['state']=='settled' and not (j.get('receipt') or {}).get('diagnostic') for j in cell['jobs'])<m['target_valid_executions']):
                job=job_for(cell,last['version'],'execute')
                if not job:
                    execute(store,key,last['version'],last,config,owner,root/f"v{last['version']}",runner_factory,client);continue
                if job['state']!='settled':raise DevConflict('unsettled execution never redispatched')
            if last and last['valid'] and job_for(store.cell(key),last['version'],'execute') and job_for(store.cell(key),last['version'],'execute')['state']=='settled' and not job_for(store.cell(key),last['version'],'eval') and config.get('eval_agent',{}).get('enabled'):
                eval_answer(store,key,last['version'],config,owner,root/f"v{last['version']}"/'eval-review.json',client,
                    allow_unavailable=m['selection']['mode'] in ('interactive','diagnostic'),success_condition=condition);continue
            if last and last['valid'] and config.get('eval_agent',{}).get('enabled'):
                eval_job=job_for(store.cell(key),last['version'],'eval')
                if eval_job and eval_job['state']!='settled':raise DevConflict('unsettled Eval cannot be bypassed')
                if eval_job and eval_job['state']=='settled' and eval_ref(eval_job.get('receipt',{})):
                    eval_record=json.loads(checked(eval_ref(eval_job['receipt'])).read_bytes())
                    if eval_record.get('status')=='invalid_vision_unavailable':
                        store.update_cell(key,state='condition_invalid',reason='eval_vision_unavailable');return
                verdict=requested_eval(store.cell(key))
                if verdict and verdict['passed'] is True:
                    store.update_cell(key,state='completed',reason='eval_passed');return
            count=len(cell['versions'])
            if 'goal_id' in m:
                executions=sum(j['kind']=='execute' and j['state']=='settled' and not (j.get('receipt') or {}).get('diagnostic') for j in cell['jobs'])
                complete=count>=m['target_depth'] and executions>=m['target_valid_executions']
                pending=any(j['kind']=='model' and j['state']=='settled' and j['version']>count for j in cell['jobs'])
                if not pending and (complete or count>=m['max_versions']):
                    store.update_cell(key,state='completed' if complete else 'failed',reason='target_G_E_reached' if complete else 'max_versions_reached');return
                if not pending and count>=through_version:store.update_cell(key,state='planned',reason='generation_layer_boundary');return
            if 'goal_id' not in m and count>=through_version:
                store.update_cell(key,state='completed' if count>=2 else 'planned',reason='fixed_iteration_boundary');return
            if not ('goal_id' in m and pending) and (store.goal_for_cell(key)['remaining']['dev_calls']<1 or (store.goal_for_cell(key)['remaining']['executions']<1 and ('goal_id' not in m or executions<m['target_valid_executions']))):raise DevBudgetExhausted('original goal count budget exhausted before generation')
            version=count+1;directory=root/f'v{version}';directory.mkdir(exist_ok=True)
            feedback,previous,failures,prior=feedback_for(cell)
            if not last:previous=source
            # A continued run's v1 sees the source attempt's feedback; its help decision stays that of a fresh v1,
            # because the source attempt's recording belongs to the other run.
            from .dev_fork import initial_feedback
            carried=initial_feedback(m) if not last else None
            packet,decision_ref,help_ref=attention(store,key,version,feedback,previous,failures,prior,m,owner,directory,client)
            if carried is not None:feedback=carried
            if packet['action']=='stop':store.update_cell(key,state='failed',reason=packet['reason']);return
            remaining={k:max(0,cell['budget'][k]-store.cell(key)['used'][k]) for k in cell['budget']}
            if 'goal_id' in m:
                for resource in ['model_seconds','execution_seconds','help_wait_seconds']:
                    remaining[resource]=max(0,cell['budget'][resource]-sum(j['reservation'].get(resource,0) for j in store.cell(key)['jobs'] if j['state']=='settled'))
            from .dev_version_history import enabled,build
            history=build(cell,trace_visible=m['trace_visible']) if m.get('dev_version_history') is True and enabled(config) and not m.get('validation_experiment') else None
            messages=model_messages(config,previous,feedback,packet,remaining,m['trace_visible'],m.get('source_size_limit_bytes'),version_history=history,success_condition=condition)
            projection_ref=None
            if cell.get('runtime'):
                messages,projection=project_messages(messages,cell['runtime']['max_input_bytes_per_request'])
                if projection is not None:
                    projection_ref=immutable(directory/'dev-public-feedback-projection.json',projection)
            from .dev_planner_memory import cell_memory,layered
            if cell_memory(cell) and not (job_for(store.cell(key),version,'model') or {}).get('actual'):
                from .dev_planner_memory import load_memory
                load_memory(store,key,version,previous,config,cell_memory(cell),directory,layered(cell))
            text,request,response,usage=provider_call(store,key,version,'model',messages,owner,directory,client)
            text=text.strip()
            if text.startswith('```'):text=re.sub(r'^```(?:json)?\s*|\s*```$','',text)
            try:
                obj=json.loads(text);new_source=obj['source'];reason=obj['reason']
                if not isinstance(new_source,str) or not isinstance(reason,str):raise ValueError('source/reason must be strings')
                public_screen(new_source);public_screen(reason)
                if m.get('source_size_limit_bytes') and len(new_source.encode())>m['source_size_limit_bytes']:raise ValueError('source_size_limit_exceeded')
            except Exception as exc:new_source=previous;reason='Provider output invalid; complete previous source retained without execution';error=f'JSON/source format invalid: {type(exc).__name__}'
            else:
                try:validate_generated_policy(new_source,config=config,manifest=m);error=None
                except Exception as exc:error=validation_diagnostic(new_source,exc,config={'schema_version':'attentionbench.openarm365-dual-dev-config.v1','robot':'OpenArm365','execution_arm':'both'})
            # Diagnostics are authored-code errors only; reject contaminated text.
            if error:
                try:public_screen(error)
                except ValueError:error='Generated code violates the public SDK validator'
            src=immutable(directory/'policy.py',new_source);diff=immutable(directory/'diff.patch',''.join(difflib.unified_diff(previous.splitlines(True),new_source.splitlines(True),fromfile=f'v{version-1}',tofile=f'v{version}')))
            record={'version':version,'source':src,'diff':diff,'reason':reason,'valid':error is None,'validation_error':error,'model_input':request,'model_output':response,'usage':usage,'decision':decision_ref,'help':help_ref,'manifest':exp['manifest'],'config_sha256':sha(root/'config.json'),'formal_eligible':False}
            if projection_ref:record['dev_public_feedback_projection']=projection_ref
            memory_path=directory/'memory-input.json'
            if memory_path.exists():
                memory_packet=json.loads(memory_path.read_bytes())
                record['memory_provenance']=memory_provenance(memory_packet)
            if cell.get('run_notes') is True:
                from .memory_run_notes import delivered
                run_entries=delivered(directory)
                if run_entries:record['run_notes']={'note_ids':[e['note_id'] for e in run_entries],'excluded_from_results':True}
            immutable(directory/'version.json',record);store.version(key,record)
            if cell.get('planner_features'):
                from .dev_planner import PlannerControl
                PlannerControl(store).associate_generation(key,version,request,src)
                memory_path=directory/'memory-input.json'
                if memory_path.exists():
                    memory_packet=json.loads(memory_path.read_bytes())
                    provenance=memory_provenance(memory_packet)
                    with store.tx() as db:store.event(db,'planner_memory_generation',{'cell':key,'version':version,'memory_packet':{'uri':str(memory_path),'sha256':sha(memory_path)},'model_input':request,'result_source':src,'seeded_for_tests':provenance['seeded_for_tests'],'excluded_from_results':provenance['excluded_from_results']})
            if cell.get('planner_features') and cell['planner_features']['memory'] and help_ref:
                from .dev_planner_memory import stage_candidate
                feedback_ref=immutable(directory/'candidate-public-feedback.json',feedback)
                stage_candidate(store,key,version,help_ref,src,feedback_ref,directory)
    except HumanProxyInvalid as exc:
        reason=str(exc)[:200]
        store.update_cell(key,state='condition_invalid',reason=reason if reason.startswith('advisor_vision_unavailable:') else 'eval_vision_unavailable: '+reason)
    except PlannerActionBlocked as exc:
        store.update_cell(key,state='cancelled' if 'cancelled' in str(exc) else 'failed',reason=str(exc))
    except DevBudgetExhausted as exc:
        cell=store.cell(key);store.update_cell(key,state='failed' if cell['versions'] else 'not_started',reason=str(exc))
    except DevConflict as exc:
        if str(exc).startswith('Eval safety call cap reached'):
            store.update_cell(key,state='needs_review',reason=str(exc));return
        unresolved=any(j['state'] in {'claimed','needs_review'} for j in store.cell(key)['jobs'])
        store.update_cell(key,state='needs_review' if unresolved else 'planned',reason=f'{type(exc).__name__}: {exc}');raise
    except BaseException as exc:
        # Already claimed failures are held by provider_call/execute; no retries.
        unresolved=any(j['state'] in {'claimed','needs_review'} for j in store.cell(key)['jobs'])
        store.update_cell(key,state='needs_review' if unresolved else 'planned',reason=f'{type(exc).__name__}: {exc}');raise
    finally:
        store.update_cell(key,owner=None)
        from .frame_cleanup import schedule
        schedule(root)
