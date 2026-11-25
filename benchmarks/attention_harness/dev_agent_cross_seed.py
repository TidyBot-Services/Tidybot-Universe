"""Cross-seed confirmation: publish complete extra-scene evidence after native success."""
import hashlib
import json
from pathlib import Path
import random
import re
import time

EXTRA = 2
REDRAWS = 2
# 11-24: an environment error with no spare seed left the slot unverified for good, so every later version got
# condition_invalid / scene_unverified (18 runs). The slot now stays pending and is re-verified before the next
# version, at most this many times per slot over the run (a deterministic env error cannot loop forever).
REVERIFY_LIMIT = 3
# Passes needed out of 1 + EXTRA scenes (the run's own scene counts) for the run to END. Frozen into each run's
# cross_seed block at creation. 11-20 (user): 3. The first native success on the run's own scene is recorded
# separately (first_success_record) and counts the run as solved; the run goes on until this many scenes pass.
REQUIRED = 3
POOL_SEEDS = range(101, 126)          # development seeds only; held-out 1001+ never enter a pool
POOL_FILE = Path(__file__).resolve().parents[2] / 'openarm365_dev_v2/scene_contracts/cross-seed-pool-20261122b.json'
POOL_SCHEMA = 'attentionbench.cross-seed-pool.v1'
# Written into task.json of runs that really run extra scenes (11-20, user).
SCENES_TEXT = ('This task is checked on this scene and on 2 other scenes with different objects and positions. '
               'After this scene succeeds, the full execution records and Eval reviews for the other scenes appear in '
               'versions/<version_id>/scenes/. Your code must work on all 3 scenes; use sensors to locate targets each time.')
SCENES_V3_TEXT = ("This task is checked on 3 scenes with different objects and positions. Each scene's instruction and reset\n"
                  "observation are in docs/scenes/scene-K/ (K = 1, 2, 3); scene 1 is the default. Practice on any of them with\n"
                  "run --scene K (repeatable). Every submit runs your code on all 3 scenes, each with its own Eval; the task is\n"
                  "solved only when all 3 pass. Use context['instruction'] and sensors to find targets in each scene; never\n"
                  "hard-code one scene.")
ENV_STATUSES = frozenset({'condition_invalid', 'cancelled'})
EXTRA_SECONDS = 1920.

REASON_TEXT = {
    'base_path_rejected': 'The base move was rejected: its path is blocked (part of the robot would come too close to something in the scene).',
    'base_delta_limit': 'The base move was rejected because its requested distance exceeds the allowed limit.',
    'action_delta_limit': 'The robot move was rejected because its requested distance exceeds the allowed limit.',
    'invalid_delta': 'The robot move was rejected because its requested displacement is invalid.',
    'invalid_speed': 'The robot move was rejected because its requested speed is invalid.',
    'action_timing_limit': 'The robot move was rejected because its planned duration exceeds the allowed limit.',
    'goal_joint_margin_below_execution_limit': 'The planned arm position was rejected because a joint is too close to its execution limit.',
    'official_motion_planner_non_success': 'The motion planner could not find a successful path.',
    'trajectory_validation_failed': 'The planned motion was rejected because its trajectory failed validation.',
    'official_derivative_limit_violation': 'The planned motion was rejected because it exceeds a speed or acceleration limit.',
    'service_continuous_command_validation_rejected': 'The planned motion was rejected by continuous path validation.',
    'start_state_collision_or_constraint_violation': 'The move was rejected because the starting robot pose is in collision or violates a constraint.',
    'goal_state_collision_or_constraint_violation': 'The move was rejected because the target robot pose is in collision or violates a constraint.',
    'trajectory_endpoint_error': 'The planned motion was rejected because its final joint position missed the target.',
    'trajectory_tool_endpoint_error': 'The planned motion was rejected because its tool did not reach the target pose.',
    'official_ik_non_success': 'The arm target was rejected because inverse kinematics found no valid pose.',
    'ik_geometry_validation_failed': 'The arm target was rejected because its geometry check failed.',
    'ik_tool_endpoint_error': 'The arm target was rejected because its tool pose missed the target.',
    'ik_invalid_solution': 'The arm target was rejected because the inverse-kinematics solution is invalid.',
    'ik_path_no_feasible_candidate': 'The arm target was rejected because no candidate has a feasible path.',
    'continuous_certificate_canceled_or_budget_exceeded': 'The path check could not certify the move before its time or work limit.',
    'numerical_query_geometry_moved': 'The path check was rejected because the geometry changed during validation.',
    'continuous_geometry_or_closure_uncertified': 'The path check could not certify collision clearance or the closed-chain constraint.',
    'service_continuous_validator_exception': 'The path check failed with a validator exception.',
    'closed_chain_constraint': 'The planned move was rejected because it violates the closed-chain constraint.',
    'measured_attachment_inconsistent': 'The planned move was rejected because the measured grasp attachment is inconsistent.',
    'carried_proxy_below_start_floor': 'The planned move was rejected because the carried object would go below the starting floor.',
    'fixture_contact_base_displacement_excessive': 'The base move was rejected because fixture contact displaced the base too far.',
}


def strip_seed(value):
    """Remove run layout identifiers from every structured Dev-visible scene artifact."""
    if isinstance(value, dict):
        return {k: strip_seed(v) for k, v in value.items() if k not in ('seed', 'global_random_seed', 'scene_reset_seed', 'scene_index', 'base_seed')}
    if isinstance(value, list):return [strip_seed(v) for v in value]
    return value


def public_error(value):
    from .dev_agent_diagnostics import screen_text
    return screen_text(str(value)).strip()


def scenes_for(manifest, validation=False):
    """The task.json sentence, only for runs that really run extra scenes (a frozen block)."""
    block = manifest.get('cross_seed')
    return (SCENES_V3_TEXT if block.get('visibility') == 'scenes-v3' else SCENES_TEXT) if block and not validation else None


def load_pool(path=POOL_FILE):
    data = Path(path).read_bytes()
    pool = json.loads(data)
    if pool.get('schema') != POOL_SCHEMA:
        raise ValueError('cross_seed_pool_schema')
    for task, row in pool['tasks'].items():
        if 'feasible' in row or 'pending' in row:
            try:
                seeds = set(row['seeds'])
                feasible, pending = set(row['feasible']), set(row['pending'])
                infeasible = set(row['infeasible'])
                unregistered = set(row.get('unregistered', []))
                endpoint_ik_ok = set(row.get('endpoint_ik_ok', []))
                lists = (row['seeds'], row['feasible'], row['pending'], row['infeasible'],
                         row.get('unregistered', []), row.get('endpoint_ik_ok', []))
                valid = (all(isinstance(items, list) and all(type(s) is int and s in POOL_SEEDS for s in items) for items in lists)
                         and len(seeds) == len(row['seeds']) and len(feasible) == len(row['feasible'])
                         and len(pending) == len(row['pending']) and seeds == feasible | pending
                         and not feasible & pending and not infeasible & seeds and not unregistered & seeds
                         and endpoint_ik_ok <= seeds)
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                raise ValueError('cross_seed_pool_tiers: ' + task)
        else:
            if any(type(s) is not int or s not in POOL_SEEDS for s in row['seeds']):
                raise ValueError('cross_seed_pool_seed_outside_dev_range: ' + task)
        if 'unregistered' in row and not ('feasible' in row or 'pending' in row):
            try:
                valid = isinstance(row['unregistered'], list) and not set(row['unregistered']) & set(row['seeds'])
            except TypeError:
                valid = False
            if not valid:
                raise ValueError('cross_seed_pool_tiers: ' + task)
    # 11-22 (user: "我觉得不需要指纹…这个概念就不需要"): a seed without a scene fingerprint is not held back.
    # "unregistered" seeds join the pending tier; their extra-scene config simply carries no scene contract.
    for row in pool['tasks'].values():
        extra = [s for s in row.get('unregistered', []) if s not in row['seeds']]
        if extra and 'pending' in row:
            row['pending'] = sorted(row['pending'] + extra)
            row['seeds'] = sorted(row['seeds'] + extra)
        elif extra:
            row['seeds'] = sorted(row['seeds'] + extra)
        row['unregistered'] = []
    return pool, hashlib.sha256(data).hexdigest()


def eligible(pool, task, dev_seed):
    row = pool['tasks'].get(task)
    return [s for s in (row['seeds'] if row else []) if s != dev_seed]


def draw(pool, task, dev_seed, request_key, *, rejected=()):
    """Random candidates, recorded in the run so it can be reproduced: EXTRA seeds plus REDRAWS spares.
    None when the task has too few reachable seeds (the run then goes single-seed and says so)."""
    seeds = [s for s in eligible(pool, task, dev_seed) if s not in rejected]
    if len(seeds) < EXTRA:
        return None
    rng = random.Random(hashlib.sha256(f'cross-seed|{request_key}|{task}|{dev_seed}'.encode()).digest())
    row = pool['tasks'].get(task, {})
    if 'feasible' in row or 'pending' in row:
        feasible = [s for s in row['feasible'] if s != dev_seed and s not in rejected]
        pending = [s for s in row['pending'] if s != dev_seed and s not in rejected]
        rng.shuffle(feasible)
        rng.shuffle(pending)
        seeds = feasible + pending
    else:
        rng.shuffle(seeds)
    return seeds[:EXTRA + REDRAWS]


def failure_detail(diagnose, trace, status):
    """Return the failed step, operation, code, sentence and raw diagnosis detail."""
    first = (diagnose or {}).get('first_failure') or {}
    events = [e for e in (trace or []) if isinstance(e, dict)]
    index = first.get('index')
    bad = events[index] if type(index) is int and 0 <= index < len(events) else next(
        (e for e in events if e.get('error') or e.get('status') in ('failed', 'rejected') or
         (isinstance(e.get('result'), dict) and e['result'].get('rejected'))), None)
    if bad is None:bad = events[-1] if events else None
    failed_step = int(bad.get('sequence', events.index(bad))) + 1 if bad else None
    operation = re.sub(r'[^A-Za-z0-9_.]', '', str(bad.get('operation', 'unknown')))[:40] if bad else None
    result = first.get('result') if isinstance(first.get('result'), dict) else {}
    raw = [first.get('reason'), first.get('rejection_reason'), result.get('reason'), result.get('rejection_reason')]
    raw += first.get('planner_reason', []) if isinstance(first.get('planner_reason'), list) else [first.get('planner_reason')]
    if bad:
        response = bad.get('result') if isinstance(bad.get('result'), dict) else {}
        raw += [bad.get('reason'), bad.get('rejection_reason'), response.get('reason'), response.get('rejection_reason')]
    code = next((v for v in raw if isinstance(v, str) and v), None)
    error = first.get('error') or (bad or {}).get('error')
    if code:sentence = REASON_TEXT.get(code, f'The robot step was rejected (code: {code}).')
    elif status == 'timeout':sentence = 'The execution timed out before the task was completed.'
    elif error:
        error_text=(error.get('type') or error.get('error_class') or error.get('code') or str(error)) if isinstance(error,dict) else str(error)
        sentence = f'The robot step failed: {public_error(error_text)}.'
    elif status == 'exception':sentence = 'The execution ended with an exception.'
    else:sentence = 'The task was not completed in this scene.'
    return failed_step, operation, code, sentence, first or (bad or {}).get('error')


def scene_message(scenes, *, v3=False):
    if v3:
        vid=scenes['version_id'];passed=scenes['scenes_passed']
        lines=[f'{passed} of 3 scenes passed in version {vid}.']
        for row in scenes['scenes']:
            if row.get('publish_error'):lines.append(f"Scene {row['scene']} publication error: {row['publish_error']}")
            if row['native']=='passed':continue
            where=f"at step {row['failed_step']} ({row['operation']})" if row.get('failed_step') else 'before any robot step'
            reason=(row.get('eval_reason') or 'No reason available').rstrip(' .')
            advice=(row.get('eval_advice') or 'Inspect the scene files').rstrip(' .')
            lines.append(f"- Scene {row['scene']}: {row['native']} {where}. {row.get('reason') or 'Scene verification unavailable.'} Eval: {row['eval']} — {reason}. Advice: {advice}. Files: {row['files']}")
        for error in scenes.get('errors',[]):lines.append('Scene verification unavailable: '+str(error))
        for number in scenes.get('replaced',[]):
            lines.append(f'Scene {number} was replaced by a new scene; read docs/scenes/scene-{number}/ again.')
        return '\n'.join(lines)
    vid=scenes['version_id'];rows=scenes['scenes'];passed=scenes['scenes_passed']
    names=', '.join('scene '+str(r['scene']) for r in rows if r['native']=='passed')
    conclusion=(f'Version {vid} passed all 3 scenes.' if passed==3 else
                f'Version {vid} passed its own scene, but multi-scene verification is unavailable; the run is marked unverified.'
                if scenes['verdict']=='unverified' else
                f'Version {vid} is NOT done: it passed on {passed} of 3 scenes ({names or "none"}).')
    lines=[conclusion]
    for row in rows[1:]:
        if row['native']!='failed':continue
        where=f"at step {row['failed_step']} ({row['operation']})" if row.get('failed_step') else 'before any robot step'
        reason=(row.get('eval_reason') or 'No reason available').rstrip(' .')
        advice=(row.get('eval_advice') or 'Inspect the scene files').rstrip(' .')
        lines.append(f"- Scene {row['scene']}: failed {where}. {row['reason']} Eval: {row['eval']} — {reason}. Advice: {advice}. Files: {row['files']}")
    for error in scenes.get('errors',[]):lines.append('Scene verification unavailable: '+str(error))
    lines.append(f"Eval's verdict in versions/{vid}/eval.json is for this scene (scene 1) only."+
                 (' Fix the failing scene without breaking the ones that pass.' if scenes['verdict']=='failed' else ''))
    return '\n'.join(lines)


def scenes_document(result, own_eval, own_eid, *, own_native='passed', v3=False):
    vid=result['version_id']
    own=dict(scene=1,native=own_native,eval='passed' if own_eval.get('passed') is True else 'failed' if own_eval.get('passed') is False else 'unavailable',
             eval_reason=own_eval.get('reason'),eval_advice=own_eval.get('advice'),files=f'executions/{own_eid}/')
    if own_native!='passed':
        own.update({k:result.get('own_failure',{}).get(k) for k in ('failed_step','operation','reason_code','reason','detail')})
    rows=[own]
    for index,run in enumerate(result['runs'],2):
        scene=dict(scene=index,native='passed' if run['outcome']=='pass' else 'unverified' if run['outcome']=='env_error' else 'failed',
                   eval=run.get('eval','unavailable'),eval_reason=run.get('eval_reason'),eval_advice=run.get('eval_advice'),
                   eval_rule=run.get('eval_rule','none'),files=f'versions/{vid}/scenes/scene-{index}/')
        if run['outcome']=='fail':
            scene.update({k:run.get(k) for k in ('failed_step','operation','reason_code','reason','detail')})
        if run.get('publish_error'):scene['publish_error']=public_error(run['publish_error'])
        rows.append(scene)
    count=sum(r['native']=='passed' for r in rows)
    return strip_seed(dict(version_id=vid,scenes_passed=count,scenes_total=3,
                verdict='passed' if count==3 else 'failed' if any(r['native']=='failed' for r in rows) else 'unverified',scenes=rows,
                errors=[public_error(r['error']) for r in result.get('env_errors',[]) if r.get('error')],
                **({'replaced':result.get('replaced',[])} if v3 else {})))


class Confirm:
    """block: the manifest's cross_seed record (candidates + one frozen config per candidate seed).
    run_one(config, source, directory) -> dict(outcome='pass'|'fail'|'env_error', status, trace, seconds)"""

    def __init__(self, block, root, run_one, *, ledger=None, clock=time.monotonic):
        self.block, self.root, self.run_one, self.ledger, self.clock = block, Path(root), run_one, ledger, clock

    @property
    def v3(self):return self.block.get('visibility')=='scenes-v3'

    def slots(self):
        path=self.root.parent/'scenes.json'
        if path.exists():return json.loads(path.read_bytes())
        return {'next_candidate':2,'slots':{str(k):dict(seed=seed,tier=self.block.get('tiers',{}).get(str(seed),'unknown'),replaced=0,verified=False)
                for k,seed in enumerate(self.block['candidates'][:2],2)}}

    def save_slots(self,slots):
        from .dev_agent_workspace import atomic_write,encode
        atomic_write(self.root.parent,'scenes.json',encode(slots))

    def bootstrap_scenes(self,workspace,own_config,prober,scene_prober_factory):
        """Publish reset evidence before the first model turn; probes here are uncharged."""
        from openarm365_dev_v2.perception_boundary import public_probe_reply
        from openarm365_dev_v2.scene_instruction import public_instruction
        slots=self.slots()
        if (workspace.canonical/'docs/scenes/scene-1/initial_observation.json').exists():return
        def observe(number,seed,owner,config):
            try:
                raw=owner.probe('observe',{},deadline=time.monotonic()+310)
                if raw.get('status') in ENV_STATUSES or raw.get('infrastructure_failure'):
                    raise ValueError('scene_reset_environment_error: '+str(raw.get('status')))
                reply=strip_seed(public_probe_reply('observe',raw))
                instruction=public_instruction(raw).get('instruction') or public_instruction(dict(
                    instruction=config.get('task_prompt'),instruction_source='task_prompt')).get('instruction')
                if not instruction:raise ValueError('scene_instruction_unavailable')
                workspace.publish(f'docs/scenes/scene-{number}/instruction.txt',(instruction+'\n').encode())
                workspace.publish(f'docs/scenes/scene-{number}/initial_observation.json',reply)
                return True
            finally:
                owner.close()
        observe(1,own_config.get('seed'),prober,own_config)
        for number in (2,3):
            while True:
                slot=slots['slots'][str(number)]
                try:
                    owner=scene_prober_factory(slot['seed'])
                    observe(number,slot['seed'],owner,self.block['configs'][str(slot['seed'])])
                    slot['verified']=True;break
                except Exception as exc:
                    slot['error']=type(exc).__name__+': '+public_error(exc)
                    if not self.replace_slot(number,slots):
                        workspace.publish(f'docs/scenes/scene-{number}/instruction.txt',b'Scene unavailable.\n')
                        workspace.publish(f'docs/scenes/scene-{number}/initial_observation.json',dict(unverified=True))
                        break
            self.save_slots(slots)

    def publish_slot(self,workspace,number,scene_prober_factory):
        from openarm365_dev_v2.perception_boundary import public_probe_reply
        from openarm365_dev_v2.scene_instruction import public_instruction
        slot=self.slots()['slots'][str(number)]
        seed=slot['seed'];config=self.block['configs'][str(seed)]
        owner=scene_prober_factory(seed)
        try:
            raw=owner.probe('observe',{},deadline=time.monotonic()+310)
            if raw.get('status') in ENV_STATUSES or raw.get('infrastructure_failure'):
                raise ValueError('scene_reset_environment_error: '+str(raw.get('status')))
            reply=strip_seed(public_probe_reply('observe',raw))
            instruction=public_instruction(raw).get('instruction') or public_instruction(dict(
                instruction=config.get('task_prompt'),instruction_source='task_prompt')).get('instruction')
            if not instruction:raise ValueError('scene_instruction_unavailable')
            workspace.publish(f'docs/scenes/scene-{number}/instruction.txt',(instruction+'\n').encode())
            workspace.publish(f'docs/scenes/scene-{number}/initial_observation.json',reply)
            slots=self.slots();slots['slots'][str(number)]['verified']=True;self.save_slots(slots)
        finally:owner.close()

    def refresh_slot(self,workspace,number,scene_prober_factory):
        while True:
            try:
                self.publish_slot(workspace,number,scene_prober_factory)
                return True
            except Exception as exc:
                slots=self.slots();slots['slots'][str(number)]['error']=type(exc).__name__+': '+public_error(exc)
                if not self.replace_slot(number,slots):return False

    def replace_slot(self,number,slots):
        slot=slots['slots'][str(number)]
        if slot['replaced']>=REDRAWS or slots['next_candidate']>=len(self.block['candidates']):
            slot['verified']=False;self.save_slots(slots);return False
        seed=self.block['candidates'][slots['next_candidate']]
        slots['next_candidate']+=1
        slot.update(seed=seed,tier=self.block.get('tiers',{}).get(str(seed),'unknown'),replaced=slot['replaced']+1,verified=False)
        self.save_slots(slots)
        return True

    def reverify_pending(self,on_replace):
        """Re-check (same seed) each slot an environment error left unverified. Sequential, before any scene runs,
        so parallel scene threads never race on scenes.json. Returns the scene numbers that became verified."""
        done=[]
        for number in (2,3):
            slot=self.slots()['slots'][str(number)]
            if slot.get('verified') or slot.get('reverify_attempts',0)>=REVERIFY_LIMIT:continue
            slots=self.slots();slots['slots'][str(number)]['reverify_attempts']=slot.get('reverify_attempts',0)+1;self.save_slots(slots)
            try:on_replace(number,slot['seed'])
            except Exception as exc:
                slots=self.slots();slots['slots'][str(number)]['error']=type(exc).__name__+': '+public_error(exc);self.save_slots(slots)
            if self.slots()['slots'][str(number)].get('verified'):done.append(number)
        return done

    def prestart(self,vid,source):
        """Item 12 (owner 11-25): when scene 1 of a submission gets its simulator, start scenes 2 and 3 at once on
        opportunistic slots (run_one(..., opportunistic=True)); confirm_v3 then uses those results. A scene that gets
        no free slot is not started here and runs in confirm_v3 exactly as before. Same configs, sources and
        directories, so records and evidence are the same as the serial path."""
        if not getattr(self.run_one,'opportunistic',False) or vid in getattr(self,'_started',{}):return []
        slots=self.slots()
        # Only when nothing would be replaced or re-verified first: confirm_v3 must see the same slots.
        if any(not slots['slots'][str(n)].get('verified') or slots['slots'][str(n)].get('pending') for n in (2,3)):return []
        import threading
        self._started=getattr(self,'_started',{});self._started[vid]={}
        for number in (2,3):
            seed=slots['slots'][str(number)]['seed'];box={}
            ready=threading.Event();box['ready']=ready
            def work(number=number,seed=seed,box=box):
                try:
                    box['row']=self.run_one(self.block['configs'][str(seed)],source,self.root/vid/str(seed),opportunistic=True)
                except Exception as exc:
                    box['row']=dict(outcome='env_error',status='exception',trace=[],error=type(exc).__name__+': '+str(exc))
                finally:box['ready'].set()
            threading.Thread(target=work,daemon=True,name=f'scene-{number}-{vid}').start()
            self._started[vid][number]=box
        return [2,3]

    def _prestarted(self,vid,number):
        """The prestarted scene's row, waiting for it; None when it was not started (no free slot)."""
        box=getattr(self,'_started',{}).get(vid,{}).get(number)
        if box is None:return None
        box['ready'].wait()
        return box.get('row')

    def confirm_v3(self,vid,source,*,on_scene=None,evaluate_scenes=None,on_replace=None,parallel=False):
        reverified=self.reverify_pending(on_replace) if on_replace else []
        slots=self.slots();results=[];errors=[];replaced=[];started=self.clock()
        def execute(number):
            slot=slots['slots'][str(number)];seed=slot['seed']
            early=self._prestarted(vid,number)
            if early is not None:return dict(early,seed=seed,tier=slot['tier'])
            try:
                if not slot.get('verified'):
                    row=dict(outcome='env_error',status='condition_invalid',trace=[],error='scene_unverified')
                else:
                    if self.ledger and not getattr(self.run_one,'charges_side',False):self.ledger.side_begin()
                    try:row=self.run_one(self.block['configs'][str(seed)],source,self.root/vid/str(seed))
                    finally:
                        if self.ledger and not getattr(self.run_one,'charges_side',False):self.ledger.side_end()
            except Exception as exc:
                row=dict(outcome='env_error',status='exception',trace=[],error=type(exc).__name__+': '+str(exc))
            return dict(row,seed=seed,tier=slot['tier'])
        if parallel:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(execute,(2,3)))
        for number in (2,3):
            row=rows[number-2] if parallel else execute(number)
            if row['outcome']=='env_error':
                errors.append(row)
                if self.replace_slot(number,slots):
                    if on_replace:
                        try:
                            if on_replace(number,slots['slots'][str(number)]['seed']):replaced.append(number)
                            else:errors.append(dict(error='scene_replacement_unavailable: '+str(self.slots()['slots'][str(number)].get('error','no candidate'))))
                        except Exception as exc:errors.append(dict(error='scene_replacement_publish: '+type(exc).__name__+': '+str(exc)))
                    else:replaced.append(number)
                row.update(eval='unavailable',eval_reason='Scene verification unavailable.',eval_advice='Read the scene files.',reason='Scene verification unavailable.')
            else:
                execution_result=row.pop('execution_result',None)
                if on_scene:
                    try:row['diagnose']=on_scene(vid,number,source,execution_result or row)
                    except Exception as exc:row['publish_error']=type(exc).__name__+': '+str(exc)
                if row['outcome']=='fail':
                    step,operation,code,sentence,detail=failure_detail(row.get('diagnose'),row.get('trace'),row.get('status'))
                    row.update(failed_step=step,operation=operation,reason_code=code,reason=sentence,detail=detail)
            results.append(row)
        if evaluate_scenes:
            try:evaluate_scenes(vid,results)
            except Exception as exc:
                for row in results:
                    row.setdefault('eval','unavailable');row.setdefault('eval_reason',type(exc).__name__+': '+public_error(exc))
        passed=sum(r['outcome']=='pass' for r in results)
        failed=sum(r['outcome']=='fail' for r in results)
        return dict(state='solved' if passed==2 else 'failed' if failed else 'unverified',version_id=vid,runs=results,
                    env_errors=errors,replaced=replaced,**({'reverified':reverified} if reverified else {}),extra=2,required=3,passed=passed,failed=failed,seconds=self.clock()-started,
                    pending_seed_drawn=any(r.get('tier')=='pending' for r in results),tiers_unknown=self.block.get('tier_source')=='untiered')

    def confirm(self, vid, source, *, on_scene=None, evaluate_scenes=None):
        results, redraws, errors = [], 0, []
        started = self.clock()
        if self.ledger:
            self.ledger.side_begin()
        try:
            for seed in self.block['candidates']:
                if len(results) >= EXTRA:
                    break
                directory = self.root / vid / str(seed)
                try:
                    row = self.run_one(self.block['configs'][str(seed)], source, directory)
                except Exception as exc:                    # simulator crash and the like: environment, not the code
                    row = dict(outcome='env_error', status='exception', trace=[], error=type(exc).__name__ + ': ' + str(exc))
                row = dict(row, seed=seed)
                row['tier'] = self.block.get('tiers', {}).get(str(seed), 'unknown')
                if row['outcome'] == 'env_error':
                    errors.append(row)
                    redraws += 1
                    if redraws > REDRAWS:
                        break
                    continue
                execution_result = row.pop('execution_result', None)
                if on_scene:
                    try:row['diagnose'] = on_scene(vid, len(results)+2, source, execution_result or row)
                    except Exception as exc:row['publish_error'] = type(exc).__name__+': '+str(exc)
                if row['outcome'] == 'fail':
                    step, operation, code, sentence, detail = failure_detail(row.get('diagnose'), row.get('trace'), row.get('status'))
                    row.update(failed_step=step, operation=operation, reason_code=code, reason=sentence, detail=detail)
                else:row['reason']=None
                results.append(row)
            if evaluate_scenes:
                try:evaluate_scenes(vid, results)
                except Exception as exc:
                    for row in results:
                        if 'eval' not in row:
                            row.update(eval='unavailable',eval_reason='Scene Eval failed: '+type(exc).__name__+': '+public_error(exc),
                                       eval_advice='Inspect the scene files.',eval_rule=row.get('eval_rule','none'))
        finally:
            if self.ledger:
                self.ledger.side_end()
        failed = sum(r['outcome'] == 'fail' for r in results)
        passed = sum(r['outcome'] == 'pass' for r in results)
        required = self.block.get('required', EXTRA + 1)           # runs frozen before the threshold existed keep the 3/3 rule
        if 1 + passed >= required:
            # Enough passes. With a full-pass rule an extra that could not run leaves it unverified; below it the extras are information.
            state = 'unverified' if (required > EXTRA and not failed and len(results) < EXTRA) else 'solved'
        elif failed:
            state = 'failed'
        else:
            state = 'unverified'
        return dict(state=state, version_id=vid, runs=results, env_errors=errors, redraws=redraws, extra=EXTRA, required=required,
                    passed=passed, failed=failed,
                    pending_seed_drawn=any(r.get('tier') == 'pending' for r in results),
                    tiers_unknown=self.block.get('tier_source') == 'untiered',
                    seconds=self.clock() - started, pool_sha256=self.block.get('pool_sha256'))


def public_summary(result):
    """Compatibility summary with the new per-scene rows."""
    base = dict(state=result['state'], extra=result['extra'], failed=result['failed'], passed=result['passed'], required=result.get('required', result['extra'] + 1))
    # Tier marks (pending_seed_drawn, tiers_unknown) stay private: this summary is Dev-visible.
    if 'scenes' in result:base['scenes']=result['scenes']['scenes']
    if result['state'] == 'failed':
        base['failures'] = [r['reason'] for r in result['runs'] if r['outcome'] == 'fail']
    return base


def make_run_one(*, sim_python, runner_factory=None, sim_token=None, cancelled=lambda: False, seconds=EXTRA_SECONDS, ledger=None):
    """One confirmation execution on its own seed: own config, own executor, artifacts under private/cross-seed.
    Remote takes the host's simulator token for each one, like any execution."""
    from contextlib import nullcontext
    from .dev_agent_adapters import Executor
    from .dev_agent_loop import trusted_completion

    def run_one(config, source, directory, *, opportunistic=False):
        directory = Path(directory)
        if opportunistic:
            # Item 12: start now only on a free slot nobody waits for; None = not started, confirm runs it as before.
            from .sim_timeshare import try_hold
            hold = try_hold(sim_token)
        else:
            hold = sim_token.hold(cancelled=cancelled) if sim_token is not None else nullcontext()
        started = time.monotonic()
        with hold as grant:
            if opportunistic and grant is None:
                print('parallel_scenes: %s/%s not started early (no free slot); runs after scene 1' % (directory.parent.name, directory.name), flush=True)
                return None
            if opportunistic:
                print('parallel_scenes: %s/%s started with scene 1 on slot %s at %.3f' % (directory.parent.name, directory.name, grant.slot, time.time()), flush=True)
            directory.mkdir(parents=True, exist_ok=True)
            executor = Executor(config, sim_python=sim_python, runner_factory=runner_factory)
            if ledger:ledger.side_begin()
            try:public = executor.execute(source, directory, deadline=time.monotonic() + seconds)
            finally:
                if ledger:ledger.side_end()
        result = executor.result or {}
        episode = getattr(executor, 'episode', None)
        if episode:                                    # short replay for the operator page; a failure only goes to the log
            import logging
            try:
                from . import replay_trim
                replay_trim.build_safe(episode, logging.getLogger(__name__).warning)
            except Exception as exc:
                logging.getLogger(__name__).warning('replay_trim failed: %s', exc)
        row = dict(status=public['status'], trace=public.get('trace', []), seconds=time.monotonic() - started)
        if public['status'] in ENV_STATUSES or result.get('infrastructure_failure'):
            return dict(row, outcome='env_error', error=str(result.get('error') or public['status']))
        try:
            ok = trusted_completion(executor, directory, result)
        except Exception as exc:                       # no readable native result: the environment, not the code
            return dict(row, outcome='env_error', error=type(exc).__name__ + ': ' + str(exc))
        return dict(row, outcome='pass' if ok else 'fail', execution_result=public)
    run_one.charges_side=ledger is not None
    run_one.opportunistic=sim_token is not None  # only Remote time-share has slots to share
    return run_one


def contract_covers(ref, task, seed):
    try:
        return str(seed) in json.loads(Path(ref['uri']).read_bytes())['tasks'][task]['seeds']
    except (OSError, ValueError, KeyError, TypeError):
        return False


def contract_ref(pool, directory=None):
    """The scene contract that registers every pool seed (P2). Pinned by digest in the pool file."""
    spec = pool.get('scene_contract')
    if not spec:
        return None
    path = (directory or POOL_FILE.parent) / spec['file']
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != spec['sha256']:
        raise ValueError('cross_seed_scene_contract_digest_drift')
    return {'uri': str(path), 'sha256': digest}


def build_block(configs, task, dev_seed, request_key, *, pool_path=None):
    """Frozen at run creation: the pool digest, the random candidates and one config per candidate seed.
    Returns None when the task has no pool of at least EXTRA other seeds (that run stays single-seed)."""
    import copy
    try:
        pool, digest = load_pool(pool_path or POOL_FILE)
    except FileNotFoundError:           # no screened pool shipped: the run stays single-seed
        return None
    from curobo_v2.fixture_interaction import config_enabled
    primary = configs[f'{task}:{dev_seed}']
    r5_rejected = []
    fixture = config_enabled(primary)
    if fixture:
        from .dev_fixture_tasks import validate
        for seed in pool['tasks'].get(task, {}).get('seeds', []):
            try:
                validate(task, seed)
            except ValueError:
                r5_rejected.append(seed)
    candidates = draw(pool, task, dev_seed, request_key, rejected=r5_rejected)
    if candidates is None:
        return None
    ref = contract_ref(pool, Path(pool_path).parent if pool_path else None)
    out = {}
    for seed in candidates:
        c = copy.deepcopy(primary)
        c['seed'] = seed
        c['global_random_seed'] = seed
        if 'scene_reset_seed' in c:
            c['scene_reset_seed'] = seed
        if 'scene_contract' in c:
            # Only a seed the contract already fingerprints keeps the check; any other runs without one (11-22 user).
            if ref is not None and contract_covers(ref, task, seed):
                c['scene_contract'] = ref
            else:
                del c['scene_contract']
        out[str(seed)] = c
    row = pool['tasks'][task]
    tiered = 'feasible' in row or 'pending' in row
    feasible = set(row['feasible']) if tiered else set()
    block = dict(extra=EXTRA, redraws=REDRAWS, required=REQUIRED, visibility='scenes-v3', pool_sha256=digest,
                candidates=candidates, configs=out,
                tiers={str(seed): ('feasible' if seed in feasible else 'pending' if tiered else 'unknown') for seed in candidates},
                tier_source='pool' if tiered else 'untiered',
                tier_source_detail={k: pool.get('screen', {}).get(k) for k in ('standard', 'base_path_checked')},
                endpoint_ik_ok=row.get('endpoint_ik_ok', []))
    if fixture:
        block['r5_rejected'] = sorted(r5_rejected)
    return block


def first_success_record(vid, snapshot, now):
    """Record the first success (all three scenes for v3; own scene for older runs) once."""
    return dict(version_id=vid, at=now, attention=snapshot.get('attention'), used=snapshot.get('used'),
                active_seconds=snapshot.get('active_seconds'), help_count=(snapshot.get('used') or {}).get('help'))


def best_scene(rows):
    """Best native k/3; v3 includes every version, older runs retain their own-scene gate."""
    best = None
    for row in sorted(rows, key=lambda r: r.get('version', 0)):
        if 'scenes_passed' in row:
            k=row['scenes_passed']
            if best is None or k>best['passed_of']:best=dict(version_id=row['version_id'],passed_of=k,total=3)
            continue
        if row.get('native_success') is not True:
            continue
        c = row.get('cross_seed')
        k = 1 + c['passed'] if c else EXTRA + 1
        if best is None or k > best['passed_of']:
            best = dict(version_id=row['version_id'], passed_of=k, total=EXTRA + 1)
    return best


def build_franka_block(configs,task,dev_seed,scenes):
    """The other two unfiltered pretrain scenes, with no screened pool or spares."""
    import copy
    from .franka365.scene_files import read_scene
    from openarm365_dev_v2.dev_config import validate_franka_config
    primary=configs[f'{task}:{dev_seed}']
    if len(scenes)!=3 or primary.get('embodiment')!='franka' or primary['scene_index']!=0 or primary['scene_ref']!=scenes[0]:
        raise ValueError('Franka requires scenes 0, 1 and 2')
    out={}
    for i in (1,2):
        scene=read_scene(scenes[i],task_env=primary['official_env'],base_seed=primary['base_seed'],scene_index=i)
        c=copy.deepcopy(primary)
        c.update(scene_ref=copy.deepcopy(scenes[i]),scene_index=i,task_prompt=scene['instruction'],agent_policy_version='agent-policy-v2')
        validate_franka_config(c)
        out[str(i)]=c
    return dict(extra=2,redraws=0,required=3,visibility='scenes-v3',candidates=[1,2],configs=out,
                tier_source='pretrain',tiers={'1':'unfiltered','2':'unfiltered'})
