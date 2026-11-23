// Pure shared-UI checks. No browser, server, or simulator.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const live=fs.readFileSync(path.join(__dirname,'../ui/live.js'),'utf8');
const names=live.slice(live.indexOf('  function plainAction('),live.indexOf('  function plainError('));
const chapters=live.slice(live.indexOf('  function replayChapters('),live.indexOf('  function operatorEvents('));
const events=live.slice(live.indexOf('  function operatorEvents('),live.indexOf('  function ',live.indexOf('  function operatorEvents(')+10));
const api=vm.runInNewContext(names+chapters+'\n({plainAction,plainEvent,frankaGripperCommand,replayChapters})',{DEBUG_VIEW:false});
const plain=value=>JSON.parse(JSON.stringify(value));

const labels={
  'arm.move_joints':'Moved the arm to a pose',
  'arm.move_to_pose':'Moved arm to a target',
  'arm.move_delta':'Moved arm a small step',
  'gripper.open':'Opened gripper',
  'gripper.close':'Closed gripper',
  'base.move_delta':'Moved the base',
  'sensors.get_observation':'Checked arm position',
  'sensors.get_joint_positions':"Read the robot's position",
  'sensors.get_eef_pose':"Read the robot's position",
  'sensors.get_gripper_width':'Checked gripper width',
  'sensors.get_base_pose':'Checked base position',
  'sensors.get_camera_frame':'Looked with the camera',
  'sensors.find_objects':'Looked for the objects',
  'yolo.segment_camera_3d':'Looked with the camera',
  'yolo.segment_camera':'Looked with the camera',
  'yolo.to_world':'Converted a camera point to the world',
};
for(const [operation,label] of Object.entries(labels))test(`Franka plain action: ${operation}`,()=>{
  assert.equal(api.plainAction(operation),label);
  const [source,op]=operation.split('.');
  assert.equal(api.plainEvent({embodiment:'franka',source,operation:op}),label);
  assert.equal(api.plainAction(operation,true),operation);
});
test('aperture labels use zero, keyword width, and direction',()=>{
  for(const [parameters,previous,label] of [
    [{args:[0]},null,'Closed the gripper'],
    [{kwargs:{width:.02}},null,'Closed the gripper'],
    [{args:[.08]},null,'Opened the gripper'],
    [{args:[.06]},.08,'Closed the gripper'],
    [{kwargs:{width:.02}},0,'Opened the gripper'],
    [{args:[true]},null,'Moved the gripper'],
    [{args:[NaN]},null,'Moved the gripper'],
    [null,null,'Moved the gripper'],
  ]){
    assert.equal(api.plainAction('gripper.move_to',false,parameters,previous),label);
    assert.equal(api.plainEvent({embodiment:'franka',source:'gripper',operation:'move_to',arguments:parameters},previous),label);
  }
});
const cases=JSON.parse(fs.readFileSync(path.join(__dirname,'fixtures/franka_replay_stages.json'),'utf8'));
for(const row of cases)for(const qualified of [false,true])test(`chapters: ${row.name} (${qualified?'UI':'SDK'} names)`,()=>{
  const events=row.events.map(event=>({...event,embodiment:'franka',operation:qualified?`${event.source}.${event.operation}`:event.operation}));
  assert.deepEqual(plain(api.replayChapters(events)),{starts:row.starts,stop:row.stop});
});
test('OpenArm names and chapter output remain unchanged',()=>{
  for(const [op,label] of Object.entries({'right_arm.move_delta':'Moved right arm a small step','left_arm.move_to_position':'Moved left arm to a target','left_gripper.close':'Closed left gripper','right_gripper.open':'Opened right gripper','base.move_normalized':'Moved the base'}))assert.equal(api.plainAction(op),label);
  assert.equal(api.plainEvent({source:'right_arm',operation:'move_delta'}),'Moved the arm a small step');
  assert.equal(api.plainAction('right_gripper.move_to'),'Robot action');
  const row=cases[0],events=row.events.map(event=>({...event,source:{arm:'right_arm',gripper:'right_gripper'}[event.source]||event.source,
    operation:event.source==='gripper'?(event.arguments.args?.[0]===.02?'close':'open'):event.operation}));
  assert.deepEqual(plain(api.replayChapters(events)),{starts:row.starts,stop:null});
});
test('step list uses direction for labels and gripper dots',()=>{
  const render=vm.runInNewContext(names+chapters+events+'\noperatorEvents',{
    DEBUG_VIEW:false,REPLAY_STAGES:['Find objects','Pre-grasp','Descent','Close','Lift','Carry','Release'],
    esc:value=>String(value),operatorTime:()=>'',
    operatorReplayTarget:()=>({seconds:null}),
  });
  const trace={events:[
    {source:'gripper',operation:'gripper.close',status:'completed'},
    {source:'gripper',operation:'gripper.move_to',arguments:{args:[.02]},status:'completed'},
  ]};
  const html=render(trace,false);
  assert.match(html,/<b>Opened the gripper<\/b>/);
  assert.match(html,/>Release<\/span>/);
  assert.equal((html.match(/class="op-rail-dot" data-kind="grip"/g)||[]).length,2);
  assert.doesNotMatch(html,/data-kind="move"|>Lift<\/span>|>Pre-grasp<\/span>/);
});
