function subtreeIds(node, ids = new Set()) {
  if (Number.isInteger(node.backendNodeId)) ids.add(node.backendNodeId);
  for (const child of node.children || []) subtreeIds(child, ids);
  return ids;
}

function eligible(q) {
  if (!Array.isArray(q) || q.length !== 8 || !q.every(Number.isFinite)) return false;
  const area = q[0]*q[3]-q[2]*q[1] + q[2]*q[5]-q[4]*q[3]
    + q[4]*q[7]-q[6]*q[5] + q[6]*q[1]-q[0]*q[7];
  return Math.abs(area) >= 2;
}

function interior(q, u, v) {
  return {
    x: Math.round((1-v)*((1-u)*q[0]+u*q[2])+v*((1-u)*q[6]+u*q[4])),
    y: Math.round((1-v)*((1-u)*q[1]+u*q[3])+v*((1-u)*q[7]+u*q[5])),
  };
}

// Page script execution stays disabled: CDP hits the actual rendered anchor.
export async function pointerTarget(call, link, evidence = {}) {
  const ids = subtreeIds(link);
  if (!ids.size) throw Error('citation has no browser node identity');
  const nodeId = link.nodeId;
  await call('DOM.scrollIntoViewIfNeeded',{nodeId});
  const metrics = async () => {
    const {cssVisualViewport:v} = await call('Page.getLayoutMetrics');
    if (!v || v.scale !== 1 || ![v.pageX,v.pageY,v.clientWidth,v.clientHeight].every(Number.isFinite)) {
      throw Error('unknown citation viewport transform');
    }
    return v;
  };
  const viewport = await metrics();
  evidence.viewportPageOffset = [viewport.pageX,viewport.pageY];
  const inView = ({x,y}) => Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0 && x < viewport.clientWidth && y < viewport.clientHeight;
  // Blink hit-testing takes document CSS coordinates; mouse input takes viewport CSS coordinates.
  const isTarget = async point => {
    if (!inView(point)) return false;
    const x = Math.round(point.x + viewport.pageX);
    const y = Math.round(point.y + viewport.pageY);
    try {
      const {backendNodeId} = await call('DOM.getNodeForLocation', {x,y,ignorePointerEventsNone:false});
      return ids.has(backendNodeId);
    } catch (err) {
      if (err?.message === 'No node found at given location') {
        evidence.emptyHits = (evidence.emptyHits || 0) + 1;
        return false;
      }
      throw err;
    }
  };
  const {model} = await call('DOM.getBoxModel',{nodeId});
  const q = model.content;
  const old = {x:Math.floor((q[0]+q[4])/2),y:Math.floor((q[1]+q[5])/2)};
  evidence.oldMidpointHits = await isTarget(old);
  const {quads} = await call('DOM.getContentQuads',{nodeId});
  if (!Array.isArray(quads) || quads.length > 64) throw Error('invalid citation fragment inventory');
  evidence.quadCount = quads.length;
  const seen = new Set();
  for (const quad of quads.filter(eligible)) {
    for (const [u,v] of [[.5,.5],[.25,.5],[.75,.5],[.5,.25],[.5,.75]]) {
      const point = interior(quad,u,v);
      const key = `${point.x},${point.y}`;
      if (seen.has(key)) continue;
      seen.add(key);
      if (!await isTarget(point)) continue;
      await call('Input.dispatchMouseEvent',{type:'mouseMoved',...point});
      const after = await metrics();
      if (['pageX','pageY','clientWidth','clientHeight'].some(key=>viewport[key]!==after[key])) {
        throw Error('citation viewport moved after hover');
      }
      if (await isTarget(point)) return {...point,...evidence};
    }
  }
  throw Error('citation has no visible pointer hit inside its anchor');
}
