// 11-25 (user): a partial submission's circle fills the share of scenes passed (a third or two thirds), not half.
const test=require('node:test'),assert=require('node:assert');
const src=require('fs').readFileSync(require('path').join(__dirname,'../ui/live.js'),'utf8');
const body=src.slice(src.indexOf('const halfFill=a=>{'),src.indexOf('\n    };',src.indexOf('const halfFill=a=>{'))+7);
const halfFill=new Function('x','baseline','R',body+';return halfFill;')(()=>100,50,10);
const arc=a=>halfFill(a).match(/A 10 10 0 (\d) 1 ([\d.]+) ([\d.]+) Z/);
test('one of three scenes fills a third, clockwise from the top',()=>{
  const m=arc({state:'partial',passed:1,total:3});
  assert.equal(m[1],'0');assert.ok(Math.abs(m[2]-(100+10*Math.sin(2*Math.PI/3)))<.01);assert.ok(Math.abs(m[3]-(50+5))<.01);
});
test('two of three scenes fills two thirds (large arc)',()=>{
  const m=arc({state:'partial',passed:2,total:3});
  assert.equal(m[1],'1');assert.ok(Math.abs(m[2]-(100-10*Math.sin(2*Math.PI/3)))<.01);
});
test('solved and failed submissions get no slice',()=>{
  assert.equal(halfFill({state:'solved',passed:3,total:3}),'');assert.equal(halfFill({state:'failed'}),'');
});
