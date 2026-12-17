// The things around a topic laid out as a graph that reads from left to right: the topic one is
// in at the left, what it is joined to in the next column, what those are joined to in the next,
// each column stacked downwards. Lines have right angles only. Pure: tested by
// note-graph-layout.test.js; drawn by NoteGraph.jsx.
//
// The layout is a function of the graph and its center alone: choosing a node moves nothing.
//
//   graphLayout({ nodeList, edgeList, centerId, relById, widthOfName }) ->
//     { nodeList: [{ id, node, level, x, y, textRight }],
//       lineList: [{ id, edge, relId, isTree, isInverse, pointList: [[x, y], …], label, labelX, labelY, labelAnchor }],
//       width, height }
//
//   nodeList     [Node] of graphGet            edgeList   [Edge] of graphGet
//   relById      { relId: Node (kind rel) }    the words of a line are its relationship's
//   widthOfName  (name) -> px                  how wide a name is drawn (estimated when absent), GRAPH_NAME_WIDTH_MAX at most
//
// The skeleton is a tree: every node hangs on the node it was first reached from (containing
// first, then collecting, then the relationships a person made, then naming in a text), and a line
// of the skeleton reads from the left node to the right one: "contains", or "is in" when the edge
// runs the other way. Every other edge is a side line (dashed), read from its source, routed between
// the rows and in the lanes left of the columns, so no line runs through a name.

export const GRAPH_COLUMN_WIDTH = 290;
export const GRAPH_ROW_HEIGHT = 34;
export const GRAPH_MARK_RADIUS = 8;
export const GRAPH_PAD = 24;
// the room at the left of the first column: the lane of the side lines that end at the center
export const GRAPH_PAD_LEFT = 76;
// a name is drawn as wide as this at most (the drawing cuts it with an ellipsis)
export const GRAPH_NAME_WIDTH_MAX = 150;
const TEXT_GAP = 8;
const TRUNK_BACK = 30;
const NAME_WIDTH_MAX = GRAPH_NAME_WIDTH_MAX;

const REL_ORDER = { CONTAIN: 0, COLLECT: 1, REFER: 3 };
const relOrderOf = (relId) => REL_ORDER[relId] ?? 2;

const nameWidthEstimate = (name) => Math.min(NAME_WIDTH_MAX, String(name ?? '').length * 6.6 + 4);

export function graphLayout({ nodeList = [], edgeList = [], centerId = '', relById = {}, widthOfName = nameWidthEstimate }) {
	const nodeById = new Map(nodeList.map((node) => [node.nodeId, node]));
	if (!nodeById.has(centerId)) return { nodeList: [], lineList: [], width: 0, height: 0 };
	const edgeUsedList = edgeList.filter((edge) => nodeById.has(edge.src) && nodeById.has(edge.dst));
	// what each node is joined to, in the order its lines are drawn: by relationship, then by rank, then by name
	const joinListById = new Map(nodeList.map((node) => [node.nodeId, []]));
	for (const edge of edgeUsedList) {
		joinListById.get(edge.src).push({ edge, otherId: edge.dst, isInverse: false });
		joinListById.get(edge.dst).push({ edge, otherId: edge.src, isInverse: true });
	}
	const joinCompare = (a, b) => relOrderOf(a.edge.rel) - relOrderOf(b.edge.rel)
		|| Number(a.isInverse) - Number(b.isInverse)
		|| (a.edge.rel < b.edge.rel ? -1 : a.edge.rel > b.edge.rel ? 1 : 0)
		|| String(a.edge.data?.rank ?? '').localeCompare(String(b.edge.data?.rank ?? ''))
		|| String(nodeById.get(a.otherId).name).localeCompare(String(nodeById.get(b.otherId).name))
		|| (a.otherId < b.otherId ? -1 : 1);
	for (const joinList of joinListById.values()) joinList.sort(joinCompare);

	// the skeleton: breadth first from the center
	const levelById = new Map([[centerId, 0]]);
	const childListById = new Map();
	const treeEdgeSet = new Set();
	const queue = [centerId];
	for (let at = 0; at < queue.length; at++) {
		const id = queue[at];
		const childList = [];
		for (const join of joinListById.get(id)) {
			if (levelById.has(join.otherId)) continue;
			levelById.set(join.otherId, levelById.get(id) + 1);
			treeEdgeSet.add(join.edge);
			childList.push(join);
			queue.push(join.otherId);
		}
		childListById.set(id, childList);
	}

	// rows: a leaf takes the next row; a node with children stands on the row of its first child
	// (so its first line runs straight), and what it holds hangs under that row
	const rowById = new Map();
	let rowNext = 0;
	const rowAssign = (id) => {
		const childList = childListById.get(id) ?? [];
		if (childList.length === 0) {
			rowById.set(id, rowNext);
			rowNext += 1;
			return;
		}
		rowById.set(id, rowNext);
		for (const child of childList) rowAssign(child.otherId);
	};
	rowAssign(centerId);

	const xOf = (level) => GRAPH_PAD_LEFT + GRAPH_MARK_RADIUS + level * GRAPH_COLUMN_WIDTH;
	const yOf = (row) => GRAPH_PAD + GRAPH_ROW_HEIGHT / 2 + row * GRAPH_ROW_HEIGHT;
	const placedList = [...levelById.keys()].map((id) => {
		const node = nodeById.get(id);
		const x = xOf(levelById.get(id));
		const y = yOf(rowById.get(id));
		return { id, node, level: levelById.get(id), x, y, textRight: x + GRAPH_MARK_RADIUS + TEXT_GAP + Math.min(NAME_WIDTH_MAX, widthOfName(node.name)) };
	});
	const placedById = new Map(placedList.map((one) => [one.id, one]));

	const relWordOf = (relId, isInverse) => {
		const rel = relById[relId];
		if (!rel) return relId.toLowerCase();
		return isInverse ? (rel.content?.nameInverse || `${rel.name} (the other way)`) : rel.name;
	};

	const lineList = [];
	// the lines of the skeleton: from the words of the left node, a trunk a little before the right
	// column, then into the mark of the right node. The children of one relationship (one way) share a
	// trunk and one label, at the row of the first of them; a second relationship of the same node
	// takes a trunk of its own, a step further left
	for (const [id, childList] of childListById) {
		const from = placedById.get(id);
		let groupIndex = -1;
		let groupKey = '';
		for (const child of childList) {
			const to = placedById.get(child.otherId);
			const key = `${child.edge.rel}:${child.isInverse ? 'in' : 'out'}`;
			const isFirst = key !== groupKey;
			if (isFirst) {
				groupKey = key;
				groupIndex += 1;
			}
			const trunkX = to.x - GRAPH_MARK_RADIUS - TRUNK_BACK + 4 - groupIndex * 7;
			const startX = from.textRight + 4;
			const pointList = to.y === from.y
				? [[startX, from.y], [to.x - GRAPH_MARK_RADIUS - 2, to.y]]
				: [[startX, from.y], [trunkX, from.y], [trunkX, to.y], [to.x - GRAPH_MARK_RADIUS - 2, to.y]];
			lineList.push({
				id: `${child.edge.src}|${child.edge.rel}|${child.edge.dst}`, edge: child.edge, relId: child.edge.rel, isTree: true, isInverse: child.isInverse, pointList,
				label: isFirst ? relWordOf(child.edge.rel, child.isInverse) : '',
				labelX: trunkX - 5, labelY: to.y - 5, labelAnchor: 'end',
			});
		}
	}
	// every other edge: a side line that never runs through a name. it leaves its source downwards,
	// runs level between two rows (where no words stand), goes up or down in the lane left of the
	// column of its target (where the names of the column before have ended), and enters its target
	// from below. lines that share a way stand a few pixels apart
	let sideIndex = 0;
	for (const edge of edgeUsedList) {
		if (treeEdgeSet.has(edge)) continue;
		const from = placedById.get(edge.src);
		const to = placedById.get(edge.dst);
		if (!from || !to) continue;
		const apart = ((sideIndex % 3) - 1) * 3;
		const laneX = to.x - GRAPH_MARK_RADIUS - TRUNK_BACK - 14 - (sideIndex % 4) * 5;
		const yFrom = from.y + GRAPH_ROW_HEIGHT / 2 + apart;
		const yTo = to.y + GRAPH_ROW_HEIGHT / 2 + apart;
		sideIndex += 1;
		const isLeftward = laneX < from.x;
		lineList.push({
			id: `${edge.src}|${edge.rel}|${edge.dst}`, edge, relId: edge.rel, isTree: false, isInverse: false,
			pointList: [[from.x, from.y + GRAPH_MARK_RADIUS + 3], [from.x, yFrom], [laneX, yFrom], [laneX, yTo], [to.x, yTo], [to.x, to.y + GRAPH_MARK_RADIUS + 4]],
			label: relWordOf(edge.rel, false), labelX: from.x + (isLeftward ? -10 : 10), labelY: yFrom - 2, labelAnchor: isLeftward ? 'end' : 'start',
		});
	}

	const levelMax = Math.max(...placedList.map((one) => one.level));
	return {
		nodeList: placedList,
		lineList,
		width: xOf(levelMax) + GRAPH_MARK_RADIUS + TEXT_GAP + GRAPH_NAME_WIDTH_MAX + GRAPH_PAD,
		height: GRAPH_PAD * 2 + Math.max(1, rowNext) * GRAPH_ROW_HEIGHT,
	};
}

// the relationships a graph uses: [{ relId, count }], containing first
export function graphRelListOf(edgeList = []) {
	const countById = new Map();
	for (const edge of edgeList) countById.set(edge.rel, (countById.get(edge.rel) ?? 0) + 1);
	return [...countById.entries()].map(([relId, count]) => ({ relId, count })).sort((a, b) => relOrderOf(a.relId) - relOrderOf(b.relId) || (a.relId < b.relId ? -1 : 1));
}

// the color of a relationship's lines: its own when it has one, else one of a few by its place
const REL_COLOR = { CONTAIN: '#64748b', COLLECT: '#0f766e', REFER: '#7c3aed' };
const REL_COLOR_LIST = ['#b45309', '#be185d', '#1d4ed8', '#4d7c0f', '#a21caf', '#0e7490'];

export function relColorOf(relId, relById = {}) {
	const own = relById[relId]?.content?.color;
	if (own) return own;
	if (REL_COLOR[relId]) return REL_COLOR[relId];
	let sum = 0;
	for (const char of String(relId)) sum = (sum * 31 + char.charCodeAt(0)) % 9973;
	return REL_COLOR_LIST[sum % REL_COLOR_LIST.length];
}
