import assert from 'node:assert/strict';
import test from 'node:test';
import { pointerTarget } from './pointer-target.mjs';

const link = {nodeId: 12,backendNodeId: 23,children:[{backendNodeId:31}]};
const wrapped = [0,5,120,5,120,15,0,15];
const visible = [5,5,25,5,25,20,5,20];
const second = [10,35,40,35,40,45,10,45];

function harness({quads=[wrapped,second], hit=({x,y})=>x===25&&y===40?31:99, pageX=0, pageY=0}={}) {
  const presses=[];
  const call=async (method,args)=>{
    switch(method){
      case 'DOM.scrollIntoViewIfNeeded': assert.equal(args.nodeId,12);return {};
      case 'DOM.getBoxModel': return {model:{content:[0,5,54,5,54,45,0,45]}};
      case 'Page.getLayoutMetrics': return {cssVisualViewport:{clientWidth:100,clientHeight:80,pageX,pageY,scale:1}};
      case 'DOM.getContentQuads': return {quads};
      case 'DOM.getNodeForLocation':return {backendNodeId:hit(args)};
      case 'Input.dispatchMouseEvent':
        presses.push(args);
        return {};
      default:assert.fail(method);
    }
  };
  return {call,presses};
}

test('wrapped fragment owned by descendant succeeds; old midpoint misses',async()=>{
  const {call,presses}=harness();
  const point=await pointerTarget(call,link);
  assert.deepEqual(point,{x:25,y:40,quadCount:2,oldMidpointHits:false,viewportPageOffset:[0,0]});
  assert.deepEqual(presses.map(x=>x.type),['mouseMoved']);
});

test('occlusion and foreign nodes cannot trigger a pointer press',async()=>{
  const {call,presses}=harness({quads:[visible],hit:()=>99});
  await assert.rejects(pointerTarget(call,link),/no visible pointer hit/);
  assert.deepEqual(presses,[]);
});

test('offscreen or invalid geometry cannot trigger a pointer press',async()=>{
  const {call,presses}=harness({quads:[[-10,-10,-4,-10,-4,-4,-10,-4],[1,2]]});
  await assert.rejects(pointerTarget(call,link),/no visible pointer hit/);
  assert.deepEqual(presses,[]);
});

test('an empty hit does not hide a later visible fragment',async()=>{
  const {call}=harness({hit:({x,y})=>{
    if (x===25 && y===40) return 31;
    throw Error('No node found at given location');
  }});
  const point=await pointerTarget(call,link);
  assert.equal(point.x,25);
  assert.equal(point.y,40);
  assert(point.emptyHits > 0);
});

test('unexpected CDP errors still abort',async()=>{
  const {call}=harness({hit:()=>{throw Error('Target closed');}});
  await assert.rejects(pointerTarget(call,link),/Target closed/);
});

test('a point lost on hover never becomes a click target',async()=>{
  let first=true;
  const {call,presses}=harness({quads:[visible],hit:({x,y})=>{
    if(x!==15 || y!==13) return 99;
    if(first){first=false;return 31;}
    throw Error('No node found at given location');
  }});
  await assert.rejects(pointerTarget(call,link),/no visible pointer hit/);
  assert.deepEqual(presses.map(x=>x.type),['mouseMoved']);
});

test('document hit test adds scroll offset but native mouse input does not',async()=>{
  const {call,presses}=harness({pageX:13,pageY:351,hit:({x,y})=>x===38&&y===391?31:99});
  const point=await pointerTarget(call,link);
  assert.deepEqual(point,{x:25,y:40,quadCount:2,oldMidpointHits:false,viewportPageOffset:[13,351]});
  assert.deepEqual(presses,[{type:'mouseMoved',x:25,y:40}]);
});
