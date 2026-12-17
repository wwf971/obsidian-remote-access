import test from 'node:test';
import assert from 'node:assert/strict';
import { GRAPH_COLUMN_WIDTH, GRAPH_ROW_HEIGHT, graphLayout, graphRelListOf, relColorOf } from './note-graph-layout.js';

const node = (nodeId, name, kind = 'topic') => ({ nodeId, name, kind });
const edge = (src, rel, dst, rank = 'i') => ({ src, rel, dst, data: { rank } });
const relById = {
	CONTAIN: { nodeId: 'CONTAIN', name: 'contains', content: { nameInverse: 'is in' } },
	COLLECT: { nodeId: 'COLLECT', name: 'collects', content: { nameInverse: 'is collected by' } },
	r1: { nodeId: 'r1', name: 'builds on', content: { nameInverse: 'is the basis of', color: '#b45309' } },
};
const GRAPH = {
	nodeList: [node('physics', 'Physics'), node('em', 'Electromagnetism'), node('optics', 'Optics'), node('maxwell', 'Maxwell', 'note'), node('reading', 'Reading list'), node('vault', 'Vault', 'vault')],
	edgeList: [
		edge('vault', 'CONTAIN', 'physics'), edge('physics', 'CONTAIN', 'em', 'i'), edge('physics', 'CONTAIN', 'optics', 'j'),
		edge('em', 'CONTAIN', 'maxwell'), edge('reading', 'COLLECT', 'maxwell'), edge('optics', 'r1', 'em'), edge('vault', 'CONTAIN', 'reading', 'k'),
	],
};

test('the center stands at the left, what it is joined to in the next column, in the order of the relationships', () => {
	const layout = graphLayout({ ...GRAPH, centerId: 'physics', relById });
	const byId = Object.fromEntries(layout.nodeList.map((one) => [one.id, one]));
	assert.equal(byId.physics.level, 0);
	// containing first (by rank), then the node it is in
	assert.deepEqual(layout.nodeList.filter((one) => one.level === 1).map((one) => one.id), ['em', 'optics', 'vault']);
	assert.equal(byId.maxwell.level, 2);
	assert.equal(byId.reading.level, 2);
	assert.equal(byId.em.x - byId.physics.x, GRAPH_COLUMN_WIDTH);
	// the first child stands on the row of its parent; the next ones under what the first holds
	assert.equal(byId.em.y, byId.physics.y);
	assert.equal(byId.maxwell.y, byId.em.y);
	assert.equal(byId.optics.y, byId.em.y + GRAPH_ROW_HEIGHT);
	assert.ok(layout.width > 2 * GRAPH_COLUMN_WIDTH && layout.height >= 3 * GRAPH_ROW_HEIGHT);
	// a side line runs level only between two rows: never at the height of a name
	const rowYSet = new Set(layout.nodeList.map((one) => one.y));
	for (const line of layout.lineList.filter((one) => !one.isTree)) {
		for (let at = 1; at < line.pointList.length; at++) {
			const [x0, y0] = line.pointList[at - 1];
			const [x1, y1] = line.pointList[at];
			if (y0 === y1 && x0 !== x1) assert.ok(!rowYSet.has(y0), `${line.id} runs level through a row`);
		}
	}
});

test('a line of the skeleton reads from the left node; one label a relationship; every other edge is a side line', () => {
	const layout = graphLayout({ ...GRAPH, centerId: 'physics', relById });
	const lineById = Object.fromEntries(layout.lineList.map((one) => [one.id, one]));
	assert.equal(lineById['physics|CONTAIN|em'].label, 'contains');
	assert.equal(lineById['physics|CONTAIN|optics'].label, '');
	// the vault contains Physics: read from Physics, "is in"
	assert.equal(lineById['vault|CONTAIN|physics'].isInverse, true);
	assert.equal(lineById['vault|CONTAIN|physics'].label, 'is in');
	// Optics builds on Electromagnetism: both are placed already, so it is a side line read from its source
	assert.equal(lineById['optics|r1|em'].isTree, false);
	assert.equal(lineById['optics|r1|em'].label, 'builds on');
	// right angles only: each segment is level or upright
	for (const line of layout.lineList) {
		for (let at = 1; at < line.pointList.length; at++) {
			const [x0, y0] = line.pointList[at - 1];
			const [x1, y1] = line.pointList[at];
			assert.ok(x0 === x1 || y0 === y1, `${line.id} has a slanted segment`);
		}
	}
});

test('the layout is a function of the graph and its center: the same twice, another from another center', () => {
	const one = graphLayout({ ...GRAPH, centerId: 'physics', relById });
	const two = graphLayout({ ...GRAPH, centerId: 'physics', relById });
	assert.deepEqual(one.nodeList.map((n) => [n.id, n.x, n.y]), two.nodeList.map((n) => [n.id, n.x, n.y]));
	const other = graphLayout({ ...GRAPH, centerId: 'maxwell', relById });
	assert.equal(other.nodeList.find((n) => n.id === 'maxwell').level, 0);
	assert.deepEqual(graphLayout({ ...GRAPH, centerId: 'nothing', relById }).nodeList, []);
});

test('the relationships of a graph, and their colors', () => {
	assert.deepEqual(graphRelListOf(GRAPH.edgeList), [{ relId: 'CONTAIN', count: 5 }, { relId: 'COLLECT', count: 1 }, { relId: 'r1', count: 1 }]);
	assert.equal(relColorOf('r1', relById), '#b45309');
	assert.equal(relColorOf('CONTAIN', relById), '#64748b');
	assert.match(relColorOf('zzz', relById), /^#[0-9a-f]{6}$/);
});
