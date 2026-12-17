import { useState } from 'react';
import { ReactFlow, Background, Controls, Handle, Position, useNodesState, type Connection, type Node, type NodeProps } from '@xyflow/react';
import sample from './sample.yaml?raw';
import { addEdge, connect, depths, disconnect, exportWorkflow, parseWorkflow, problems, updateEdge, type Workflow, type Side } from './model';

function Service({ data }: NodeProps) {
  return (
    <div className="service">
      <Handle type="target" position={Position.Left} />
      <strong>{String(data.name)}</strong>
      <small>Node {String(data.nodeId)}</small>
      {data.any ? <b>ANY</b> : null}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
function Junction({ data }: NodeProps) {
  return (
    <div className={data.blocking ? 'junction' : 'junction thin'}>
      <Handle type="target" position={Position.Left} />
      <span>{String(data.label)}</span>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
const nodeTypes = { service: Service, junction: Junction };

// Left to right by depth (see depths in model.ts). Each column holds the blocks at that depth,
// and each junction sits in the gap after its earliest source.
const COLUMN = 380, ROW = 130, JUNCTION_ROW = 200;
function layout(w: Workflow): Node[] {
  const depth = depths(w);
  const rowInColumn = new Map<number, number>();
  const services: Node[] = w.nodes.map(n => {
    const col = depth.get(n.id)!;
    const row = rowInColumn.get(col) ?? 0;
    rowInColumn.set(col, row + 1);
    return { id: `n${n.id}`, type: 'service', data: {}, position: { x: 40 + COLUMN * col, y: 40 + ROW * row } };
  });
  const junctions: Node[] = w.edges.map((e, i) => {
    const earliest = Math.min(0, ...e.sources.map(s => depth.get(s)!));
    return { id: `e${e.id}`, type: 'junction', data: {}, position: { x: 40 + COLUMN * earliest + 230, y: 40 + JUNCTION_ROW * i } };
  });
  return [...services, ...junctions];
}

export default function App() {
  const [wf, setWf] = useState(() => parseWorkflow(sample));
  const [nodes, setNodes, onNodesChange] = useNodesState(layout(wf));
  const [error, setError] = useState('');

  const shown = nodes.map(flow => {
    const id = Number(flow.id.slice(1));
    if (flow.type === 'service') {
      const n = wf.nodes.find(x => x.id === id)!;
      return { ...flow, data: { name: n.name, nodeId: id, any: n.join_mode === 'ANY' } };
    }
    const e = wf.edges.find(x => x.id === id)!;
    return { ...flow, data: { label: e.label, blocking: e.is_blocking === 1 } };
  });
  const lines = wf.edges.flatMap(e => [
    ...e.sources.map(s => ({ id: `n${s}-e${e.id}`, source: `n${s}`, target: `e${e.id}` })),
    ...e.destinations.map(d => ({ id: `e${e.id}-n${d}`, source: `e${e.id}`, target: `n${d}` })),
  ]);

  // A connection must join one service block and one junction.
  const valid = (c: { source: string | null; target: string | null }) => c.source?.[0] !== c.target?.[0];
  function onConnect({ source, target }: Connection) {
    const toJunction = target.startsWith('e');
    const edgeId = Number((toJunction ? target : source).slice(1));
    const nodeId = Number((toJunction ? source : target).slice(1));
    setWf(w => connect(w, edgeId, toJunction ? 'sources' : 'destinations', nodeId));
  }
  function newEdge() {
    const next = addEdge(wf);
    const id = next.edges[next.edges.length - 1].id;
    setWf(next);
    setNodes(ns => [...ns, { id: `e${id}`, type: 'junction', data: {}, position: { x: 340, y: 60 + 200 * wf.edges.length } }]);
  }
  async function open(file?: File) {
    if (!file) return;
    try {
      const next = parseWorkflow(await file.text());
      setWf(next); setNodes(layout(next)); setError('');
    } catch (err) { setError((err as Error).message); }
  }
  function download() {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([exportWorkflow(wf)], { type: 'text/yaml' }));
    a.download = 'workflow.yaml';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const issues = [error, ...problems(wf)].filter(Boolean);
  const side = (edgeId: number, key: Side, ids: number[]) => (
    <p>{key === 'sources' ? 'From' : 'To'}{' '}
      {ids.map(n => (
        <button key={n} aria-label={`Remove node ${n} from ${key}`} onClick={() => setWf(w => disconnect(w, edgeId, key, n))}>{n} ×</button>
      ))}
      <select aria-label={`Add to ${key}`} value="" onChange={ev => setWf(w => connect(w, edgeId, key, Number(ev.target.value)))}>
        <option value="" disabled>Add node</option>
        {wf.nodes.filter(n => !ids.includes(n.id)).map(n => <option key={n.id} value={n.id}>{n.id}: {n.name}</option>)}
      </select>
    </p>
  );

  return (
    <main>
      <header>
        <h1>Ararat Studio</h1>
        <label>Open YAML <input type="file" accept=".yaml,.yml" onChange={ev => open(ev.target.files?.[0])} /></label>
        <button onClick={download} disabled={problems(wf).length > 0}>Export YAML</button>
      </header>
      <section className="canvas">
        <p className="hint">Drag from a block's dot to a junction, or from a junction to a block, to connect them. Remove connections with × in the side panel.</p>
        <ReactFlow nodes={shown} edges={lines} nodeTypes={nodeTypes} onNodesChange={onNodesChange}
          onConnect={onConnect} isValidConnection={valid} deleteKeyCode={null} fitView>
          <Background /><Controls />
        </ReactFlow>
      </section>
      <aside>
        {issues.map(m => <p role="alert" key={m}>{m}</p>)}
        {wf.edges.map(e => (
          <fieldset key={e.id}>
            <legend>Hyperedge {e.id}</legend>
            <input aria-label="Label" value={e.label} onChange={ev => setWf(w => updateEdge(w, e.id, () => ({ label: ev.target.value })))} />
            {side(e.id, 'sources', e.sources)}
            {side(e.id, 'destinations', e.destinations)}
            <label><input type="checkbox" checked={e.is_blocking === 1}
              onChange={ev => setWf(w => updateEdge(w, e.id, () => ({ is_blocking: ev.target.checked ? 1 : 0 })))} /> Blocking</label>
            <button onClick={() => { setWf(w => ({ ...w, edges: w.edges.filter(x => x.id !== e.id) })); setNodes(ns => ns.filter(n => n.id !== `e${e.id}`)); }}>Delete hyperedge</button>
          </fieldset>
        ))}
        <button onClick={newEdge}>Add hyperedge</button>
      </aside>
    </main>
  );
}
