// 11-23 (user): every time the 3D view opens it starts from the Overview camera's pose; without one it frames the robot as before.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const html = fs.readFileSync(require.resolve('../ui/free_view.html'), 'utf8');
const start = html.indexOf('const homeFromOverview'), end = html.indexOf('const setCam =', start);
assert.ok(start > 0 && end > start);
const homeFromOverview = vm.runInNewContext(html.slice(start, end) + '\nhomeFromOverview', {Math, Array, Number});
const eyeOf = c => { const cp = Math.cos(c.pitch); return [c.target[0] + c.dist*cp*Math.cos(c.yaw), c.target[1] + c.dist*cp*Math.sin(c.yaw), c.target[2] + c.dist*Math.sin(c.pitch)]; };

test('the start pose puts the viewer camera exactly where the Overview camera stands, looking at its target', () => {
  const ov = {eye: [3, 0.5, 1.5], target: [0.2, 0, 0.9]};
  const home = homeFromOverview(ov, {});
  assert.deepEqual([...home.target], ov.target);
  eyeOf(home).forEach((v, i) => assert.ok(Math.abs(v - ov.eye[i]) < 1e-9, `eye[${i}]`));
});
test('no pose, a malformed pose, or a camera on its target leaves the robot-framing default untouched', () => {
  for (const ov of [undefined, null, {}, {eye: [1, 2], target: [0, 0, 0]}, {eye: [NaN, 0, 0], target: [0, 0, 0]}, {eye: [1, 1, 1], target: [1, 1, 1]}])
    assert.equal(JSON.stringify(homeFromOverview(ov, {})), '{}');
});
test('the viewer applies it on open for replay and live alike, before any user camera move', () => {
  assert.match(html, /Object\.assign\(home, homeFromOverview\(sc\.overview, home\)\);\s*if \(sc\.view\) Object\.assign\(home, sc\.view\);\s*setCam\(home\);/);
});
