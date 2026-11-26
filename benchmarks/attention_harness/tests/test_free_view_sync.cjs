// 11-25 (user: the 3D view was not aligned with the video): the 3D frame (= control step) for a time of the page's replay video.
const test=require('node:test'),assert=require('node:assert');
const src=require('fs').readFileSync(require('path').join(__dirname,'../ui/live.js'),'utf8');
const body=src.slice(src.indexOf('  function freeViewFrame('),src.indexOf('  function freeViewButton('));
const freeViewFrame=new Function(body+';return freeViewFrame;')();
// original recording: a frame every 4 control steps, a 30 s planning pause between steps 8 and 12
const orig={replay_timing:{frame_trace_seconds:[10,10.2,10.4,40.4,40.6],frame_video_seconds:[0,.2,.4,30.4,30.6],frame_physical_sequences:[0,4,8,12,16]}};
test('original video: steps follow the video and hold through a pause',()=>{
  const trace={recording:orig};
  assert.equal(freeViewFrame(trace,0),0);
  assert.equal(freeViewFrame(trace,.1),2);           // between close frames: smooth
  assert.equal(freeViewFrame(trace,.4),8);
  assert.equal(freeViewFrame(trace,15),8);           // planning pause: the robot stands still
  assert.equal(freeViewFrame(trace,30.4),12);
  assert.equal(freeViewFrame(trace,99),16);
});
test('trimmed video: the pause is cut, the step comes from the original frame with the same real time',()=>{
  const trimmed={replay_timing:{frame_trace_seconds:[10,10.2,10.4,40.4,40.6],frame_video_seconds:[0,.2,.4,.6,.8]}};
  const trace={recording:trimmed,originalRecording:orig};
  assert.equal(freeViewFrame(trace,.4),8);
  assert.equal(freeViewFrame(trace,.5),10);          // the cut joins steps 8 and 12 within 0.2 s of video
  assert.equal(freeViewFrame(trace,.6),12);
});
test('no step list: frame number; no timing: no sync',()=>{
  assert.equal(freeViewFrame({recording:{replay_timing:{frame_trace_seconds:[0,1],frame_video_seconds:[0,1]}}},1),1);
  assert.equal(freeViewFrame({recording:{}},1),null);
  assert.equal(freeViewFrame(null,1),null);
});
test('the 3D page drops its own clock and play bar when the run page sends the time',()=>{
  const html=require('fs').readFileSync(require('path').join(__dirname,'../ui/free_view.html'),'utf8');
  assert.match(html,/e\.data\.type === 'time'/);assert.match(html,/body\[data-followed\] #bar\{display:none\}/);
});
