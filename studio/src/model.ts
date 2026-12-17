import yaml from 'js-yaml';

export type WNode = { id: number; name: string; join_mode?: string; [k: string]: unknown };
export type HEdge = { id: number; label: string; sources: number[]; destinations: number[]; is_blocking: number };
export type Workflow = { nodes: WNode[]; edges: HEdge[]; [k: string]: unknown };
export type Side = 'sources' | 'destinations';

export function parseWorkflow(text: string): Workflow {
  const data = yaml.load(text) as any;
  if (!Array.isArray(data?.nodes) || !Array.isArray(data?.edges)) throw new Error("The file needs 'nodes' and 'edges' lists.");
  const ids = new Set<number>(data.nodes.map((n: WNode) => n.id));
  if (ids.size !== data.nodes.length || ![...ids].every(Number.isInteger)) throw new Error('Node IDs must be unique integers.');
  const edges: HEdge[] = data.edges.map(({ source, sources, ...e }: any) => ({
    ...e, sources: sources ?? [source], destinations: e.destinations ?? [], is_blocking: e.is_blocking ?? 1,
  }));
  if (new Set(edges.map(e => e.id)).size !== edges.length) throw new Error('Hyperedge IDs must be unique.');
  for (const e of edges)
    for (const id of [...e.sources, ...e.destinations])
      if (!ids.has(id)) throw new Error(`${e.label} refers to unknown node ${id}.`);
  return { ...data, edges };
}

export const problems = (w: Workflow) =>
  w.edges.filter(e => !e.sources.length || !e.destinations.length)
    .map(e => `${e.label} needs at least one source and one destination.`);

export function exportWorkflow(w: Workflow): string {
  const found = problems(w);
  if (found.length) throw new Error(found.join(' '));
  return yaml.dump(w, { version: undefined, noRefs: true, lineWidth: -1 } as yaml.DumpOptions);
}

export const updateEdge = (w: Workflow, id: number, change: (e: HEdge) => Partial<HEdge>): Workflow =>
  ({ ...w, edges: w.edges.map(e => (e.id === id ? { ...e, ...change(e) } : e)) });

export const connect = (w: Workflow, edgeId: number, side: Side, nodeId: number) =>
  updateEdge(w, edgeId, e => ({ [side]: [...new Set([...e[side], nodeId])] }));

export const disconnect = (w: Workflow, edgeId: number, side: Side, nodeId: number) =>
  updateEdge(w, edgeId, e => ({ [side]: e[side].filter(n => n !== nodeId) }));

// Column for each node: nodes nothing feeds start at 0, and each hop adds one.
// Breadth-first, so a node keeps its shortest depth and cycles terminate.
// A cycle with no entry point starts from its lowest-numbered node, so it still spreads across columns.
export function depths(w: Workflow): Map<number, number> {
  const next = new Map<number, number[]>();
  for (const e of w.edges) for (const s of e.sources) next.set(s, [...(next.get(s) ?? []), ...e.destinations]);
  const fed = new Set(w.edges.flatMap(e => e.destinations));
  const depth = new Map<number, number>();
  const spread = (starts: number[]) => {
    const queue = [...starts];
    for (const id of starts) depth.set(id, 0);
    for (let i = 0; i < queue.length; i++) {
      const id = queue[i];
      for (const d of next.get(id) ?? []) if (!depth.has(d)) { depth.set(d, depth.get(id)! + 1); queue.push(d); }
    }
  };
  spread(w.nodes.filter(n => !fed.has(n.id)).map(n => n.id));
  for (const n of [...w.nodes].sort((a, b) => a.id - b.id)) if (!depth.has(n.id)) spread([n.id]);
  return depth;
}

export function addEdge(w: Workflow): Workflow {
  const id = Math.max(0, ...w.edges.map(e => e.id)) + 1;
  return { ...w, edges: [...w.edges, { id, label: `HYPEREDGE_${id}`, sources: [], destinations: [], is_blocking: 1 }] };
}
