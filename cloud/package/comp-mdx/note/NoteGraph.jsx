import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { ArrowRight } from 'lucide-react';
import { Box, Button, CircularProgress, ToggleButton, ToggleButtonGroup, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { KIND_NOTE, KIND_TOPIC, KIND_VAULT, kindWordOf } from './note-format.js';
import { GRAPH_MARK_RADIUS, GRAPH_NAME_WIDTH_MAX, graphLayout, graphRelListOf, relColorOf } from './note-graph-layout.js';
import { KindIcon, MetaRows, TimeText } from './NoteBlocks.jsx';
import { PathBar } from './NoteTopic.jsx';

// The graph view of a vault (../../doc/README.md#the-graph): the things around the topic one is
// in, drawn as marks with their names beside them and joined by lines with right angles. Each
// relationship is a kind of line with its own color and its words; its chip says whether the graph
// follows it. A press chooses a thing and says what it is; entering it goes there, and the graph is then
// drawn around it. Choosing moves nothing: where a thing stands follows from the graph alone
// (note-graph-layout.js).

const NAME_FONT = '13px system-ui, -apple-system, "Segoe UI", sans-serif';
const NAME_WIDTH_MAX = GRAPH_NAME_WIDTH_MAX;
let measureContext = null;

function nameWidthOf(name) {
	if (typeof document === 'undefined') return String(name ?? '').length * 6.6;
	if (!measureContext) {
		measureContext = document.createElement('canvas').getContext('2d');
		measureContext.font = NAME_FONT;
	}
	return measureContext.measureText(String(name ?? '')).width;
}

// a name as wide as its room at most, ending in … when it is cut
function nameFit(name) {
	const text = String(name ?? '');
	if (nameWidthOf(text) <= NAME_WIDTH_MAX) return text;
	let cut = text;
	while (cut.length > 1 && nameWidthOf(`${cut}…`) > NAME_WIDTH_MAX) cut = cut.slice(0, -1);
	return `${cut}…`;
}

const DEPTH_MODE_LIST = [
	{ value: 'topic', label: 'Topics', says: 'The topics alone' },
	{ value: 'note', label: 'Topics and notes', says: 'The notes of each topic too' },
];

const GraphInfo = observer(function GraphInfo({ store, node }) {
	if (!node) {
		return (
			<aside className="wn-graph-info">
				<Typography variant="subtitle2">Nothing chosen</Typography>
				<Typography variant="body2" color="text.secondary">Press a thing of the graph to see what it is. Press it twice to go there: the graph is then drawn around it.</Typography>
			</aside>
		);
	}
	const isHere = node.nodeId === store.graph.centerId;
	return (
		<aside className="wn-graph-info">
			<div className="wn-graph-info-name"><KindIcon node={node} size={16} /><Typography variant="subtitle2" sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>{node.name}</Typography></div>
			<Typography variant="caption" color="text.secondary">{kindWordOf(node.kind)} · version {node.version} · changed <TimeText ms={node.timeChangedMs} /></Typography>
			{node.content?.says ? <Typography variant="body2">{node.content.says}</Typography> : null}
			{node.kind === KIND_NOTE && node.content?.brief ? <Typography variant="body2" color="text.secondary" className="wn-graph-info-brief">{node.content.brief}</Typography> : null}
			{Object.keys(node.meta ?? {}).length ? <MetaRows meta={node.meta} /> : null}
			<Button size="small" variant="contained" startIcon={<ArrowRight size={14} />} disabled={isHere && node.kind !== KIND_NOTE} onClick={() => store.nodeGo(node)}>
				{node.kind === KIND_NOTE ? 'Open the note' : isHere ? 'You are here' : 'Go there'}
			</Button>
		</aside>
	);
});

export const GraphView = observer(function GraphView({ store }) {
	const { graph } = store;
	const relById = store.relById;
	const layout = useMemo(() => graphLayout({ nodeList: graph.nodeList, edgeList: graph.edgeList, centerId: graph.centerId, relById, widthOfName: (name) => Math.min(NAME_WIDTH_MAX, nameWidthOf(name)) }),
		[graph.nodeList, graph.edgeList, graph.centerId, relById]);
	// a chip a relationship of the vault: the graph follows those switched on, and says how many lines
	// of each it drew
	const relList = useMemo(() => {
		const countById = Object.fromEntries(graphRelListOf(graph.edgeList).map((one) => [one.relId, one.count]));
		return store.relList.map((rel) => ({ relId: rel.nodeId, count: countById[rel.nodeId] ?? 0 }));
	}, [graph.edgeList, store.relList]);
	const selected = layout.nodeList.find((one) => one.id === graph.selectedId)?.node ?? null;
	const isNear = (line) => graph.selectedId && (line.edge.src === graph.selectedId || line.edge.dst === graph.selectedId);
	return (
		<div className="wn-graph">
			<div className="wn-graph-bar">
				<PathBar store={store} nodeList={store.pathList} />
				<Box sx={{ flex: 1 }} />
				<ToggleButtonGroup size="small" exclusive value={graph.isNoteIncluded ? 'note' : 'topic'} aria-label="What the graph shows"
					onChange={(event, next) => { if (next) store.graphOptionSet({ isNoteIncluded: next === 'note' }); }}>
					{DEPTH_MODE_LIST.map((mode) => <ToggleButton key={mode.value} value={mode.value} title={mode.says} sx={{ height: '26px !important', textTransform: 'none' }}>{mode.label}</ToggleButton>)}
				</ToggleButtonGroup>
				<span className="wn-graph-depth" title="How many steps away from the topic one is in a thing may be">
					<span>Steps</span>
					<NumberField value={graph.depth} onChange={(value) => store.graphOptionSet({ depth: Math.max(1, Math.min(4, Math.round(Number(value) || 1))) })} min={1} max={4} step={1} ariaLabel="How many steps away a thing may be" sx={{ width: 104 }} />
				</span>
			</div>
			<div className="wn-graph-rels" role="group" aria-label="The relationships drawn">
				{relList.map(({ relId, count }) => {
					const isOff = graph.relIdOffList.includes(relId);
					const color = relColorOf(relId, relById);
					return (
						<button type="button" key={relId} className="wn-graph-rel" data-off={isOff ? '' : undefined} aria-pressed={!isOff} style={{ '--wn-rel': color }}
							title={`${relById[relId]?.content?.says || relById[relId]?.name || relId}. Press to ${isOff ? 'follow it: what it reaches is drawn too' : 'leave it out'}`} onClick={() => store.graphRelToggle(relId)}>
							<span className="wn-graph-rel-line" aria-hidden="true" /><span>{relById[relId]?.name ?? relId.toLowerCase()}</span>{isOff ? null : <span className="wn-block-count">{count}</span>}
						</button>
					);
				})}
				{graph.isMore ? <span className="wn-graph-more">More things are near: only the first 300 are drawn. Go to a topic to see what is around it.</span> : null}
			</div>
			<div className="wn-graph-body">
				<div className="wn-graph-canvas">
					{graph.state === 'loading' ? <div className="wn-stage"><CircularProgress size={18} /><Typography variant="body2" color="text.secondary">Reading what is around…</Typography></div> : null}
					{graph.state === 'error' ? <div className="wn-stage"><Typography variant="body2" color="error">{graph.message}</Typography><Button size="small" variant="outlined" onClick={() => void store.graphRead()}>Try again</Button></div> : null}
					{graph.state === 'ready' ? (
						<svg width={layout.width} height={layout.height} role="img" aria-label="The things around the topic one is in, and how they are joined" onClick={() => store.graphSelect('')}>
							<defs>
								{relList.map(({ relId }) => (
									<marker key={relId} id={`wn-arrow-${relId}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
										<path d="M0 0.8 7 4 0 7.2z" fill={relColorOf(relId, relById)} />
									</marker>
								))}
							</defs>
							{/* drawn last to first: where the lines of a node share their first stretch, its first relationship lies on top */}
							{[...layout.lineList].reverse().map((line) => {
								const color = relColorOf(line.relId, relById);
								// an arrow where the line enters the target of its edge. a line of the skeleton read the other way
								// ("is in") has none: its words say which way it reads, from the left node to the right one
								const marker = `url(#wn-arrow-${line.relId})`;
								return (
									<g key={line.id} className="wn-graph-line" data-near={isNear(line) ? '' : undefined} data-dim={graph.selectedId && !isNear(line) ? '' : undefined}>
										<polyline points={line.pointList.map((point) => point.join(',')).join(' ')} fill="none" stroke={color} strokeDasharray={line.isTree ? undefined : '4 3'}
											markerEnd={line.isInverse ? undefined : marker} />
										{line.label ? <text x={line.labelX} y={line.labelY} textAnchor={line.labelAnchor} fill={color} className="wn-graph-label">{line.label}</text> : null}
									</g>
								);
							})}
							{layout.nodeList.map(({ id, node, x, y }) => (
								<g key={id} className="wn-graph-node" data-kind={node.kind} data-center={id === graph.centerId ? '' : undefined} data-selected={id === graph.selectedId ? '' : undefined}
									onClick={(event) => { event.stopPropagation(); store.graphSelect(id); }} onDoubleClick={(event) => { event.stopPropagation(); store.nodeGo(node); }}>
									<title>{`${kindWordOf(node.kind)} “${node.name}”`}</title>
									<circle cx={x} cy={y} r={GRAPH_MARK_RADIUS + 2} className="wn-graph-mark" />
									<g transform={`translate(${x - 6.5}, ${y - 6.5})`} className="wn-graph-icon"><KindIcon node={node} size={13} /></g>
									<text x={x + GRAPH_MARK_RADIUS + 8} y={y} dominantBaseline="central" className="wn-graph-name">{nameFit(node.name)}</text>
								</g>
							))}
						</svg>
					) : null}
				</div>
				<GraphInfo store={store} node={selected} />
			</div>
		</div>
	);
});

export const GRAPH_KIND_LIST = Object.freeze([KIND_VAULT, KIND_TOPIC, KIND_NOTE]);
