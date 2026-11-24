// 11-23 (user): a replay that reaches its end stays on that replay at the last frame, with play turned into a replay control;
// nothing ever moves the page to live on its own.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs');
const live = fs.readFileSync(require.resolve('../ui/live.js'), 'utf8');
const viewer = fs.readFileSync(require.resolve('../ui/free_view.html'), 'utf8');

test('replay videos do not loop, so they reach an ended state', () => {
  const video = live.match(/<video data-history-replay [^>]*>/g) || [];
  assert.ok(video.length >= 2);
  for (const tag of video) assert.doesNotMatch(tag, /\bloop\b/, tag.slice(0, 80));
});
test('the play button becomes a replay button after the end and restarts from 0', () => {
  assert.match(live, /replay:'<path d=/);
  assert.match(live, /finished = video\.ended && !playing/);
  assert.match(live, /finished \? 'Replay from the start'/);
  assert.match(live, /if \(video\.ended\) \{ try \{ video\.currentTime = 0; \} catch \(_\) \{\} \}\s*video\.play\(\)/);
});
test('the ended handler only redraws the controls: it never touches the selected attempt or the camera', () => {
  const start = live.indexOf("for (const event of ['loadedmetadata','durationchange','timeupdate','play','pause','ended'");
  assert.ok(start > 0);
  assert.match(live.slice(start, start + 400), /video\.addEventListener\(event, update, options\)/);
  assert.doesNotMatch(live.slice(start, start + 400), /stored\(|cameraChoices|render\(/);
});
test('the 3D replay stops on its last frame instead of wrapping; only a running live view follows the newest frame', () => {
  assert.match(viewer, /if \(live && !liveEnded\) \{ time = frames - 1; setLiveFollow\(true\); \} else \{ time = frames - 1; setPlaying\(false\); \}/);
  assert.doesNotMatch(viewer, /else if \(!live\) time = 0/);
  assert.match(viewer, /time >= frames - 1 \? 'again' : 'play'/);
  assert.match(viewer, /if \(!playing && time >= frames - 1 && !\(live && !liveEnded\)\) time = 0;/);
});
