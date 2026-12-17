import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { addEdge, connect, depths, disconnect, exportWorkflow, parseWorkflow } from '../src/model.ts';

const wf = parseWorkflow(readFileSync(new URL('../src/sample.yaml', import.meta.url), 'utf8'));

test('parses the sample', () => {
  assert.equal(wf.nodes.length, 6);
  assert.deepEqual(wf.edges.map(e => [e.sources, e.destinations]), [[[0, 1], [4, 5]], [[2, 3], [4, 5]]]);
});
test('export round-trips', () => assert.deepEqual(parseWorkflow(exportWorkflow(wf)), wf));
test('edits connections', () => {
  const next = connect(disconnect(wf, 1, 'sources', 1), 2, 'sources', 1);
  assert.deepEqual(next.edges.map(e => e.sources), [[0], [2, 3, 1]]);
});
test('blocks export of an empty hyperedge', () => assert.throws(() => exportWorkflow(addEdge(wf))));
test('places the sample in two columns', () => {
  const d = depths(wf);
  assert.deepEqual([0, 1, 2, 3, 4, 5].map(id => d.get(id)), [0, 0, 0, 0, 1, 1]);
});
test('a cycle with no entry point spreads across columns', () => {
  const ring = parseWorkflow(`nodes:\n  - {id: 0, name: A}\n  - {id: 1, name: B}\n  - {id: 2, name: C}\nedges:\n  - {id: 1, label: AB, sources: [0], destinations: [1]}\n  - {id: 2, label: BC, sources: [1], destinations: [2]}\n  - {id: 3, label: CA, sources: [2], destinations: [0]}\n`);
  const d = depths(ring);
  assert.deepEqual([0, 1, 2].map(id => d.get(id)), [0, 1, 2]);
});
test('a feedback loop gets finite columns', () => {
  const loop = parseWorkflow(`nodes:\n  - {id: 0, name: A}\n  - {id: 1, name: B}\n  - {id: 2, name: C}\nedges:\n  - {id: 1, label: START, sources: [0], destinations: [1]}\n  - {id: 2, label: MID, sources: [1], destinations: [2]}\n  - {id: 3, label: BACK, sources: [2], destinations: [1]}\n`);
  const d = depths(loop);
  assert.deepEqual([0, 1, 2].map(id => d.get(id)), [0, 1, 2]);
});
