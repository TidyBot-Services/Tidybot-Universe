import hashlib,json,os,re,signal,subprocess,sys
from pathlib import Path
root=Path.cwd()
files=['benchmarks/attention_harness/dev_agent_attention.py','benchmarks/attention_harness/dev_advisor_proxy.py','benchmarks/attention_harness/dev_agent_adapters.py',
       'benchmarks/attention_harness/dev_agent_attention_v2.py','benchmarks/attention_harness/tests/test_dev_agent_advisor_model.py',
       'openarm365_dev_v2/oracle_perception.py','openarm365_dev_v2/worker.py']
saved={name:(root/name).read_bytes() for name in files}
nodes=[n for n in re.findall(r'^FAILED (\S+)',Path('/tmp/advisor-overview-final-extra.log').read_text(),re.M) if 'test_dev_agent_d4.py::' in n]
head={name:subprocess.check_output(['git','show','HEAD:'+name]) for name in files}
for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:sys.exit(130))
try:
    for name in files:(root/name).write_bytes(head[name])
    command=['/home/truares/Documents/Codex/2026-10-09/new-chat/work/service_env/bin/python','-B','-m','pytest','-q','--tb=short',*nodes]
    Path('/tmp/advisor-overview-d4-head-command.json').write_text(json.dumps(command,indent=2))
    with open('/tmp/advisor-overview-d4-head-failures.log','w') as output:
        result=subprocess.run(command,env={**os.environ,'MUJOCO_GL':'egl'},stdout=output,stderr=subprocess.STDOUT,timeout=600)
    print('baseline_exit',result.returncode,'selected',len(nodes))
finally:
    for name,raw in saved.items():(root/name).write_bytes(raw)
    restored=all((root/name).read_bytes()==raw for name,raw in saved.items())
    print('all_task_bytes_restored',restored)
