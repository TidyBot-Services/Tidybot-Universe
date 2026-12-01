"""Trusted agent controller. No private completion evidence enters the session."""
import hashlib
import json
from pathlib import Path
import socket
import sys
import time
import traceback
from .dev_agent_broker import Broker, FakeEvaluator
from .dev_agent_ledger import AgentLedger, LedgerBudget
from .dev_agent_quota import QuotaMonitor, probe_weekly_quota, quota_stop_reason
from .dev_agent_token_caps import TokenCaps, accepted_versions
from .dev_capability_switches import enabled as capability_enabled

# Standard eval-vs-native-success v2 (owner 11-29): Eval sees what Dev sees and no simulator ground truth, so a requirement
# the frames and public logs cannot settle must be named and failed, never assumed.
UNCONFIRMED_RULE = '''

## Requirements you cannot confirm
You see only what Dev sees: the task, the public success rule (if any), this execution's public records and frames, and
Dev's code. You do not see the simulator's own checks or its result. For each requirement of the task, say what you saw
and where. If the frames and public logs cannot settle a requirement, write "这一项无法确认" for it and set `passed` to
false. Never count a requirement as met because the picture looks right.
'''
# 11-30 (owner): a task checked on several scenes gets one Eval per scene, and each sees only its own scene. Judging the
# whole task there failed ~113 of 267 EASY15-terra scene Evals with "run all scenes". The harness combines the scenes; the
# simulator still decides success. Nothing is loosened: a requirement this scene's records cannot settle still fails.
SCENE_SCOPE_RULE = '''

## This Eval covers one scene
The task is checked on several scenes, and each scene gets its own Eval. You are judging only the scene whose execution
you were given. Judge whether this execution meets the task's requirements in this scene. Do not fail it, and do not
write "这一项无法确认", because other scenes are not shown to you or have not run: the harness combines the scenes'
results. Every other rule above still applies to this scene.
'''
# 11-30 (owner: "按论文给 Eval 看", paper Sec. III-A): the simulator passes each scene's pass/fail to a fresh Eval,
# which writes the diagnostic report around it. Overrides the v2 rule above for runs with eval_simulator_result.
SIMULATOR_RESULT_RULE = """

## The simulator's result (this overrides every rule above about setting `passed`)
simulator_result.json gives the simulator's own pass/fail for this execution's scene (`scene_passed`), the same
result Dev receives. Set `passed` to exactly that value. Your job is the diagnostic report: from the frames, the
public logs and Dev's code, explain why this execution passed or failed, which part of the task (and of task.json
success_rule, when present) was missed and where you saw it (frame file, log entry), and what Dev should change.
If the records cannot show why, say plainly what you could not see.
"""
from .dev_agent_replay import freeze_origin
from .dev_agent_session import CodexAgentSession
from .dev_agent_workspace import Workspace, atomic_write, encode
from .dev_agent_cross_seed import scenes_for

CONTINUE_MESSAGE='Eval judged this version as passed, but the run has not ended; continue.'
# The only causes allowed to end a run early (r5, 10-29). Everything that
# happens inside one version - execution, completion read, Eval, help, export,
# history - is that version's result; native unknown means "not completed".
# Remote time-share: what the page and the record say when a run stopped itself for making no progress. Never a cancel.
NO_PROGRESS_MESSAGE='Stopped automatically: no new execution, version or help request for 2 hours of active time (waits for the robot not counted).'
NO_PROGRESS_POLL=30
# 11-25 (owner): a run whose model turns make no progress stops itself. devexp-8414588d spun 350 turns while every
# practice was rejected before dispatch (nothing charged, so no budget fell). A turn makes progress only when it
# dispatches an execution or gets a new version accepted; a probe alone does not. Counted per run, kept in loop.json.
QUIET_TURN_LIMIT=10
QUIET_TURNS_MESSAGE='Stopped automatically: 10 model turns in a row with no execution and no new version.'
FATAL_CAUSES=frozenset({'ledger_invariant','broker_invariant','quota_stop','quota_unavailable','wall_stop','operator_cancel',
                        # Added: the Dev model process itself failing 3 turns in a row.
                        'session_failure'})
SESSION_FAILURE_LIMIT=3
# Normal (non-fatal) stop after K consecutive executed versions where Eval passed
# but the native check did not (10-29); flagged for operator review in the UI.
DISAGREEMENT_LIMIT=2
DISK_CHECK_INTERVAL=10


def disagreement_streak(rows):
    streak=0
    for row in sorted(rows,key=lambda r:r['version']):
        streak=streak+1 if row.get('eval_verdict')=='pass' and row.get('native_success') is False else 0
    return streak


def fatal_cause(broker, session_failures):
    if broker is not None and broker.quarantined:
        detail=str((broker.failure or {}).get('detail',''))
        return 'ledger_invariant' if detail.startswith('BrokerInvariant: ledger_') or 'ledger_' in detail[:40] else 'broker_invariant'
    if session_failures>=SESSION_FAILURE_LIMIT:return 'session_failure'
    return None


def bootstrap(workspace, ledger, policy):
    from .dev_agent_prompts import DEV_PROMPT
    prompt=DEV_PROMPT
    if workspace is not None and (workspace.canonical/'docs/previous-run.md').is_file():
        prompt+='\nRead docs/previous-run.md for the earlier run’s history up to the selected attempt.'
    if 'trial_runs' in ledger.limits:
        prompt=prompt.replace('10 formal versions, 40 moving executions, 300 read-only probes','1 formal version, 4 no-eval trial runs, 60 read-only probes').replace('21600 active wall seconds','1920 active wall seconds')
    else:
        # Keep hash-bound historical prompts intact; show this run's frozen budget at runtime.
        was=('10 formal versions, 40 moving executions, 300 read-only probes','21600 active wall seconds')
        if any(text not in prompt for text in was):raise ValueError('prompt_budget_text_missing')
        count=lambda key:'unlimited' if ledger.limits[key] is None else str(ledger.limits[key])
        prompt=prompt.replace(was[0],f"{ledger.limits['formal_versions']} formal versions, {count('moving_executions')} moving executions, {count('read_only_probes')} read-only probes").replace(was[1],f'{ledger.wall_seconds} active wall seconds')
    if getattr(ledger,'wall_unlimited',False):
        sentence='The run has %d active wall seconds.'%ledger.wall_seconds
        if sentence not in prompt:raise ValueError('prompt_budget_text_missing')
        prompt=prompt.replace(sentence,'The run has no wall-clock limit, but it stops after 7200 active seconds with no new execution, version or help request. Executions may wait for the shared robot; that wait is not counted.')
    return prompt+'\nHelp policy: '+policy+'. See docs/tools.md for its exact availability.\nBudgets: '+json.dumps(ledger.limits,sort_keys=True)



def trusted_completion(executor, directory, result):
    """Read ONLY the execution's private, digest-bound result reference."""
    ref=getattr(executor,'native_result_ref',None)
    if not isinstance(ref,dict):raise ValueError('completion_evidence_missing')
    path=Path(ref.get('uri',''))
    if not path.resolve().is_relative_to(directory.resolve()):raise ValueError('completion_evidence_outside_execution')
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=ref.get('sha256'):raise ValueError('completion_evidence_digest')
    value=json.loads(data)
    if value.get('evaluated') is not True:raise ValueError('completion_evidence_unavailable')
    return value.get('native_success') is True or value.get('object_in_sink') is True


def drive(workspace, session, ledger, *, executor, prober, evaluator=None, helper=None, quota=None,
          policy='reactive_help', completion_reader=trusted_completion, control=lambda:None,
          version_record=lambda row:None, progress=lambda row:None, external_deadline=None, quota_interval=60,
          memory=None, exporter=None, before_step=lambda kind:True,
          agent_policy_version='agent-policy-v1', validation=False, advisor_client_constructed=False, sim_token=None,
          prespawn=False, cross_seed=None, scene_evaluator_factory=None, first_success=lambda rec:None,
          scene_best=lambda best:None, tier_marks=lambda marks:None, eval_precision=lambda value:None,
          scene_prober_factory=None, scene_executor_factory=None, own_config=None, token_caps=None, fresh_session=False):
    """Injectable offline seam; production always supplies a preflighted session."""
    if agent_policy_version not in ('agent-policy-v1','agent-policy-v2'):
        raise ValueError('unsupported agent policy version')
    memory_visible=True
    if agent_policy_version=='agent-policy-v2' and not validation:
        from .dev_agent_policies import memory_exposed
        memory_visible=memory_exposed(policy)
    thread_versions=None  # item 10: accepted versions when the current Dev thread began (fresh_session runs only)
    from .dev_capability_switches import enabled as cap_on
    # 11-30 (owner): only the paper's stops (success, the $35 cap, the submission limit) end such a run.
    paper=bool(own_config) and cap_on(own_config,'paper_stops')
    eval_gt=bool(own_config) and cap_on(own_config,'eval_simulator_result')
    stop=None;successful={};completion_failures={};delivered=0;idle=0;quiet_turns=0;saved_streak=None;broker=None;events=[];session_failures=0;export_errors=[];memory_errors=[]
    state_path=workspace.private/'loop.json'
    if state_path.exists():
        state=json.loads(state_path.read_bytes());delivered=state['delivered'];idle=state['idle'];events=state['events']
        quiet_turns=state.get('quiet_turns',0);saved_streak=state.get('rejection_streak')
        thread_versions=state.get('thread_versions')
        if token_caps is not None:token_caps.restore(state.get('token_caps'))
    if memory_visible and memory is not None and hasattr(memory,'store'):
        memory_errors=list(memory.store.cell(memory.key).get('memory_errors',[]))
    def cross_seed_marks():
        receipts=(workspace.private/'cross-seed').glob('v[0-9][0-9][0-9][0-9].json')
        rows=[json.loads(path.read_bytes()) for path in receipts]
        return dict(pending_seed_drawn=any(row.get('pending_seed_drawn', False) for row in rows),
                    tiers_unknown=any(row.get('tiers_unknown', False) for row in rows))
    def save():
        streak=broker.rejection_streak if broker is not None else saved_streak
        atomic_write(workspace.private,'loop.json',encode(dict(delivered=delivered,idle=idle,events=events,
            quiet_turns=quiet_turns,rejection_streak=streak,**({'token_caps':token_caps.state()} if token_caps is not None else {}),
            **({'thread_versions':thread_versions} if fresh_session else {}))))
    def memory_error(number,exc,phase):
        # Advice failure is recoverable for ordinary runs, but never a valid
        # empty treatment. Persist before continuing/returning, even without export.
        row=dict(version=number,phase=phase,error=type(exc).__name__+': '+str(exc))
        memory_errors.append(row)
        atomic_write(workspace.private,'errors/memory-%06d.json'%len(memory_errors),encode(row))
        from .dev_agent_view import clean
        event=dict(event_id=len(events)+1,op='memory',status='error',**clean(row))
        events.append(event);workspace.publish('events/evt%06d.json'%len(events),event);save()
        if hasattr(memory,'store'):
            with memory.store.tx() as db:
                cell=memory.store.get(db,'cells',memory.key)
                cell['memory_errors']=[*cell.get('memory_errors',[]),row]
                memory.store.put(db,'cells',memory.key,cell)
                memory.store.event(db,'agent_memory_error',dict(cell=memory.key,status='error',**row))
        return row
    def finish_v2(reason):
        if agent_policy_version!='agent-policy-v2' or not helper or not hasattr(helper,'finish'):return
        cause=fatal_cause(broker,session_failures) if reason=='fatal_error' else None
        trigger=('pause' if reason=='operator_paused' else 'cancel' if reason=='operator_cancel' else
                 'quota_unavailable' if reason=='quota_unreadable_after_probe' else
                 'session_failure' if cause=='session_failure' else 'fatal' if reason=='fatal_error' else
                 reason if reason in ('wall_stop','quota_stop','quota_unavailable') else 'run_end')
        deadline=time.monotonic()+ledger.snapshot()['wall_remaining']
        if external_deadline is not None:deadline=min(deadline,time.monotonic()+max(0,external_deadline-time.time()))
        helper.finish(reason=trigger,deadline=deadline)
        if broker:broker._regenerate_history()

    def cut(kind,response):
        number=int(response['version_id'][1:])
        if kind=='post-feedback':
            from .memory_use import event_cursor
            try:
                with session.quiesce():cursor=event_cursor(workspace.private)
            except Exception as exc:
                cursor=dict(error=type(exc).__name__+': '+str(exc))
            atomic_write(workspace.private,f'memory/v{number}/memory-use-end.json',encode(cursor))
        if kind=='pre-submit' and validation and memory:
            from .dev_agent_broker import BrokerInvariant
            try:
                envelope=memory.validation.prepare(response)
                executor.memory_validation=envelope
                if exporter:exporter.memory_validation=envelope
            except Exception as exc:
                traceback.print_exc()
                raise BrokerInvariant('validation_dispatch_failed: '+str(exc)) from exc
        label=kind+'-v'+str(number)+('-pre-help' if kind=='post-feedback' else '')
        freeze_origin(workspace,label,metadata=dict(version_id=response['version_id'],execution_id=response.get('execution_id'),
            budgets=ledger.snapshot(),session=session.checkpoint(),request_cursor=len(broker.records),
            **(dict(agent_policy_version=agent_policy_version,policy_state_sha256=hashlib.sha256(encode(helper.state)).hexdigest(),
                    policy_counters={k:helper.state[k] for k in ('retry_failures','cumulative_failed_versions',
                        'trace_failed_versions','completed_execution_count','last_help_execution_count')})
               if agent_policy_version=='agent-policy-v2' and helper else {})),quiesce=session.quiesce)
    def execution(response,directory,result):
        if response['op']=='submit':
            if result.get('memory_revoked'):return
            if result.get('limit_exceeded'):
                # 12-01: over a per-execution cap counts as failed, even when the scene was solved.
                successful[response['version_id']]=False
                atomic_write(workspace.private,'completion/'+response['version_id']+'.json',encode(dict(success=False,error=None,limit_exceeded=list(result['limit_exceeded']))))
                return
            try:successful[response['version_id']]=completion_reader(executor,directory,result)
            except Exception as exc:
                # Unevaluated/unreadable native: not completed, recorded privately only.
                successful[response['version_id']]=None
                completion_failures[response['version_id']]=type(exc).__name__+': '+str(exc)
            atomic_write(workspace.private,'completion/'+response['version_id']+'.json',encode(dict(success=successful[response['version_id']],error=completion_failures.get(response['version_id']))))
    def version(response,value):
        nonlocal stop
        vid=response['version_id'];success=successful.get(vid)
        saved=workspace.private/'completion'/(vid+'.json')
        if vid not in successful and saved.exists():
            previous=json.loads(saved.read_bytes());success=previous['success']
            if previous.get('error'):completion_failures[vid]=previous['error']
        row=dict(version=int(vid[1:]),version_id=vid,execution_id=response.get('execution_id'),
                 valid=value['outcome']['status']!='invalid_submission',formal_eligible=False,
                 eval=value.get('eval'),eval_verdict=('pass' if value.get('eval',{}).get('passed') is True else 'fail' if value.get('eval',{}).get('passed') is False else 'unavailable'),native_success=success,
                 agreement=(value.get('eval',{}).get('passed')==success if type(value.get('eval',{}).get('passed')) is bool and type(success) is bool else None))
        row['policy_verdict']=('passed' if value.get('eval',{}).get('passed') is True else 'failed' if value.get('eval',{}).get('passed') is False else 'unavailable')
        row['summary']=broker.records[response['request_id']]['request']['payload'].get('summary', '').strip()
        row['agree']=row['agreement']
        if vid in completion_failures:row.update(native='unknown',native_error=completion_failures[vid])
        row['reason']=broker.records[response['request_id']]['request']['payload'].get('reason') or value['outcome']['status']
        cross=None
        v3=bool(cross_seed and cross_seed.v3)
        if (success or v3) and cross_seed is not None and row['valid']:
            full_visible=cross_seed.block.get('visibility') in ('full-v2','scenes-v3')
            # A restart reuses the sealed private scene receipt. Never execute or evaluate it twice.
            receipt=workspace.private/'cross-seed'/f'{vid}.json'
            try:
                if receipt.exists():cross=json.loads(receipt.read_bytes())
                else:
                    source=(workspace.private/'sources'/(response['request_id']+'.py')).read_bytes()
                    def publish_scene(scene_vid, number, scene_source, execution_result):
                        base=f'versions/{scene_vid}/scenes/scene-{number}/'
                        broker._execution(f'scene-{number}',scene_source,execution_result,base=base,history=False,scene=True,scene_number=number)
                        workspace.publish(base+'execution.json',dict(version_id=scene_vid,scene=number,op='submit'))
                        from .dev_agent_diagnose import build
                        diagnosis=build(workspace.canonical,base.rstrip('/'))
                        workspace.publish(base+'diagnose.json',diagnosis)
                        return diagnosis
                    def evaluate_scenes(scene_vid, runs):
                        import concurrent.futures
                        from .dev_agent_eval import unavailable, feedback as eval_feedback
                        from .dev_agent_cross_seed import public_error
                        pool=concurrent.futures.ThreadPoolExecutor(max_workers=2)
                        futures={}
                        for number,run in enumerate(runs,2):
                            base=f'versions/{scene_vid}/scenes/scene-{number}/'
                            if run['outcome']=='env_error':
                                run.update(eval='unavailable',eval_reason=run.get('error','Scene verification unavailable.'),eval_advice='Read the scene files.',eval_rule='none')
                                workspace.publish(base+'eval.json',unavailable(scene_vid,run['eval_reason']))
                                continue
                            if run.get('publish_error'):
                                run.update(eval='unavailable',eval_reason='Scene publication failed: '+public_error(run['publish_error']),eval_advice='Inspect the scene publication error.',eval_rule='none')
                                if 'run_stopped_during_export' in run['publish_error']:
                                    run.update(eval_reason='The run was stopped before this scene finished recording.',eval_advice='None: the run was stopped.')
                                workspace.publish(base+'eval.json',unavailable(scene_vid,run['eval_reason']))
                                continue
                            from .dev_agent_eval import try_ran, not_evaluated
                            if not try_ran(workspace,base):
                                verdict=not_evaluated(scene_vid)  # 11-24: never Eval a scene try that did not run
                                run.update(eval='not_evaluated',eval_reason=verdict['reason'],eval_advice=verdict['advice'],eval_rule='none')
                                workspace.publish(base+'eval.json',verdict)
                                continue
                            if scene_evaluator_factory is None:
                                run.update(eval='unavailable',eval_reason='Scene Evaluator is unavailable.',eval_advice='Inspect the scene files.',eval_rule='none')
                                workspace.publish(base+'eval.json',unavailable(scene_vid,run['eval_reason']))
                                continue
                            try:
                                evaluator,rule=scene_evaluator_factory(run['seed'])
                                run['eval_rule']=rule
                                futures[pool.submit(evaluator.evaluate,dict(version_id=scene_vid,execution_id=response.get('execution_id')),
                                    deadline=time.monotonic()+broker.timeouts['evaluate'],source_prefix=base,
                                    eval_root=f'{scene_vid}/scene-{number}',hide_seed=True,
                                    simulator_passed={'pass':True,'fail':False}.get(run.get('outcome')) if eval_gt else None)]=(number,run,evaluator)
                            except Exception as exc:
                                run.update(eval='unavailable',eval_reason=type(exc).__name__+': '+public_error(exc),eval_advice='Inspect the scene files.',eval_rule='none')
                                workspace.publish(base+'eval.json',unavailable(scene_vid,run['eval_reason']))
                        done,pending=concurrent.futures.wait(futures,timeout=broker.timeouts['evaluate']) if futures else (set(),set())
                        for future in pending:
                            number,run,evaluator=futures[future]
                            evaluator.cancel();future.cancel()
                        for future,(number,run,evaluator) in futures.items():
                            if future in done:
                                try:verdict=future.result()
                                except Exception as exc:verdict=unavailable(scene_vid,type(exc).__name__+': '+public_error(exc))
                            else:verdict=unavailable(scene_vid,'timeout')
                            if not isinstance(verdict,dict):verdict=unavailable(scene_vid,'invalid_verdict')
                            from .dev_agent_eval import evidence_paths
                            verdict=evidence_paths(workspace,eval_feedback(verdict),
                                f'versions/{scene_vid}/scenes/scene-{number}/',number)
                            workspace.publish(f'versions/{scene_vid}/scenes/scene-{number}/eval.json',verdict)
                            run.update(eval='passed' if verdict.get('passed') is True else 'failed' if verdict.get('passed') is False else 'unavailable',
                                       eval_reason=verdict.get('reason'),eval_advice=verdict.get('advice'),eval_usage=evaluator.usage,
                                       evidence_frames=verdict.get('evidence_frames',[]))
                            if evaluator.quota and evaluator.usage is not None and not getattr(evaluator,'usage_counted',False):
                                evaluator.quota.spent(evaluator.usage)
                        pool.shutdown(wait=False,cancel_futures=True)
                    if v3:
                        cross=cross_seed.confirm_v3(vid,source,on_scene=publish_scene,parallel=sim_token is not None,
                            evaluate_scenes=evaluate_scenes,
                            on_replace=lambda number,seed:cross_seed.refresh_slot(workspace,number,scene_prober_factory))
                    else:
                        cross=cross_seed.confirm(vid,source,on_scene=publish_scene if full_visible else None,
                                                 evaluate_scenes=evaluate_scenes if full_visible else None)
            except Exception as exc:
                traceback.print_exc()
                error=type(exc).__name__+': '+str(exc)
                cross=dict(state='unverified',version_id=vid,runs=([dict(outcome='env_error',status='exception',trace=[],error=error,
                    eval='unavailable',eval_reason=error,eval_advice='Inspect the scene files.',reason='Scene verification unavailable.') for _ in (2,3)] if v3 else []),
                    env_errors=[dict(error=error)],redraws=0,extra=2,passed=0,failed=0,seconds=0)
            from .dev_agent_cross_seed import first_success_record
            if full_visible:
                own_eval=dict(value.get('eval') or {})
                workspace.publish(f'versions/{vid}/scenes/scene-1/eval.json',own_eval)
                frames=list(own_eval.get('evidence_frames',[]))
                for run in cross.get('runs',[]):frames.extend(run.get('evidence_frames',[]))
                if frames:
                    value['eval']=dict(own_eval,evidence_frames=frames)
                    workspace.publish(f'versions/{vid}/eval.json',value['eval'])
            marker=workspace.private/'first-success.json'
            if not marker.exists() and (not v3 or success is True and cross.get('state')=='solved'):
                # The run counts as solved from here on, whatever the extra scenes say. Stored once, with the attention used so far.
                record=first_success_record(vid,ledger.snapshot(),time.time())
                atomic_write(workspace.private,'first-success.json',encode(record));first_success(record)
            from .dev_agent_cross_seed import public_summary,scenes_document,scene_message
            if full_visible:
                if v3 and success is not True:
                    from .dev_agent_cross_seed import failure_detail
                    trace_path=workspace.canonical/'executions'/response['execution_id']/'trace.json'
                    trace=json.loads(trace_path.read_bytes()) if trace_path.exists() else []
                    diagnose_path=trace_path.with_name('diagnose.json')
                    try:own_diagnose=json.loads(diagnose_path.read_bytes()) if diagnose_path.exists() else None
                    except ValueError as exc:
                        own_diagnose=None;traceback.print_exc()
                    step,operation,code,sentence,detail=failure_detail(own_diagnose,trace,value['outcome']['status'])
                    if success is None:
                        from .dev_agent_cross_seed import public_error
                        sentence='Scene verification unavailable: '+public_error(completion_failures.get(vid,'native result unavailable'))+'.'
                    cross['own_failure']=dict(failed_step=step,operation=operation,reason_code=code,reason=sentence,detail=detail)
                scenes=cross.get('scenes') or scenes_document(cross,value.get('eval') or {},response.get('execution_id'),
                    own_native='passed' if success is True else 'unverified' if success is None else 'failed',v3=v3)
                cross['scenes']=scenes
                value['scenes']=scenes
                value['scenes_verdict']=scenes['verdict']
                row['scenes_verdict']=scenes['verdict']
                if v3:row.update(scenes_passed=scenes['scenes_passed'],scenes_total=3)
                if (v3 and scenes['verdict']!='passed') or scenes['verdict']=='failed':row['policy_verdict']='failed'
                workspace.publish('versions/'+vid+'/scenes.json',scenes)
                value['message']=scene_message(scenes,v3=v3)
                workspace.publish('versions/'+vid+'/continue.json',dict(message=value['message']))
            elif cross['state']=='failed':
                failures=[r for r in cross['runs'] if r['outcome']=='fail']
                value['message']=f'Your code solved the task here but did not work on {len(failures)} of 2 other scenes, so the run goes on.\n'+ '\n'.join(
                    f"- Other scene {i}: {r['reason']}, at step {r.get('failed_step') or '?'} ({r.get('operation') or 'unknown'})." for i,r in enumerate(failures,1))
                workspace.publish('versions/'+vid+'/continue.json',dict(message=value['message']))
            # The page reads the tier marks from the private row; the Dev-visible summary never names a tier.
            row['cross_seed']=dict(public_summary(cross),pending_seed_drawn=cross.get('pending_seed_drawn',False),tiers_unknown=cross.get('tiers_unknown',False))
            workspace.publish('versions/'+vid+'/cross_seed.json',public_summary(cross))
            if v3:success=scenes['scenes_passed']==3
            elif cross['state']=='failed':success=False
            if not receipt.exists():atomic_write(workspace.private,'cross-seed/'+vid+'.json',encode(cross))
            tier_marks(cross_seed_marks())
        atomic_write(workspace.private,'versions/'+vid+'.json',encode(row))
        # Standard eval-vs-native-success v1: of Eval's passes, how many the simulator also scored (own seed).
        from .dev_native_criteria import precision_for
        # Precision and disagreement compare scene 1's native outcome with scene 1's Eval.
        try:
            value_p=precision_for(workspace.private)
            atomic_write(workspace.private,'eval-native-precision.json',encode(value_p));eval_precision(value_p)
        except Exception:traceback.print_exc()
        if cross is not None:
            # The best k of 3 so far, so the page can say "Solved · best k/3 scenes" while the run goes on.
            from .dev_agent_cross_seed import best_scene
            best=best_scene(json.loads(p.read_bytes()) for p in (workspace.private/'versions').glob('v*.json'))
            if best:scene_best(best)
        if exporter:exporter.capture(response,row,executor)
        else:version_record(row)
        if success:
            stop='native_success';broker.stop_reason='run_complete'
            session.cancel('run_complete')
        elif not paper and disagreement_streak(json.loads(p.read_bytes()) for p in (workspace.private/'versions').glob('v*.json'))>=DISAGREEMENT_LIMIT:
            stop='eval_native_disagreement';broker.stop_reason='eval_native_disagreement'
            session.cancel('eval_native_disagreement')
        elif value.get('eval',{}).get('passed') is True and cross is None:
            value['message']=CONTINUE_MESSAGE
            workspace.publish('versions/'+vid+'/continue.json',dict(message=CONTINUE_MESSAGE))
        if memory and memory_visible and stop is None and not getattr(memory,'validation',None):
            previous=(workspace.private/'sources'/(response['request_id']+'.py')).read_text()
            try:value['memory_message']=memory.open(int(vid[1:])+1,previous,**({'deliver_notes':False} if exporter else {}))
            except Exception as exc:
                memory_error(int(vid[1:])+1,exc,'open')
    def settled(response):
        nonlocal stop
        if getattr(ledger,'wall_unlimited',False) and response.get('status')=='completed' and (
                response['op']=='ask_help' or (response['op'] in ('submit','run') and response.get('execution_dispatched') is not False)):
            ledger.mark_progress()
        # The execution receipt is settled and recording hashes are final here.
        if response['op'] in ('submit','run') and response.get('execution_id'):
            episode=getattr(executor,'episode',None)
            directory=workspace.private/'executions'/response['execution_id']
            if episode and Path(episode).parent==directory:
                import logging
                log=logging.getLogger(__name__).warning
                try:
                    from . import replay_trim
                    replay_trim.build_safe(episode,log)
                except Exception as exc:log('replay_trim failed: %s',exc)
        if exporter:
            # Export is a per-version step (r6 policy): a failure is recorded on the
            # cell and in the result, never a fatal stop; import simply refuses it.
            try:
                record=exporter.settle(response,memory if memory_visible else None)
                if record is not None:
                    from .dev_agent_memory import stage_provisional
                    stage_provisional(exporter.store,exporter.key,record['version'],
                                      exporter.root/f"v{record['version']}",workspace,ledger)
            except Exception as exc:export_errors.append(dict(request_id=response['request_id'],error=type(exc).__name__+': '+str(exc)))
        if exporter and response['op']=='submit' and memory and memory_visible and stop is None and not getattr(memory,'validation',None):
            vid=response['version_id']
            previous=(workspace.private/'sources'/(response['request_id']+'.py')).read_text()
            try:response['result']['memory_message']=memory.open(int(vid[1:])+1,previous)
            except Exception as exc:
                # Memory is advice; an unavailable service delivers no notes for vN+1.
                memory_error(int(vid[1:])+1,exc,'open')
        if response['status']=='completed':
            event=dict(event_id=len(events)+1,request_id=response['request_id'],op=response['op'],
                       response='rpc/responses/'+response['request_id']+'.json')
            if response.get('result',{}).get('message'):event['message']=response['result']['message']
            for key in ('eval','help','memory_message'):
                if key in response.get('result',{}):event[key]=response['result'][key]
            frames=response.get('result',{}).get('eval',{}).get('evidence_frames',[])
            if frames:
                event['evidence_frame_paths']=[row['frame'] for row in frames if row.get('exists')]
            if response['op']=='ask_help':event['help']=response.get('result')
            events.append(event);workspace.publish('events/evt%06d.json'%len(events),event);save()
        snap=ledger.snapshot()
        if any(snap['remaining'][k] is not None and snap['remaining'][k]<=0 for k in ('formal_versions','moving_executions')):
            broker.stop_reason=broker.stop_reason or 'budget_exhausted'
        progress(snap)
    def scenes_start(response):
        # Item 12 (owner 11-25): scenes 2 and 3 of this submission start now when slots are free (never twice:
        # a restart with a sealed receipt reuses it, and prestart refuses a version it already started).
        vid=response.get('version_id')
        if not vid or (workspace.private/'cross-seed'/f'{vid}.json').exists():return
        source=(workspace.private/'sources'/(response['request_id']+'.py')).read_bytes()
        cross_seed.prestart(vid,source)
    try:
        broker=Broker(workspace,executor=executor,prober=prober,evaluator=evaluator or FakeEvaluator(),
            agent_mode=True,helper=helper,budget=LedgerBudget(ledger),quota=quota,on_cut=cut,on_version=version,
            on_execution=execution,on_settled=settled,quiesce=session.quiesce,memory=memory if memory_visible else None,
            before_step=before_step,agent_policy_version=agent_policy_version,validation=validation,sim_token=sim_token,
            prespawn=prespawn,cross_seed=cross_seed,scene_prober_factory=scene_prober_factory,
            scene_executor_factory=scene_executor_factory,on_scenes_start=scenes_start if cross_seed and cross_seed.v3 and sim_token is not None else None)
        broker.paper_stops=paper
        if eval_gt and evaluator is not None:evaluator.simulator_result=lambda execution:successful.get(execution.get('version_id'))
        broker.rejection_streak=saved_streak  # the same-rejection count survives pause/resume
        def stalled():
            if paper:return False  # 11-30: the paper has no no-progress stop
            snap=ledger.snapshot()
            return 'no_progress_seconds' in snap and snap['idle_seconds']>=snap['no_progress_seconds'] and broker.active is None
        watching=None
        if getattr(ledger,'wall_unlimited',False):
            import threading
            watching=threading.Event()
            def watchdog():
                # A model turn can be silent for a long time; the no-progress stop must not wait for its next event.
                while not watching.wait(NO_PROGRESS_POLL):
                    try:
                        if broker.stop_reason is None and stalled():
                            broker.stop_reason='no_progress';session.cancel('no_progress')
                    except Exception:traceback.print_exc()
            threading.Thread(target=watchdog,daemon=True,name='no-progress-watchdog').start()
        if validation:
            from .memory_agent_validation import seal_controller
            seal_controller(memory,helper,broker,advisor_client_constructed=advisor_client_constructed)
        unknown=ledger.recover()
        if broker.quarantined or unknown:raise ValueError('unresolved_agent_work')
        if cross_seed and cross_seed.v3 and not session.thread_id and not (fresh_session and broker.histories['versions']):
            cross_seed.bootstrap_scenes(workspace,own_config or getattr(prober,'config',{}),prober,scene_prober_factory)
        for path in (workspace.private/'versions').glob('*.json'):
            saved_row=json.loads(path.read_bytes())
            if (saved_row.get('scenes_passed')==3 if cross_seed and cross_seed.v3 else
                    saved_row.get('native_success') is True and (saved_row.get('cross_seed') or {}).get('state')!='failed'):
                return dict(state='completed',reason='native_success',resources=ledger.snapshot())
        ledger.resume()
        broker.resume_pending_eval()
        while broker.active is not None:
            if control()=='cancel':broker.stop_reason='operator_cancel';broker.closing.set()
            time.sleep(.02)
        if broker.stop_reason=='operator_paused':stop='operator_paused'
        initial_help=helper.initial() if helper and hasattr(helper,'initial') else None
        if fresh_session and thread_versions is None:thread_versions=accepted_versions(broker)
        if fresh_session and session.thread_id and accepted_versions(broker)>thread_versions:
            # Paused after a version was accepted but before the boundary: the boundary happens now, not a turn later.
            session.new_thread();thread_versions=accepted_versions(broker);save()
        if fresh_session and not session.thread_id and accepted_versions(broker):
            # Paused between a version boundary and the new thread's first turn: start that new thread now.
            from .dev_agent_fresh_session import fresh_prompt
            prompt=fresh_prompt(bootstrap(workspace,ledger,policy),workspace,broker.histories['versions'][-1],accepted_versions(broker))
        else:prompt=bootstrap(workspace,ledger,policy) if not session.thread_id else continuation()
        if validation:prompt+='\nContinue from origin/policy.py and origin/public-feedback.json; work/main.py contains the failed origin policy.'
        if memory and memory_visible:
            try:prompt+='\n'+memory.start()
            except Exception as exc:
                number=getattr(memory,'number',None) or 1
                row=memory_error(number,exc,'start')
                if validation:
                    return dict(state='invalid_generation',reason='memory_start_failed',error=row['error'],
                        memory_errors=memory_errors,resources=ledger.snapshot())
                if agent_policy_version=='agent-policy-v1':raise
                from .dev_agent_view import clean
                prompt+='\nMemory error: '+clean(row)['error']+'. Continuing without Memory for this version.'
                if not isinstance(exc,PermissionError) and hasattr(memory,'clear'):
                    memory.clear(number,getattr(memory,'previous',None) or getattr(memory,'initial_source',''))
        if session.thread_id or (fresh_session and broker.histories['versions']):
            prompt+=' Unseen events: '+json.dumps(events[delivered:],sort_keys=True)+'. Budgets left: '+json.dumps(ledger.snapshot()['remaining'],sort_keys=True)
            delivered=len(events);save()
        if initial_help:prompt+='\nPre-task demo: '+json.dumps(initial_help,ensure_ascii=False)
        # 11-29 (owner, "You or the agent, anytime"): the person may write at any moment (dev_agent_steer). Between
        # turns a queued message opens the next prompt; during a turn it rides on Dev's next devtool response (broker);
        # "Interrupt now" ends a turn that has nothing in the simulator, and the next turn starts with the message.
        steering=agent_policy_version=='agent-policy-v2' and policy=='shared_help'
        if steering:from . import dev_agent_steer as steer
        def with_messages(text):
            if not steering:return text
            rows=steer.take(workspace.private,'turn:t%06d'%(session.turn+1))
            return (steer.for_dev(rows)+'\n\n'+text) if rows else text
        while stop is None:
            command=control()
            if command in ('pause','cancel'):
                stop='operator_paused' if command=='pause' else 'operator_cancel';break
            snap=ledger.snapshot()
            if snap['wall_remaining']<=0 or (external_deadline is not None and time.time()>=external_deadline):stop='wall_stop';break
            if broker.stop_reason=='no_progress' or stalled():stop='no_progress';break
            if any(snap['remaining'][k] is not None and snap['remaining'][k]<=0 for k in ('formal_versions','moving_executions')):
                stop='budget_exhausted';break
            if quota:quota.check('before_resume' if session.thread_id else 'before_turn')
            if token_caps is not None:
                capped=token_caps.check(accepted_versions(broker));save()
                if capped:stop=capped;break
            jid='turn:t%06d'%(session.turn+1)
            ledger.reserve(jid,'model_turn',{'model_turns':1});ledger.claim(jid)
            before=len(broker.records);last_sample=last_cap=last_steer=time.monotonic();failure=None;progress_before=moved(snap);boundary=False;interrupted=False
            prompt=with_messages(prompt)
            try:
                stream=session.resume(session.thread_id,prompt) if session.thread_id else session.start(prompt)
                for event in stream:
                    if event and quota:quota.event(event,session=True,count=getattr(session,'provider',None) is None)
                    if event and token_caps is not None:token_caps.event(event)
                    command=control()
                    if command in ('cancel','pause'):
                        broker.stop_reason='operator_cancel' if command=='cancel' else 'operator_paused'
                        if command=='cancel':broker.closing.set()
                        if broker.active is None or command=='cancel':
                            stop=broker.stop_reason;session.cancel(stop)
                    if quota and time.monotonic()-last_sample>=quota_interval:
                        try:quota.check('during_turn')
                        except Exception as exc:
                            broker.stop_reason=quota_stop_reason(exc)
                        last_sample=time.monotonic()
                    if token_caps is not None and broker.stop_reason is None and time.monotonic()-last_cap>=quota_interval:
                        broker.stop_reason=token_caps.check(accepted_versions(broker));last_cap=time.monotonic()
                    if ledger.snapshot()['wall_remaining']<=0 or (external_deadline is not None and time.time()>=external_deadline):
                        broker.stop_reason='wall_stop';broker.closing.set()
                    if broker.stop_reason is None and stalled():broker.stop_reason='no_progress'
                    broker.poll()
                    if stop is None and broker.stop_reason and broker.active is None:
                        stop=broker.stop_reason;session.cancel(stop)
                    if broker.quarantined and broker.active is None and stop is None:
                        stop='fatal_error';session.cancel(stop)
                    if (fresh_session and not boundary and stop is None and broker.stop_reason is None and broker.active is None
                            and accepted_versions(broker)>(thread_versions or 0)):
                        # item 10 fix (staging devexp-181758cc: v1-v3 all in ONE turn, so no new thread ever started):
                        # once an accepted submit is fully handled (response, Eval and help recorded, nothing running),
                        # end this turn; the version boundary below then starts the new thread.
                        boundary=True;session.cancel('version_boundary')
                    if (steering and not boundary and not interrupted and stop is None and broker.stop_reason is None
                            and broker.active is None and time.monotonic()-last_steer>=.25):
                        # Never while a practice, submission or Eval runs: that request finishes and its response
                        # carries the message instead (the interrupt then stays queued for nothing and is delivered there).
                        last_steer=time.monotonic()
                        if steer.interrupt_requested(workspace.private):
                            interrupted=True;session.cancel('person_interrupt')
            except Exception as exc:
                failure=str(exc)
            finally:
                # A turn may finish while an accepted request is still running.
                while broker.active is not None:
                    if control()=='cancel':broker.closing.set()
                    time.sleep(.02)
                ledger.settle(jid,dict(error=failure),usage=session.usage if isinstance(session.usage,dict) else None)
            if stop is None and broker.stop_reason=='no_progress':stop='no_progress'
            if boundary or interrupted:failure=None  # ended by the harness (version boundary) or the person, not a Dev failure
            session_failures=session_failures+1 if failure and stop is None else 0
            if stop:break
            if broker.quarantined or session_failures>=SESSION_FAILURE_LIMIT:stop='fatal_error';break
            # A turn whose only requests were unchanged_source rejections made no progress.
            new=list(broker.records.values())[before:]
            # A turn the person interrupted is theirs, not Dev idling: it counts toward neither idle nor quiet turns.
            idle=idle if interrupted else idle+1 if all(r['response'].get('error')=='unchanged_source' for r in new) else 0
            save()
            if idle>=3 and not paper:stop='agent_idle';break
            if moved(ledger.snapshot())!=progress_before:quiet_turns=0;broker.rejection_streak=None
            elif not interrupted:quiet_turns+=1
            save()
            if quiet_turns>=QUIET_TURN_LIMIT and not paper:stop='no_progress_turns';break
            if token_caps is not None:
                capped=token_caps.check(accepted_versions(broker));save()
                if capped:stop=capped;break
            unseen=events[delivered:];delivered=len(events)
            prompt=('No formal submission yet; ' if not broker.histories['versions'] else '')+'Continue the task. History files are authoritative. '
            if fresh_session and accepted_versions(broker)>(thread_versions or 0):
                # item 10: a new accepted version ends this Dev thread; the next turn starts a fresh one with the brief,
                # notes.md and the harness summary of that version. Counters live outside the thread and carry over.
                from .dev_agent_fresh_session import fresh_prompt
                session.new_thread();thread_versions=accepted_versions(broker)
                prompt=fresh_prompt(bootstrap(workspace,ledger,policy),workspace,broker.histories['versions'][-1],thread_versions)+'\n'
                failure=None
            if failure:prompt='The previous turn ended with an error: '+failure[:300]+'. '+prompt
            if interrupted:prompt='The person watching interrupted your previous turn to tell you something (their message is above). '+prompt
            prompt+='Unseen events: '+json.dumps(unseen,sort_keys=True)+'. Budgets left: '+json.dumps(ledger.snapshot()['remaining'],sort_keys=True)
            if memory and memory_visible:prompt+='\n'+memory.message
            workspace.publish('events/resume-t%06d.json'%(session.turn+1),dict(message=prompt));save()
        if watching:watching.set()
        if steering and stop!='operator_paused':steer.close(workspace.private)  # a paused run takes messages for its resume
        finish_v2(stop)
        if stop=='operator_paused':ledger.pause()
        extra_fields={}
        marker=workspace.private/'first-success.json'
        if marker.exists():
            from .dev_agent_cross_seed import best_scene
            extra_fields['first_success']=json.loads(marker.read_bytes())
            best=best_scene(json.loads(p.read_bytes()) for p in (workspace.private/'versions').glob('v*.json'))
            if best:extra_fields['best_scene']=best
            extra_fields.update(cross_seed_marks())
        elif cross_seed and cross_seed.v3:
            from .dev_agent_cross_seed import best_scene
            best=best_scene(json.loads(p.read_bytes()) for p in (workspace.private/'versions').glob('v*.json'))
            if best:extra_fields['best_scene']=best
        result=dict(state='completed' if stop=='native_success' else 'planned' if stop=='operator_paused' else 'cancelled' if stop=='operator_cancel' else 'needs_review' if stop in ('fatal_error','quota_unavailable','quota_unreadable_after_probe') else 'failed',
                    reason=stop,resources=ledger.snapshot(),**extra_fields)
        if stop=='no_progress':result['stop_detail']=NO_PROGRESS_MESSAGE
        if stop=='repeated_rejection' and broker.repeated_rejection:
            r=broker.repeated_rejection
            result['stop_detail']=('Stopped automatically: the same rejection came back on %d consecutive requests (%s).'
                %(r['count'],public_rejection(r)))
        if stop in ('tokens_before_first_version','tokens_without_version','token_total_cap','dollar_cap') and token_caps is not None:
            result['stop_detail']=token_caps.detail(stop)
        if stop=='no_progress_turns':
            last=next((rec['response'] for rec in reversed(list(broker.records.values())) if rec['response'].get('status')=='rejected'),None)
            result['stop_detail']=QUIET_TURNS_MESSAGE+(' Last rejection: %s.'%public_rejection(last) if last else '')
        if export_errors:result['export_errors']=export_errors
        if memory_errors:result['memory_errors']=memory_errors
        if stop=='fatal_error':
            # Surface the cause; a bare reason hid a probe timeout (10-28).
            cause=fatal_cause(broker,session_failures)
            if cause not in FATAL_CAUSES:raise AssertionError('fatal stop without an allowed cause')
            f=broker.failure or {}
            result['fatal_cause']=cause
            result['error']=(cause+': %s %s %s (%s)'%(f.get('op'),f.get('request_id'),f.get('error'),f.get('detail')) if broker.quarantined
                             else cause+': '+str(failure))
        return result
    except Exception as exc:
        if agent_policy_version!='agent-policy-v2':raise
        stop=(quota_stop_reason(exc) if 'quota' in str(exc) else
              'wall_stop' if str(exc)=='wall_stop' else 'fatal_error')
        finish_v2(stop)
        return dict(state='failed' if stop in ('quota_stop','wall_stop') else 'needs_review',
                    reason=stop,error=str(exc),resources=ledger.snapshot(),
                    **(dict(fatal_cause='ledger_invariant' if 'ledger' in str(exc) else 'broker_invariant') if stop=='fatal_error' else {}))
    finally:
        session.cancel('controller_exit')
        if broker:broker.close()
        if agent_policy_version=='agent-policy-v1' and stop!='operator_paused' and helper and hasattr(helper,'finish'):
            helper.finish()
            if broker:broker._regenerate_history()


def helper_config(config, manifest, cell, agent_policy_version):
    """What the help policy reads. The human wait is a per-run choice, so it lives in the selection, not the cell config."""
    if agent_policy_version!='agent-policy-v2':return config
    result=dict(config,initial_source=manifest['initial_sources'][cell['task_id']]['source'])
    seconds=manifest.get('selection',{}).get('human_reply_seconds')
    if seconds:result['human_reply_seconds']=seconds
    if manifest.get('selection',{}).get('help_mode')=='human_only':result['help_mode']='human_only'
    return result


def advisor_client(client, config, provider=None):
    if provider is not None:
        from .dev_agent_byok_client import ByokChatClient
        return ByokChatClient(provider)
    # Agent runs may use any agent Advisor model; the one-call client stays locked.
    if client is None and config.get('model_source')=='codex':
        from .codex_client import CodexClient
        from .dev_agent_config import ADVISOR_MODELS
        return CodexClient(timeout_seconds=90, models=ADVISOR_MODELS)
    from .dev_v2_loop import proxy_client
    return proxy_client(client,config)


def end_line(key, result):
    """The scheduler.log line: reason, the fatal cause and the verbatim error."""
    return 'agent cell %s ended: state=%s reason=%s%s%s'%(key,result['state'],result['reason'],
        ' fatal_cause='+result['fatal_cause'] if result.get('fatal_cause') else '',
        ' error='+result['error'] if result.get('error') else '')


def moved(snap):
    """Executions dispatched and versions accepted so far; a turn that changes neither made no progress."""
    return tuple(snap['used'].get(k,0) for k in ('moving_executions','formal_versions'))


def public_rejection(response):
    """A rejection's code and message for the run page: paths and reserved words replaced, as the Dev sees them."""
    from .dev_agent_diagnostics import redact_text
    from .dev_help import withhold_words
    text=str(response.get('error'))
    if response.get('validation_error'):text+=': '+str(response['validation_error'])
    return withhold_words(redact_text(text)).strip()[:300]


def continuation():
    return 'Continue from the authoritative history files and work/notes.md. Inspect the latest results and budgets with devtool status.'


def provider_for_run(manifest, *, role='dev', allow_private_hosts=(), public_gateway_mode=False):
    import secrets
    from types import SimpleNamespace
    from .dev_agent_config import text_only,dev_vision_enabled
    from .dev_agent_key_vault import run_key,run_role
    from .dev_agent_provider import resolve_provider,ProviderError
    desc=manifest.get('agent_provider',{}).get('roles',{}).get(role)
    bound=run_role(role)
    if desc is None:return None
    if bound and any(bound.get(k)!=desc.get(k) for k in ('credential','provider','model','base_url_host')):
        raise ProviderError('provider_mismatch','Run provider differs from manifest for role '+role)
    if desc['credential']=='lab' and desc['provider']=='openai':return None
    spec=resolve_provider(desc['provider'],bound.get('base_url'),allow_custom=True,
                          allow_private_hosts=allow_private_hosts,public_gateway_mode=public_gateway_mode)
    return SimpleNamespace(spec=spec,secret=run_key(desc['credential']),model=desc['model'],vision=dev_vision_enabled(desc) if role=='dev' else not text_only(desc),
                           token=secrets.token_urlsafe(32),token_env='ATTENTION_BYOK_BRIDGE_TOKEN')


def providers_for_run(manifest, **options):
    return {role:provider_for_run(manifest,role=role,**options) for role in ('dev','eval','advisor')}



def workspace_config_for(manifest,cell,config):
    """The config Workspace.prepare/bind_config receive; one builder for a fresh start and a resume."""
    from .dev_agent_config import dev_vision_enabled
    workspace_config=dict(config,dev_vision_enabled=dev_vision_enabled(manifest))
    if config.get('embodiment')=='franka':
        workspace_config=dict(workspace_config,help_budget=manifest['selection']['help_budget'],
            help_mode=manifest['selection'].get('help_mode','ai'),
            agent_policy_parameters=manifest['policies'][cell['policy_id']])
    return dict(workspace_config,agent_policy_id=cell['policy_id']) if config.get('agent_policy_version')=='agent-policy-v2' else workspace_config

def open_workspace(workspace,manifest,cell,config,*,success_condition,run_budget,wall_unlimited,scenes):
    """One path for a fresh start and a resume. A resume (task.json present, e.g. after a pause) skips prepare,
    but the embodiment/fixture config is bound exactly as on a fresh start; without it a resumed Franka run fell
    back to the OpenArm validator and every run/submit was invalid_policy (devexp-8414588d…, 11-24)."""
    workspace_config=workspace_config_for(manifest,cell,config)
    if (workspace.canonical/'task.json').exists():
        workspace.bind_config(workspace_config);return workspace
    workspace.prepare(dict(task_id=cell['task_id'],task_prompt=config['task_prompt']),
        workspace_config,success_condition=success_condition,
        budget=manifest.get('agent_limits'),run_budget=run_budget,wall_unlimited=wall_unlimited,scenes=scenes)
    atomic_write(workspace.ws,'work/main.py',manifest['initial_sources'][cell['task_id']]['source'].encode())
    return workspace

def run_agent_cell(store, exp, manifest, key, through_version=None, owner=None, *, client=None, runner_factory=None, outer_deadline_epoch=None, validation=None, allow_private_hosts=(), public_gateway_mode=False, sim_lock=None,sim_slots=5,sim_per_run=2):
    """sim_lock is Remote time-share only: the host's lock file. The run then has no time limit, stops after
    NO_PROGRESS_SECONDS without progress, and each execution waits its turn for the robot. None keeps the local behaviour."""
    if sim_lock is not None and validation is not None:raise ValueError('time-share is for Remote runs only')
    from .dev_agent_isolation import verify_runtime,codex_identity,IsolationUnavailable
    from .dev_agent_adapters import Executor,Prober
    from openarm365_dev_v2.dev_config import SIM_PYTHON
    cell=store.cell(key);root=Path(exp['artifact_dir'])/'cells'/key
    config=manifest['configs'][f"{cell['task_id']}:{cell['seed']}"]
    from .dev_agent_config import context_profile
    profile=context_profile(config,manifest)
    store.update_cell(key,state='running',owner=owner,artifact_dir=str(root),dev_mode='agent')
    ledger=None;setup_id=None
    try:
        if bool(manifest.get('validation_experiment'))!=bool(validation):raise ValueError('agent validation runtime binding required')
        if validation:
            from .memory_agent_validation import validate_manifest
            validate_manifest(manifest)
        if manifest.get('agent_policy_version')=='agent-policy-v2':
            from .dev_agent_policy_freeze import validate
            validate(manifest)
            if cell.get('agent_policy_version')!='agent-policy-v2':raise ValueError('agent_policy_cell_version_mismatch')
        ledger=AgentLedger(store.path,key,help_limit=manifest['selection']['help_budget'],validation=validation is not None,budget=manifest.get('agent_limits'),run_budget=manifest.get('agent_budget'),wall_unlimited=sim_lock is not None)
        ledger.resume()
        import uuid
        setup_id='setup:'+uuid.uuid4().hex
        ledger.reserve(setup_id,'setup',{});ledger.claim(setup_id)
        workspace=Workspace(root/'agent')
        # 11-30 (owner): raw recording frames of finished executions are deleted while the run goes (dev_capabilities
        # live_frame_cleanup); before, a running run reached 15-27 GB until its end.
        sweep_stop=None
        from .dev_capability_switches import enabled as cap_enabled
        if cap_enabled(manifest['configs'][f"{cell['task_id']}:{cell['seed']}"],'live_frame_cleanup'):
            import threading
            from .frame_cleanup import sweeper
            sweep_stop=threading.Event()
            threading.Thread(target=sweeper,args=(root,sweep_stop),daemon=True,name='recording-sweep').start()
        condition=manifest.get('success_conditions',{}).get(f"{cell['task_id']}:{cell['seed']}")
        # Dev also reads the public rule (10-29 step 6); earlier manifests kept it Eval-only.
        dev_condition=condition if manifest.get('success_condition_dev_visible') else None
        from .dev_agent_config import dev_vision_enabled
        open_workspace(workspace,manifest,cell,config,success_condition=dev_condition,run_budget=ledger.limits,
            wall_unlimited=sim_lock is not None,scenes=scenes_for(manifest,validation))
        if manifest.get('fork'):
            from .dev_fork import publish_history
            publish_history(workspace,manifest)
        if validation:
            from .memory_agent_validation import seed
            seed(workspace,validation['current'])
        # The planner uses dynamically bound loopback sockets. Bind a synthetic
        # socket for preflight; nothing contacts a deployed planner or UI.
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen()
            verify_runtime(workspace.ws,workspace.private,planner_port=listener.getsockname()[1])
        identity=codex_identity();identity_path=workspace.private/'codex-identity.json'
        if identity_path.exists() and json.loads(identity_path.read_bytes())!=identity:raise IsolationUnavailable('runtime_identity_changed')
        atomic_write(workspace.private,'codex-identity.json',encode(identity))
        ledger.settle(setup_id,dict(status='prepared'));setup_id=None
        # 11-25 (owner): the per-run cap is in tokens for every provider (TokenCaps); the weekly-quota stop stays here.
        quota=QuotaMonitor(workspace.private,ledger,stop_percent=manifest['quota_stop_percent'],probe=probe_weekly_quota,run_cap_points=None)
        providers=providers_for_run(manifest,allow_private_hosts=allow_private_hosts,public_gateway_mode=public_gateway_mode)
        if all(providers[r] is not None for r in ('dev','eval','advisor')):quota=None
        provider_options={'provider':providers['dev']} if 'agent_provider' in manifest else {}
        session=CodexAgentSession(workspace.ws,workspace.private,model=manifest['dev_model'],reasoning_effort=manifest['dev_reasoning_effort'],
            **(dict(dev_context_profile=profile,record_context_profile=True) if config.get('agent_policy_version')=='agent-policy-v2' else {}),**provider_options)
        last_disk_check=None
        def control():
            nonlocal last_disk_check
            now=time.monotonic()
            if last_disk_check is None or now-last_disk_check>=DISK_CHECK_INTERVAL:
                from .dev_disk import pause_if_low
                last_disk_check=now
                pause_if_low(store,exp['experiment_id'])
            with store.tx() as db:current=store.get(db,'experiments',exp['experiment_id'])
            return 'cancel' if current['cancelled'] else 'pause' if current.get('pause_requested_at') else None
        def before_step(kind):
            from .dev_disk import pause_if_low
            return not pause_if_low(store,exp['experiment_id'])
        from .dev_agent_eval import Evaluator
        from .dev_agent_attention import Helper
        from .dev_agent_memory import Memory
        from .dev_agent_export import Exporter
        memory=Memory(store,key,workspace,config,manifest['initial_sources'][cell['task_id']]['source'],
            default=manifest['memory'],help_pricing=manifest.get('help_pricing'),validation=validation)
        exporter=Exporter(store,key,workspace,config,ledger)
        agent_policy_version=config.get('agent_policy_version','agent-policy-v1')
        advisor=None if validation else advisor_client(client,config,**({'provider':providers['advisor']} if providers['advisor'] else {}))
        helper=None if validation else Helper(workspace,ledger,policy=cell['policy_id'],parameters=manifest['policies'][cell['policy_id']],
            config=helper_config(config,manifest,cell,agent_policy_version),
            client=advisor,demo=manifest['demos'][cell['task_id']],quota=quota if providers['advisor'] is None else None,memory=memory,agent_policy_version=agent_policy_version)
        # Standard eval-vs-native-success v2 (owner 11-29): Eval sees no more than Dev. No per-seed simulator criteria
        # (native_criteria) and no success condition Dev cannot read; the public one is the same file Dev reads.
        from .dev_capability_switches import enabled as capability_on
        from .franka365.success_rules import EVAL_RULE as PUBLIC_RULE, rule as public_rule
        # 11-30 (owner): a run with a public success rule gives Eval that rule (task.json success_rule) to judge by.
        public_rule_text=PUBLIC_RULE if capability_on(config,'public_success_rule') and public_rule(cell['task_id']) else ''
        if capability_on(config,'eval_simulator_result'):public_rule_text+=SIMULATOR_RESULT_RULE  # appended last: it overrides
        evaluator=Evaluator(workspace,model=manifest['eval_model'],quota=quota if providers['eval'] is None else None,success_condition=dev_condition,
            **({'provider':providers['eval']} if providers['eval'] else {}),
            redact=dev_condition is None,
            prompt=manifest['eval_agent_prompt']+(manifest['eval_success_rule'] if dev_condition else '')+UNCONFIRMED_RULE+public_rule_text
                +(SCENE_SCOPE_RULE if manifest.get('cross_seed') and not validation else ''))  # scene 1 is the own scene
        execution_options={}
        if validation:
            execution_options=dict(validation_arm=validation['arm_record'],agent_configuration=dict(
                dev_model=session.model,dev_reasoning_effort=session.reasoning_effort,
                eval_model=evaluator.model,agent_policy_version=agent_policy_version))
        from .dev_agent_prespawn import prespawn_allowed
        prespawn=prespawn_allowed(sim_lock=sim_lock,public_gateway_mode=public_gateway_mode,validation=validation)
        sim_token=None;planners=None
        if sim_lock is not None:
            from .sim_timeshare import SimToken
            from .planner_slots import PlannerSlots, queue_path
            # 11-24: one host-wide cap on cuRobo planners (probe owners and executions), next to the simulator lock.
            planners=PlannerSlots(queue_path(sim_lock),label=exp['experiment_id'])
            sim_token=SimToken(sim_lock,label=exp['experiment_id'],slots=sim_slots,per_run=sim_per_run,planners=planners)
        cross_seed=None
        scene_evaluator_factory=None
        if manifest.get('cross_seed') and not validation:
            from .dev_agent_cross_seed import Confirm,make_run_one
            cross_seed=Confirm(manifest['cross_seed'],workspace.private/'cross-seed',
                make_run_one(sim_python=SIM_PYTHON,runner_factory=runner_factory,sim_token=sim_token,cancelled=lambda:control()=='cancel',
                             ledger=ledger if manifest['cross_seed'].get('visibility')=='scenes-v3' else None),ledger=ledger)
            def scene_evaluator_factory(seed):
                # Standard v2: the scene's public success condition only when Dev can read success conditions too; never
                # the simulator's per-seed criteria. A missing rule still gets an Eval, without the container instruction.
                scene_condition=(manifest.get('success_conditions',{}).get(f"{cell['task_id']}:{seed}")
                    if manifest.get('success_condition_dev_visible') else None)
                scene_eval=Evaluator(workspace,model=manifest['eval_model'],quota=quota if providers['eval'] is None else None,
                    success_condition=scene_condition,provider=providers['eval'],redact=True,
                    prompt=manifest['eval_agent_prompt']+(manifest['eval_success_rule'] if scene_condition else '')+UNCONFIRMED_RULE+public_rule_text+SCENE_SCOPE_RULE)
                return scene_eval,'container' if scene_condition else 'none'
        scene_prober_factory=(lambda seed:Prober(manifest['cross_seed']['configs'][str(seed)],sim_python=SIM_PYTHON,
            private_dir=workspace.private/'scenes'/str(seed),vision=dev_vision_enabled(manifest),run_seconds=None if sim_lock is not None else ledger.wall_seconds,planner_slots=planners,planner_state_dir=workspace.private)) if cross_seed and cross_seed.v3 else None
        scene_executor_factory=(lambda seed:Executor(manifest['cross_seed']['configs'][str(seed)],sim_python=SIM_PYTHON,
            runner_factory=runner_factory)) if cross_seed and cross_seed.v3 else None
        result=drive(workspace,session,ledger,executor=Executor(config,sim_python=SIM_PYTHON,runner_factory=runner_factory,**execution_options),
            prober=Prober(config,sim_python=SIM_PYTHON,private_dir=workspace.private,vision=dev_vision_enabled(manifest),run_seconds=None if sim_lock is not None else ledger.wall_seconds,planner_slots=planners),sim_token=sim_token,evaluator=evaluator,helper=helper,quota=quota if providers['dev'] is None else None,token_caps=TokenCaps(ledger,**(dict(before_first=None,without_version=None,total=None) if capability_on(config,'paper_stops') else {}),dollar_cap=manifest.get('dollar_cap_usd'),dev_model=manifest['dev_model'],eval_model=manifest.get('eval_model'),private=workspace.private),policy=cell['policy_id'],
            fresh_session=agent_policy_version=='agent-policy-v2' and capability_enabled(config,'fresh_session_per_version'),
            control=control,external_deadline=outer_deadline_epoch,version_record=lambda row:store.version(key,row),
            progress=lambda row:store.update_cell(key,agent_resources=row),memory=memory,exporter=exporter,before_step=before_step,
            agent_policy_version=agent_policy_version,validation=validation is not None,advisor_client_constructed=advisor is not None,
            prespawn=prespawn and (config.get('embodiment')=='franka' or not (cross_seed and cross_seed.v3)),cross_seed=cross_seed,scene_evaluator_factory=scene_evaluator_factory,first_success=lambda rec:store.update_cell(key,first_success=rec),
            scene_best=lambda best:store.update_cell(key,best_scene=best),
            tier_marks=lambda marks:store.update_cell(key,**marks),
            eval_precision=lambda value:store.update_cell(key,eval_native_precision=value),
            scene_prober_factory=scene_prober_factory,scene_executor_factory=scene_executor_factory,own_config=config)
        store.update_cell(key,**{k:v for k,v in result.items() if k!='resources'},agent_resources=result['resources'],owner=None)
        print(end_line(key,result),file=sys.stderr,flush=True)
        return result
    except Exception as exc:
        traceback.print_exc()
        if setup_id and ledger and any(j['id']==setup_id and j['state']=='claimed' for j in ledger.jobs()):
            ledger.settle(setup_id,dict(status='setup_failed',error=str(exc)))
        reason=quota_stop_reason(exc) if 'quota' in str(exc) else 'isolation_unavailable' if isinstance(exc,IsolationUnavailable) else 'fatal_error'
        state='failed' if reason=='quota_stop' else 'needs_review'
        store.update_cell(key,state=state,reason=reason,error=str(exc),owner=None)
        print('agent cell %s ended: state=%s reason=%s error=%s'%(key,state,reason,exc),file=sys.stderr,flush=True)
        return dict(state=state,reason=reason,error=str(exc))
    finally:
        if locals().get('sweep_stop') is not None:sweep_stop.set()
        from .frame_cleanup import schedule
        schedule(root)


def run_agent_experiment(store, exp_id, *, max_cells, client=None, runner_factory=None, allow_private_hosts=(), public_gateway_mode=False, sim_lock=None, sim_slots=5, sim_per_run=2, **unused):
    from .dev_experiment import snapshot,verify_manifest
    from .dev_loop import process_identity,owner_alive
    from .core.dev_store import DevConflict
    exp=snapshot(store,exp_id);manifest=verify_manifest(exp)
    from .dev_disk import require_start,experiment_root
    require_start(experiment_root(exp))
    if max_cells!=1 or len(manifest['cells'])!=1:raise ValueError('agent_single_cell_required')
    owner=process_identity()
    with store.tx() as db:
        current=store.get(db,'experiments',exp_id)
        for raw, in db.execute('SELECT payload FROM v2_experiments'):
            other=json.loads(raw)
            if other.get('owner') and owner_alive(other['owner']):raise DevConflict('live serial experiment owner exists')
        if current['cancelled'] or current['state'] in ('completed','needs_review','paused'):return exp
        current.update(owner=owner,state='running');store.put(db,'experiments',exp_id,current)
    key=manifest['cells'][0]['key']
    try:run_agent_cell(store,exp,manifest,key,owner=owner,client=client,runner_factory=runner_factory,outer_deadline_epoch=unused.get('outer_deadline_epoch'),allow_private_hosts=allow_private_hosts,public_gateway_mode=public_gateway_mode,sim_lock=sim_lock,sim_slots=sim_slots,sim_per_run=sim_per_run)
    finally:
        cell=store.cell(key)
        with store.tx() as db:
            current=store.get(db,'experiments',exp_id)
            current.update(owner=None,state='paused' if cell.get('reason')=='operator_paused' else 'needs_review' if cell['state']=='needs_review' else 'completed',reason=cell.get('reason'))
            if cell.get('reason')=='operator_paused':
                now=time.time();current['paused_at']=now
                from .dev_ledger import experiment_goal
                gid=experiment_goal(current);goal=store.get(db,'goals',gid);goal['paused_at']=now;store.put(db,'goals',gid,goal)
            if current.get('cancelled'):current['state']='cancelled'
            store.put(db,'experiments',exp_id,current)
    return snapshot(store,exp_id)
