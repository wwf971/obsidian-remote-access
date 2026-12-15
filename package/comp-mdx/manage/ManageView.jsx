import { useEffect, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { AlertTriangle, BookOpen, Clock, Cpu, Database, Eraser, FileText, Folder, FolderTree, HardDrive, Link2, Monitor, Pencil, Plus, RefreshCw, Search, Server, Terminal, Trash2, Waypoints } from 'lucide-react';
import { timeTextDisplay } from '@wwf971/react-doc';
import { Box, Button, CircularProgress, IconButton, LinearProgress, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { ActionButton, DataTable, Empty, Page, RowActions, Section, StatusChip, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { DeskBar, DeskBarDivider, DeskBarSpace } from '@wwf971/react-comp-misc/mui/desk';
import { FactTile, FactTileGrid } from '@wwf971/react-comp-misc/mui/FactTile.jsx';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { PanelSplit } from '@wwf971/react-comp-misc/mui/PanelSplit.jsx';
import { StatusBar } from '@wwf971/react-comp-misc/mui/StatusBar.jsx';
import { TreeView } from '@wwf971/react-comp-misc/mui/TreeView.jsx';
import { PublicLinkPanel } from '@react-doc-package/public-link/comp-mdx/link/PublicLinkPanel.jsx';
import { PublicLinkStore } from '@react-doc-package/public-link/comp-mdx/link/PublicLinkStore.js';
import '@react-doc-package/public-link/comp-mdx/link/PublicLink.css';
import { vaultLinkApiBuild } from '../vault/obsidian-api.js';
import { countTextOf, refusalOf, scanSaysOf, sizeTextOf } from '../vault/vault-format.js';
import { sharedUrlBuild } from '../vault/vault-nav.js';
import { VaultShell } from '../vault/VaultReader.jsx';
import {
	CACHE_SIZE_MAX_MB_RANGE, CACHE_TTL_HOUR_RANGE, CONTENT_CHAR_MAX, CONTENT_CHAR_MIN, PLACE_AGENT, PLACE_VAULT, accessLineOf, agentSaysOf, agentStateRead, cacheWhyOf,
	durationHourTextOf, managePlaceBuild, runModeTextOf, scanFractionOf, settingWhyOf, vaultCountTileListOf, vaultMountReadOnlyOf,
} from './manage-format.js';
import { DIALOG_MOUNT, DIALOG_PLACE, DIALOG_REMOVE, DIALOG_RENAME, SIDE_WIDTH_DEFAULT } from './ManageStore.js';
import { ManageDialog } from './ManageDialog.jsx';

// The portal Manage drawn (../../doc/README.md#the-portal-manage): the agents of the account and the
// vaults each reads, as a tree at the left (an agent a folder of its vaults, each thing once) and the
// place shown at the right:
//
//   ┌ bar ─ [switcher] Manage ─────────────────────────────── [Read the vaults] [account] ┐
//   ├ agents and their vaults ┬ the overview | an agent | a vault ─────────────────────────┤
//   │ ▾ raspi 5   ● online    │ its head: name, state, what is done to it                  │
//   │     Notes              │ its parts, each a section                                   │
//   │ ▸ NAS box   ○ away     │                                                             │
//   ├─────────────────────────┴─────────────────────────────────────────────────────────────┤
//   │ what the last change was told                                                    [↻] │
//   └───────────────────────────────────────────────────────────────────────────────────────┘
//
// Every form is a dialog (ManageDialog.jsx); a click on a row enters what it names.

const TILE_ICON_BY_ID = { note: <FileText size={18} />, dir: <Folder size={18} />, link: <Waypoints size={18} />, index: <Search size={18} /> };
const plural = (count, word, words = `${word}s`) => `${countTextOf(count)} ${Number(count) === 1 ? word : words}`;
const timeText = (ms) => (ms ? timeTextDisplay(new Date(Number(ms))) : '');
const toneColor = { success: 'success', warning: 'warning', error: 'error', info: 'info' };

function AgentChip({ agent }) {
	const says = agentSaysOf(agent);
	return <Tooltip title={says.says}><span><StatusChip status={says.label} label={says.label} color={toneColor[says.tone] ?? 'default'} /></span></Tooltip>;
}

function ScanLine({ vault, isWide = false }) {
	const says = scanSaysOf(vault?.state?.scan);
	const fraction = scanFractionOf(says);
	return (
		<Box className="obr-scan-line" sx={isWide ? { maxWidth: 520 } : undefined}>
			<Typography variant="body2" component="span" color={says.isFailed ? 'error' : says.isRunning ? 'text.primary' : 'text.secondary'} noWrap title={says.detail || says.label}>
				{says.label}{says.detail ? `: ${says.detail}` : ''}
			</Typography>
			{says.isRunning ? <LinearProgress variant={fraction === null ? 'indeterminate' : 'determinate'} value={fraction === null ? undefined : Math.round(fraction * 100)} sx={{ height: 4, borderRadius: 2 }} /> : null}
		</Box>
	);
}

// ------------------------------------------------------------------------ the side

const ManageSide = observer(function ManageSide({ store }) {
	const place = store.place;
	const selectedId = place.kind ? managePlaceBuild(place.kind, place.id) : null;
	const menuOf = (item) => {
		if (item.kind === PLACE_AGENT) {
			const agent = item.thing;
			const isHolding = store.vaultListOfAgent(agent.agentId).length > 0;
			return [
				{ label: 'Install…', onClick: () => void store.installOpen(agent.agentId) },
				{ label: 'Rename…', onClick: () => store.dialogOpen({ kind: DIALOG_RENAME, placeKind: PLACE_AGENT, id: agent.agentId, name: agent.name }) },
				'divider',
				{ label: isHolding ? 'Remove (bind or remove its vaults first)' : 'Remove…', isDisabled: isHolding, color: 'error', onClick: () => store.dialogOpen({ kind: DIALOG_REMOVE, placeKind: PLACE_AGENT, id: agent.agentId, name: agent.name }) },
			];
		}
		const vault = item.thing;
		return [
			{ label: 'Scan now', onClick: () => void store.vaultScan(vault.vaultId) },
			{ label: 'Rename…', onClick: () => store.dialogOpen({ kind: DIALOG_RENAME, placeKind: PLACE_VAULT, id: vault.vaultId, name: vault.name }) },
			'divider',
			{ label: 'Remove…', color: 'error', onClick: () => store.dialogOpen({ kind: DIALOG_REMOVE, placeKind: PLACE_VAULT, id: vault.vaultId, name: vault.name }) },
		];
	};
	return (
		<Box sx={{ display: 'flex', flexDirection: 'column', flex: '1 1 auto', minHeight: 0, borderRight: 1, borderColor: 'divider', bgcolor: 'var(--obr-ground-side)' }}>
			<Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 1.25, py: 0.75, flex: 'none' }}>
				<Button size="small" variant="text" startIcon={<FolderTree size={14} />} onClick={() => store.placeGo()} sx={{ fontWeight: place.kind ? 400 : 600, justifyContent: 'flex-start', flex: 1 }}>Agents and vaults</Button>
			</Box>
			<Box sx={{ flex: '1 1 0', minHeight: 0, overflow: 'auto', overscrollBehaviorY: 'contain', display: 'flex', flexDirection: 'column' }}>
				{store.treeItemList.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>No agent yet.</Typography> : (
					<TreeView
						label="The agents and the vaults each reads"
						itemList={store.treeItemList}
						selectedId={selectedId}
						onOpen={store.treeOpen}
						onFolderOpen={store.treeOpen}
						foldedIdList={store.treeFoldedIdList}
						onFoldedChange={store.treeFoldedSet}
						iconOf={(item) => (item.kind === PLACE_AGENT ? <Server size={14} /> : <BookOpen size={14} />)}
						noteOf={(item) => (item.kind === PLACE_AGENT ? agentSaysOf(item.thing).label.toLowerCase() : (scanSaysOf(item.thing.state?.scan).isRunning ? 'scanning' : ''))}
						isDimmedOf={(item) => item.kind === PLACE_AGENT && !item.thing.isOnline}
						menuOf={menuOf}
						spaceMenuOf={() => [
							{ label: 'Add an agent', onClick: () => void store.agentAdd() },
							{ label: 'Add a vault…', isDisabled: store.agentList.length === 0, onClick: () => store.vaultAddOpen() },
						]}
						sx={{ flex: '1 0 auto' }}
					/>
				)}
			</Box>
		</Box>
	);
});

// ---------------------------------------------------------------------- the overview

const ManageOverview = observer(function ManageOverview({ store }) {
	const agentRowList = store.agentList.map((agent) => ({ ...agent, vaultNameList: store.vaultListOfAgent(agent.agentId).map((vault) => vault.name) }));
	const isAddVaultWhy = store.agentList.length === 0 ? 'A vault is read by an agent: add an agent first, and install it on the machine that reaches the folder.' : '';
	return (
		<Page title="Agents and vaults" lead="A local agent runs on a machine at home and reads the vaults it is given: a folder of notes on that machine, on a share it mounted, or on a network place it asks by smb requests. What a vault holds is kept here, so it is read even while its agent is away."
			action={(
				<>
					<ActionButton variant="outlined" icon={<Plus size={14} />} disabled={Boolean(store.busy)} disabledWhy="Another change is running." onClick={() => void store.agentAdd()}>Add agent</ActionButton>
					<ActionButton variant="contained" icon={<Plus size={14} />} disabled={Boolean(isAddVaultWhy)} disabledWhy={isAddVaultWhy} onClick={() => store.vaultAddOpen()}>Add vault…</ActionButton>
				</>
			)}>
			<Section title="Agents">
				<DataTable
					tableId="obsidian-remote-agent" rowList={agentRowList} rowKey={(row) => row.agentId} onRowClick={(row) => store.placeGo(PLACE_AGENT, row.agentId)}
					empty="No agent yet. Add one, then install it on a machine at home."
					columnList={[
						{ key: 'name', title: 'Agent', isNoWrap: true, render: (row) => <Typography variant="body2" fontWeight={600}>{row.name}</Typography> },
						{ key: 'state', title: 'State', isNoWrap: true, render: (row) => <AgentChip agent={row} /> },
						{ key: 'machine', title: 'Machine', render: (row) => agentStateRead(row.state).hostName || '–' },
						{ key: 'vault', title: 'Vaults it reads', render: (row) => (row.vaultNameList.length ? row.vaultNameList.join(', ') : '–') },
						{ key: 'seen', title: 'Last heard', isNoWrap: true, widthSample: '2026-12-14 21:30 +09', render: (row) => timeText(row.timeSeenMs) || 'never' },
					]}
				/>
			</Section>
			<Section title="Vaults">
				<DataTable
					tableId="obsidian-remote-vault" rowList={store.vaultList} rowKey={(row) => row.vaultId} onRowClick={(row) => store.placeGo(PLACE_VAULT, row.vaultId)}
					empty="No vault yet."
					columnList={[
						{ key: 'name', title: 'Vault', isNoWrap: true, render: (row) => <Typography variant="body2" fontWeight={600}>{row.name}</Typography> },
						{ key: 'agent', title: 'Read by', isNoWrap: true, render: (row) => store.agentGet(row.agentId)?.name ?? '–' },
						{ key: 'note', title: 'Notes', isNum: true, render: (row) => countTextOf(row.state?.count?.note) },
						{ key: 'link', title: 'Links', isNum: true, render: (row) => countTextOf(row.state?.count?.link) },
						{ key: 'scan', title: 'Scan', widthSample: 'Writing what changed (3 of 4): 12,000 of 30,000', render: (row) => <ScanLine vault={row} /> },
					]}
				/>
			</Section>
		</Page>
	);
});

// ------------------------------------------------------------------------- an agent

// the asset cache of an agent: what it holds, how long and how much it keeps (a draft, saved once), emptied
const AgentCache = observer(function AgentCache({ store, agent, awayWhy, busyWhy }) {
	const cache = store.agentCacheOf(agent.agentId);
	const draft = store.cacheDraftGet(agent.agentId);
	const isDirty = store.cacheIsDirty(agent.agentId);
	const why = cacheWhyOf(draft);
	const emptyWhy = cache.entryCount === 0 ? 'The cache holds nothing.' : '';
	if (!cache.isKnown) return null;
	return (
		<Section title="Cache of files"
			lead="The pictures and files a page asked for are kept on the disk of the agent, so they are not read from the share again while they did not change there. A file is read again when it expires; the agent removes what expired every hour, and the least used first when the cache is full. A note or a picture is read again from the share at once by its ↻ in the portal Vault."
			action={<ActionButton variant="outlined" icon={<Trash2 size={14} />} disabled={Boolean(awayWhy || busyWhy || emptyWhy)} disabledWhy={awayWhy || busyWhy || emptyWhy} onClick={() => void store.cacheClear(agent.agentId)}>Empty the cache</ActionButton>}>
			<FactTileGrid columnCount={3}>
				<FactTile icon={<Database size={18} />} caption="Holds" main={`${countTextOf(cache.entryCount)} file${cache.entryCount === 1 ? '' : 's'}`} sub={sizeTextOf(cache.byteCount)} />
				<FactTile icon={<Clock size={18} />} caption="Keeps a file" main={durationHourTextOf(cache.ttlHour)} sub={`at most ${sizeTextOf(cache.sizeMaxMb * 1024 * 1024)} in all`} />
				<FactTile icon={<Eraser size={18} />} caption="Last cleaned" main={cache.timeCleanLastMs ? timeText(cache.timeCleanLastMs) : 'not yet'} sub="what expired removed" />
			</FactTileGrid>
			<Box className="obr-setting" sx={{ mt: 1.5 }}>
				<Box className="obr-setting-row">
					<Box><Typography variant="body2" fontWeight={600}>How long and how much</Typography><Typography variant="caption" color="text.secondary">A file kept longer is read from the share less often; changes on the share are always seen by their time and size.</Typography></Box>
					<Box sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
						<NumberField value={draft.ttlHour} onChange={(value) => store.cacheDraftSet(agent.agentId, { ttlHour: Number(value) })} min={CACHE_TTL_HOUR_RANGE[0]} max={CACHE_TTL_HOUR_RANGE[1]} step={1} ariaLabel="Hours a file is kept" disabled={Boolean(awayWhy)} disabledWhy={awayWhy} sx={{ width: 110 }} />
						<Typography variant="caption" color="text.secondary">hours, at most</Typography>
						<NumberField value={draft.sizeMaxMb} onChange={(value) => store.cacheDraftSet(agent.agentId, { sizeMaxMb: Number(value) })} min={CACHE_SIZE_MAX_MB_RANGE[0]} max={CACHE_SIZE_MAX_MB_RANGE[1]} step={256} ariaLabel="Megabytes the cache holds at most" disabled={Boolean(awayWhy)} disabledWhy={awayWhy} sx={{ width: 120 }} />
						<Typography variant="caption" color="text.secondary">MB</Typography>
					</Box>
				</Box>
				<Box sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'flex-end', pt: 1 }}>
					<Typography variant="caption" color={why ? 'error' : 'text.secondary'} sx={{ mr: 'auto' }}>{why || (isDirty ? 'Not saved' : 'No changes')}</Typography>
					<Button size="small" variant="text" disabled={!isDirty} onClick={() => store.cacheDraftCancel(agent.agentId)}>Cancel</Button>
					<ActionButton size="small" variant="contained" disabled={!isDirty || Boolean(why) || Boolean(store.busy) || Boolean(awayWhy)} disabledWhy={why || awayWhy || (store.busy ? 'Another change is running.' : 'Nothing was changed.')} onClick={() => void store.cacheSave(agent.agentId)}>Save</ActionButton>
				</Box>
			</Box>
		</Section>
	);
});

const ManageAgent = observer(function ManageAgent({ store, agent }) {
	const state = agentStateRead(store.agentStateOf(agent.agentId));
	const detail = store.agentDetailById[agent.agentId];
	const vaultList = store.vaultListOfAgent(agent.agentId);
	const awayWhy = agent.isOnline ? '' : 'The agent is away: what it knows is changed while it answers.';
	const mountWhy = awayWhy || (!state.capabilityMount.isSupported ? state.capabilityMount.why || 'This agent cannot mount shares.' : state.locationList.length === 0 ? 'A share is mounted from a network place: add a place first.' : '');
	const busyWhy = store.busy ? 'Another change is running.' : '';
	return (
		<Page title={agent.name} badge={<AgentChip agent={agent} />}
			sub={<Typography variant="body2" color="text.secondary">A local agent{state.hostName ? ` on ${state.hostName}` : ''}{agent.timeSeenMs ? `, last heard ${timeText(agent.timeSeenMs)}` : ''}</Typography>}
			action={(
				<>
					<Tooltip title="Rename"><IconButton size="small" aria-label="Rename the agent" onClick={() => store.dialogOpen({ kind: DIALOG_RENAME, placeKind: PLACE_AGENT, id: agent.agentId, name: agent.name })}><Pencil size={15} /></IconButton></Tooltip>
					<ActionButton variant="outlined" icon={<Terminal size={14} />} onClick={() => void store.installOpen(agent.agentId)}>Install…</ActionButton>
					<ActionButton variant="outlined" color="error" icon={<Trash2 size={14} />} disabled={vaultList.length > 0} disabledWhy={`It reads ${vaultList.length === 1 ? 'a vault' : `${vaultList.length} vaults`}: bind ${vaultList.length === 1 ? 'it' : 'them'} to another agent, or remove ${vaultList.length === 1 ? 'it' : 'them'}, first.`}
						onClick={() => store.dialogOpen({ kind: DIALOG_REMOVE, placeKind: PLACE_AGENT, id: agent.agentId, name: agent.name })}>Remove…</ActionButton>
				</>
			)}>
			{!agent.timeSeenMs ? (
				<Section>
					<Empty>
						This agent has not connected yet. <Button size="small" onClick={() => void store.installOpen(agent.agentId)}>Install it…</Button> on the machine at home that reaches your notes.
					</Empty>
				</Section>
			) : null}
			<Section title="The machine" titleAction={detail?.state === 'loading' ? <CircularProgress size={14} /> : (
				<Tooltip title="Ask the agent again"><span><IconButton size="small" aria-label="Ask the agent again" disabled={!agent.isOnline} onClick={() => void store.agentRead(agent.agentId)}><RefreshCw size={14} /></IconButton></span></Tooltip>
			)}>
				<FactTileGrid columnCount={3}>
					<FactTile icon={<Cpu size={18} />} caption="Runs as" main={runModeTextOf(state.runMode)} sub={state.version ? `version ${state.version}` : ''} />
					<FactTile icon={<Monitor size={18} />} caption="Machine" main={state.hostName || '–'} sub={state.platform} />
					<FactTile icon={<HardDrive size={18} />} tone={state.capabilityMount.isSupported ? 'success.main' : 'text.secondary'} caption="Can mount shares" main={state.capabilityMount.isSupported ? 'Yes' : 'No'} sub={state.capabilityMount.isSupported ? 'on the machine, read only by default' : state.capabilityMount.why} title={state.capabilityMount.why} />
				</FactTileGrid>
				{detail?.state === 'error' ? <Typography variant="body2" color="error" sx={{ mt: 1 }}>{detail.message}</Typography> : null}
			</Section>
			<Section title="Network places" lead="Shares of other machines the agent may reach (a NAS), with the account it reaches them as. A password stays at the agent: it is never shown again."
				action={<ActionButton variant="outlined" icon={<Plus size={14} />} disabled={Boolean(awayWhy || busyWhy)} disabledWhy={awayWhy || busyWhy} onClick={() => store.dialogOpen({ kind: DIALOG_PLACE, agentId: agent.agentId, location: null })}>Add place…</ActionButton>}>
				<DataTable
					tableId="obsidian-remote-place" rowList={state.locationList} rowKey={(row) => row.name} empty="No network place yet."
					onRowClick={agent.isOnline ? (row) => store.dialogOpen({ kind: DIALOG_PLACE, agentId: agent.agentId, location: row }) : undefined}
					columnList={[
						{ key: 'name', title: 'Place', isNoWrap: true, render: (row) => <Typography variant="body2" fontWeight={600}>{row.name}</Typography> },
						{ key: 'share', title: 'Share', render: (row) => `//${row.host}/${row.share}` },
						{ key: 'user', title: 'Account', render: (row) => row.user || '–' },
						{
							key: 'action', title: '', widthMin: 40, render: (row) => (
								<RowActions slotList={[{ key: 'remove', node: <Tooltip title={awayWhy || 'Forget this place'}><span><IconButton size="small" aria-label={`Forget the place ${row.name}`} disabled={Boolean(awayWhy || busyWhy)} onClick={() => void store.placeRemove(agent.agentId, row.name)}><Trash2 size={14} /></IconButton></span></Tooltip> }]} />
							),
						},
					]}
				/>
			</Section>
			<Section title="Mounted shares" lead="A share of a network place mounted on the machine of the agent, as a folder of its own: a vault in it is read as fast as a disk of the machine."
				action={<ActionButton variant="outlined" icon={<HardDrive size={14} />} disabled={Boolean(mountWhy || busyWhy)} disabledWhy={mountWhy || busyWhy} onClick={() => store.dialogOpen({ kind: DIALOG_MOUNT, agentId: agent.agentId })}>Mount a share…</ActionButton>}>
				<DataTable
					tableId="obsidian-remote-mount" rowList={state.mountList} rowKey={(row) => row.name} empty="No share is mounted."
					columnList={[
						{ key: 'name', title: 'Share', isNoWrap: true, render: (row) => <Typography variant="body2" fontWeight={600}>{row.name}</Typography> },
						{ key: 'location', title: 'From the place', isNoWrap: true, render: (row) => row.location || '–' },
						{ key: 'path', title: 'On the machine at', render: (row) => row.path || '–' },
						{ key: 'mode', title: 'Mode', isNoWrap: true, widthSample: 'Read only Read and write', render: (row) => (
							<WhyDisabled why={awayWhy || busyWhy}>
								<ToggleButtonGroup size="small" exclusive value={row.isReadOnly !== false ? 'read' : 'write'} disabled={Boolean(awayWhy || busyWhy)}
									onChange={(event, next) => { if (next) void store.mountWritableSet(agent.agentId, row, next === 'write'); }} aria-label={`How ${row.name} is mounted`}>
									<ToggleButton value="read" sx={{ px: 1, py: 0.25 }}>Read only</ToggleButton>
									<ToggleButton value="write" sx={{ px: 1, py: 0.25 }}>Read and write</ToggleButton>
								</ToggleButtonGroup>
							</WhyDisabled>
						) },
						{ key: 'state', title: 'State', render: (row) => <Tooltip title={row.message || ''}><span><StatusChip status={row.state} label={row.state} color={row.state === 'mounted' ? 'success' : row.state === 'failed' ? 'error' : 'default'} /></span></Tooltip> },
						{
							key: 'action', title: '', widthMin: 40, render: (row) => (
								<RowActions slotList={[{ key: 'remove', node: <Tooltip title={awayWhy || 'Unmount it'}><span><IconButton size="small" aria-label={`Unmount ${row.name}`} disabled={Boolean(awayWhy || busyWhy)} onClick={() => void store.mountRemove(agent.agentId, row.name)}><Trash2 size={14} /></IconButton></span></Tooltip> }]} />
							),
						},
					]}
				/>
			</Section>
			<AgentCache store={store} agent={agent} awayWhy={awayWhy} busyWhy={busyWhy} />
			<Section title="Vaults it reads" action={<ActionButton variant="outlined" icon={<Plus size={14} />} onClick={() => { store.vaultAddOpen(); store.vaultAddSet({ agentId: agent.agentId }); }}>Add vault…</ActionButton>}>
				<DataTable
					tableId="obsidian-remote-agent-vault" rowList={vaultList} rowKey={(row) => row.vaultId} onRowClick={(row) => store.placeGo(PLACE_VAULT, row.vaultId)} empty="It reads no vault yet."
					columnList={[
						{ key: 'name', title: 'Vault', isNoWrap: true, render: (row) => <Typography variant="body2" fontWeight={600}>{row.name}</Typography> },
						{ key: 'access', title: 'Where it lies', render: (row) => accessLineOf(row.access) },
						{ key: 'scan', title: 'Scan', widthSample: 'Writing what changed (3 of 4): 12,000 of 30,000', render: (row) => <ScanLine vault={row} /> },
					]}
				/>
			</Section>
		</Page>
	);
});

// -------------------------------------------------------------------------- a vault

const VaultSettingForm = observer(function VaultSettingForm({ store }) {
	const draft = store.settingDraft;
	if (!draft) return null;
	const why = settingWhyOf(draft);
	const isDirty = store.isSettingDirty;
	const onOff = (value, onChange, label) => (
		<ToggleButtonGroup size="small" exclusive value={value ? 'on' : 'off'} onChange={(event, next) => { if (next) onChange(next === 'on'); }} aria-label={label}>
			<ToggleButton value="on" sx={{ px: 1.5 }}>On</ToggleButton>
			<ToggleButton value="off" sx={{ px: 1.5 }}>Off</ToggleButton>
		</ToggleButtonGroup>
	);
	const row = (label, says, control) => (
		<Box className="obr-setting-row">
			<Box sx={{ minWidth: 0 }}>
				<Typography variant="body2" fontWeight={600}>{label}</Typography>
				<Typography variant="caption" color="text.secondary">{says}</Typography>
			</Box>
			<Box sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'flex-end', flexWrap: 'wrap' }}>{control}</Box>
		</Box>
	);
	const vault = store.vaultShown;
	const mountReadOnly = vault && draft.isEditable ? vaultMountReadOnlyOf(vault, store.agentStateOf(vault.agentId)) : null;
	const agentAwayWhy = vault?.isAgentOnline ? '' : 'Its agent is away: the share is mounted again when it is back.';
	return (
		<Box className="obr-setting">
			{row('Changes', 'Read only: nothing of the vault is changed from a page. Editable: its notes and files may be moved and renamed, the links to them written anew.', (
				<ToggleButtonGroup size="small" exclusive value={draft.isEditable ? 'edit' : 'read'} onChange={(event, next) => { if (next) store.settingDraftSet({ isEditable: next === 'edit' }); }} aria-label="Changes">
					<ToggleButton value="read" sx={{ px: 1.5 }}>Read only</ToggleButton>
					<ToggleButton value="edit" sx={{ px: 1.5 }}>Editable</ToggleButton>
				</ToggleButtonGroup>
			))}
			{mountReadOnly ? (
				<Box className="obr-setting-warning" role="status">
					<AlertTriangle size={15} aria-hidden="true" />
					<Typography variant="body2" sx={{ flex: 1, minWidth: 0 }}>
						The vault lies on the share <b>{mountReadOnly.name}</b>, which its agent mounted read only: every change would be refused until it is mounted read and write.
					</Typography>
					<ActionButton size="small" variant="outlined" disabled={Boolean(agentAwayWhy || store.busy)} disabledWhy={agentAwayWhy || 'Another change is running.'}
						onClick={() => void store.mountWritableSet(vault.agentId, mountReadOnly, true)}>Mount it read and write</ActionButton>
				</Box>
			) : null}
			{row('The text of notes searchable', 'The agent indexes the text of each note, char by char, up to a number of characters: a long note is found by its beginning.', (
				<>
					{onOff(draft.isContentIndexOn, (value) => store.settingDraftSet({ isContentIndexOn: value }), 'The text of notes searchable')}
					<NumberField value={draft.contentCharMax} onChange={(value) => store.settingDraftSet({ contentCharMax: Number(value) })} min={CONTENT_CHAR_MIN} max={CONTENT_CHAR_MAX} step={1000}
						ariaLabel="Characters of a note indexed" disabled={!draft.isContentIndexOn} disabledWhy="The text of notes is not indexed." sx={{ width: 150 }} />
					<Typography variant="caption" color="text.secondary">characters</Typography>
				</>
			))}
			{row('Note texts kept here', 'A note opens at once, even while the agent is away. Off: its text is asked of the agent each time.', (
				<>
					{onOff(draft.isNoteKept, (value) => store.settingDraftSet({ isNoteKept: value }), 'Note texts kept here')}
					<NumberField value={draft.noteKeepMb} onChange={(value) => store.settingDraftSet({ noteKeepMb: Number(value) })} min={1} max={64} ariaLabel="The largest note kept, in MB" disabled={!draft.isNoteKept} disabledWhy="Note texts are not kept." sx={{ width: 110 }} />
					<Typography variant="caption" color="text.secondary">MB at most</Typography>
				</>
			))}
			{row('Scanned by itself', 'How often the agent looks at the vault again without being asked. 0: only when asked.', (
				<>
					<NumberField value={draft.scanIntervalMin} onChange={(value) => store.settingDraftSet({ scanIntervalMin: Number(value) })} min={0} max={10080} step={5} ariaLabel="Minutes between two scans" sx={{ width: 120 }} />
					<Typography variant="caption" color="text.secondary">minutes apart</Typography>
				</>
			))}
			{row('Left out', 'Names of folders and files never read, wherever they lie, separated by commas.', (
				<TextField size="small" value={draft.excludeText} onChange={(event) => store.settingDraftSet({ excludeText: event.target.value })} sx={{ width: 320, maxWidth: '100%' }} slotProps={{ htmlInput: { 'aria-label': 'Names left out' } }} />
			))}
			<Box sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'flex-end', pt: 1 }}>
				<Typography variant="caption" color={why ? 'error' : 'text.secondary'} sx={{ mr: 'auto' }}>{why || (isDirty ? 'Not saved' : 'No changes')}</Typography>
				<Button size="small" variant="text" disabled={!isDirty} onClick={store.settingDraftCancel}>Cancel</Button>
				<ActionButton size="small" variant="contained" disabled={!isDirty || Boolean(why) || Boolean(store.busy)} disabledWhy={why || (store.busy ? 'Another change is running.' : 'Nothing was changed.')} onClick={() => void store.settingSave()}>Save</ActionButton>
			</Box>
		</Box>
	);
});

const VaultLinks = observer(function VaultLinks({ store, vault, sharedUrlGet }) {
	const isEditable = vault.setting?.isEditable === true;
	const linkStore = useMemo(() => new PublicLinkStore({
		api: vaultLinkApiBuild(store.api, vault.vaultId, async () => {
			const result = await store.api.instanceGet();
			return result.code === 0 ? result.data.serviceId : '';
		}, { isEditOffered: () => isEditable }),
		target: { vaultId: vault.vaultId },
		urlBuild: (link) => sharedUrlBuild(sharedUrlGet(), link.key, typeof window === 'undefined' ? undefined : window.location.href),
		refusalTextGet: (result) => refusalOf(result).text,
	}), [store, vault.vaultId, sharedUrlGet, isEditable]);
	useEffect(() => () => linkStore.dispose(), [linkStore]);
	return (
		<PublicLinkPanel store={linkStore} title="" targetLabel="this vault" durationSecDefault={86400}
			permissionFixedList={[{ id: 'read', why: 'Every link reads the vault: its notes, their links and their pictures.' }]}
			says={isEditable
				? 'Whoever holds a link reads this vault without an account, until the link ends or is revoked. A link may also give edit: moving and renaming its files. Without it, the link reads only.'
				: 'Whoever holds a link reads this vault without an account, until the link ends or is revoked. This vault is read only, so a link reads only: edit is offered once the vault is editable (Settings, Changes).'} />
	);
});

const ManageVault = observer(function ManageVault({ store, vault, sharedUrlGet, onVaultRead }) {
	const agent = store.agentGet(vault.agentId);
	const scanSays = scanSaysOf(vault.state?.scan);
	const awayWhy = vault.isAgentOnline ? '' : 'Its agent is away: it scans when it is back.';
	const busyWhy = store.busy ? 'Another change is running.' : '';
	const scan = vault.state?.scan ?? {};
	return (
		<Page title={vault.name}
			badge={<Tooltip title="What the vault holds (its files, links, settings) is kept at the service, and its agent keeps it up to date: a lost agent is replaced without losing it"><span><StatusChip status="aws" label="Kept at the service" color="default" /></span></Tooltip>}
			sub={<Typography variant="body2" color="text.secondary">Read by {agent ? agent.name : 'an agent no longer here'}{vault.isAgentOnline ? '' : ' (away)'}, from {accessLineOf(vault.access)}</Typography>}
			action={(
				<>
					<Tooltip title="Rename"><IconButton size="small" aria-label="Rename the vault" onClick={() => store.dialogOpen({ kind: DIALOG_RENAME, placeKind: PLACE_VAULT, id: vault.vaultId, name: vault.name })}><Pencil size={15} /></IconButton></Tooltip>
					<ActionButton variant="contained" icon={<BookOpen size={14} />} onClick={() => onVaultRead?.(vault.vaultId)}>Read</ActionButton>
					<ActionButton variant="outlined" icon={<RefreshCw size={14} />} disabled={Boolean(awayWhy || busyWhy || scanSays.isRunning)} disabledWhy={scanSays.isRunning ? 'A scan runs now.' : awayWhy || busyWhy} onClick={() => void store.vaultScan(vault.vaultId)}>Scan now</ActionButton>
					<ActionButton variant="outlined" color="error" icon={<Trash2 size={14} />} disabled={Boolean(busyWhy)} disabledWhy={busyWhy} onClick={() => store.dialogOpen({ kind: DIALOG_REMOVE, placeKind: PLACE_VAULT, id: vault.vaultId, name: vault.name })}>Remove…</ActionButton>
				</>
			)}>
			<Section title="Scan" action={(
				<Tooltip title={awayWhy || 'Every note is read again, whatever the agent remembers of it'}>
					<span><Button size="small" variant="text" disabled={Boolean(awayWhy || busyWhy || scanSays.isRunning)} onClick={() => void store.vaultScan(vault.vaultId, true)}>Full scan</Button></span>
				</Tooltip>
			)}>
				<ScanLine vault={vault} isWide />
				<Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.75 }}>
					{scan.timeStartMs ? `Started ${timeText(scan.timeStartMs)}` : 'Never scanned'}
					{scan.timeEndMs && !scanSays.isRunning ? `, ended ${timeText(scan.timeEndMs)}` : ''}
					{vault.state?.timeScanLastMs ? ` · last whole scan ${timeText(vault.state.timeScanLastMs)}` : ''}
				</Typography>
			</Section>
			<Section title="What it holds">
				<FactTileGrid columnCount={2}>
					{vaultCountTileListOf(vault.state).map((tile) => <FactTile key={tile.id} icon={TILE_ICON_BY_ID[tile.id]} caption={tile.caption} main={tile.main} sub={tile.sub} title={tile.sub} />)}
				</FactTileGrid>
			</Section>
			<Section title="Where it lies" action={<ActionButton variant="outlined" icon={<Link2 size={14} />} disabled={Boolean(busyWhy)} disabledWhy={busyWhy} onClick={() => store.vaultAddOpen(vault.vaultId)}>Bind to another agent…</ActionButton>}
				lead="What the vault holds is kept here: an agent that is lost is replaced by binding the vault to another, which takes up the same files and links.">
				<FactTileGrid columnCount={2}>
					<FactTile icon={<Server size={18} />} caption="Read by" main={agent?.name ?? '–'} sub={agent ? agentSaysOf(agent).label : 'removed'} onClick={agent ? () => store.placeGo(PLACE_AGENT, agent.agentId) : undefined} actionLabel="Open the agent" />
					<FactTile icon={<Folder size={18} />} caption="The folder" main={accessLineOf(vault.access)} sub="" title={accessLineOf(vault.access)} />
				</FactTileGrid>
			</Section>
			<Section title="Settings" lead="How the agent reads the vault. A change holds from its next scan; the keys of the reader are changed in the portal Vault (Keys…).">
				<VaultSettingForm store={store} />
			</Section>
			<Section title="Public links">
				<VaultLinks store={store} vault={vault} sharedUrlGet={sharedUrlGet} />
			</Section>
		</Page>
	);
});

// ------------------------------------------------------------------------ the frame

const ManagePlace = observer(function ManagePlace({ store, sharedUrlGet, onVaultRead }) {
	const place = store.place;
	let body;
	if (place.kind === PLACE_AGENT) {
		const agent = store.agentShown;
		body = agent ? <ManageAgent store={store} agent={agent} /> : <Page title="No such agent" lead="It is not in your space (any more)." />;
	} else if (place.kind === PLACE_VAULT) {
		const vault = store.vaultShown;
		body = vault ? <ManageVault store={store} vault={vault} sharedUrlGet={sharedUrlGet} onVaultRead={onVaultRead} /> : <Page title="No such vault" lead="It is not in your space (any more)." />;
	} else body = <ManageOverview store={store} />;
	return <Box className="obr-manage-scroll">{body}</Box>;
});

const ManageStatus = observer(function ManageStatus({ store }) {
	const onlineCount = store.agentList.filter((one) => one.isOnline).length;
	return (
		<StatusBar label="The state of the space" cellList={[
			{ id: 'agent', text: `${plural(store.agentList.length, 'agent')}, ${countTextOf(onlineCount)} online`, title: 'The local agents of your account' },
			{ id: 'vault', text: plural(store.vaultList.length, 'vault'), title: 'The vaults of your account' },
			{ id: 'notice', text: store.notice.text, isGrow: true, tone: store.notice.isError ? 'error' : undefined, title: store.notice.text },
		]} end={(
			<Tooltip title="Ask the service again">
				<IconButton size="small" aria-label="Ask the service again" onClick={() => void store.load({ isQuiet: true })} sx={{ p: 0.25 }}>
					{store.status === 'loading' ? <CircularProgress size={12} /> : <RefreshCw size={12} />}
				</IconButton>
			</Tooltip>
		)} />
	);
});

// access: what stands in the place of the space while there is none to show (why, what to do)
export const ManageView = observer(function ManageView({ store, access = null, barLeading = null, barTrailing = null, sharedUrlGet, onVaultRead }) {
	return (
		<VaultShell>
			<Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
				<DeskBar label="Manage">
					{barLeading}
					{barLeading ? <DeskBarDivider /> : null}
					{barLeading ? null : <Typography variant="subtitle2" noWrap>Manage</Typography>}
					{store.busy ? <CircularProgress size={14} sx={{ ml: 1 }} /> : null}
					<DeskBarSpace />
					{barTrailing}
				</DeskBar>
				{access ?? (
					<PanelSplit direction="row" first={<ManageSide store={store} />} second={<ManagePlace store={store} sharedUrlGet={sharedUrlGet} onVaultRead={onVaultRead} />}
						sizeOf="first" size={store.sideWidth} onSizeChange={store.sideWidthSet} sizeMin={200} sizeMax={420} otherMin={420} sizeDefault={SIDE_WIDTH_DEFAULT} label="Resize the panel of agents" sx={{ flex: '1 1 auto', minHeight: 0 }} />
				)}
				{access ? null : <ManageStatus store={store} />}
			</Box>
			<ManageDialog store={store} />
		</VaultShell>
	);
});

