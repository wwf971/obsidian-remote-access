import { useEffect, useState } from 'react';
import { observer } from 'mobx-react-lite';
import { ChevronRight, Copy, Folder, FolderCheck, HardDrive, Monitor, Network, Server } from 'lucide-react';
import { Box, Breadcrumbs, ButtonBase, CircularProgress, FormControlLabel, IconButton, Link, Switch, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { FormDialog, SelectField } from '@wwf971/react-comp-misc/mui';
import { NumberField } from '@wwf971/react-comp-misc/mui/NumberField.jsx';
import { ChoiceCards, StepDialog } from '@wwf971/react-comp-misc/mui/StepDialog.jsx';
import {
	CONTENT_CHAR_MAX, CONTENT_CHAR_MIN, PLACE_AGENT, WAY_MACHINE, accessLineOf, accessOfWay, agentSaysOf, agentStateRead, installStepListOf, locationWhyOf, mountNameIsValid, mountNameOf,
} from './manage-format.js';
import { DIALOG_INSTALL, DIALOG_MOUNT, DIALOG_PLACE, DIALOG_REMOVE, DIALOG_RENAME, DIALOG_VAULT_ADD } from './ManageStore.js';

// The dialogs of the portal Manage: one open at a time (store.dialog). What each makes or changes is
// one write of the store; a refusal is said in the status line of the portal and the dialog stays.

const busyWhy = (store) => (store.busy ? 'It is being done.' : '');

// a text to copy: a value in the page's face (a token is no code), a button copying it
function CopyField({ store, value, what, label }) {
	return (
		<Box sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
			<TextField value={value} label={label} fullWidth multiline maxRows={3} size="small" slotProps={{ htmlInput: { readOnly: true, 'aria-label': label, style: { fontVariantNumeric: 'tabular-nums', wordBreak: 'break-all' } } }} />
			<Tooltip title={`Copy ${what}`}><span><IconButton aria-label={`Copy ${what}`} disabled={!value} onClick={() => store.copy(value, what)}><Copy size={16} /></IconButton></span></Tooltip>
		</Box>
	);
}

// a command to run: code, so drawn as code
function CodeLine({ store, code, what }) {
	return (
		<Box className="obr-code-line">
			<code>{code}</code>
			<Tooltip title={`Copy ${what}`}><IconButton size="small" aria-label={`Copy ${what}`} onClick={() => store.copy(code, what)}><Copy size={14} /></IconButton></Tooltip>
		</Box>
	);
}

const InstallDialog = observer(function InstallDialog({ store, dialog }) {
	const agent = store.agentGet(dialog.agentId);
	const token = dialog.joinToken;
	return (
		<FormDialog title={dialog.isNew ? `${agent?.name ?? 'The agent'} was made: install it` : `Install ${agent?.name ?? 'the agent'}`} width="md" onClose={store.dialogClose}
			lead="An agent runs on a machine at home that reaches your notes (a Raspberry Pi, a NAS, a computer that stays on). It is told who it is by its join token: it reaches the service with it, and only your space. Keep the token as you would a password.">
			{!token ? (dialog.message ? <Typography color="error" variant="body2">{dialog.message}</Typography> : <CircularProgress size={18} />) : (
				<>
					<CopyField store={store} value={token} what="the join token" label="Join token" />
					{installStepListOf(token, agent?.name).map((step) => (
						<Box key={step.title}>
							<Typography variant="subtitle2">{step.title}</Typography>
							<Typography variant="body2" color="text.secondary" sx={{ mb: 0.75 }}>{step.says}</Typography>
							<CodeLine store={store} code={step.code} what="the command" />
						</Box>
					))}
					<Typography variant="body2" color="text.secondary">Once it connects, it shows as online here. To remove it from its machine with everything it keeps, even when it is broken: <code>agent_send.py {'<machine>'} clean</code>.</Typography>
				</>
			)}
		</FormDialog>
	);
});

const RenameDialog = observer(function RenameDialog({ store, dialog }) {
	const [name, nameSet] = useState(dialog.name ?? '');
	const text = name.trim();
	const why = !text ? 'Give it a name.' : text === dialog.name ? 'The name is as it was.' : busyWhy(store);
	return (
		<FormDialog title={dialog.placeKind === PLACE_AGENT ? 'Rename the agent' : 'Rename the vault'} actionLabel="Rename" isDisabled={Boolean(why)} actionWhy={why}
			onAction={() => void store.rename(dialog.placeKind, dialog.id, text)} onClose={store.dialogClose}>
			<TextField autoFocus label="Name" value={name} onChange={(event) => nameSet(event.target.value)}
				onKeyDown={(event) => { if (event.key === 'Enter' && !why) void store.rename(dialog.placeKind, dialog.id, text); }} />
		</FormDialog>
	);
});

const PlaceDialog = observer(function PlaceDialog({ store, dialog }) {
	const before = dialog.location;
	const isNew = !before;
	const [location, locationSet] = useState({ name: before?.name ?? '', host: before?.host ?? '', share: before?.share ?? '', user: before?.user ?? '', password: '' });
	const state = agentStateRead(store.agentStateOf(dialog.agentId));
	const why = locationWhyOf(location, { isNew, nameList: state.locationList.map((one) => one.name) }) || busyWhy(store);
	const field = (key, label, extra = {}) => (
		<TextField label={label} value={location[key]} onChange={(event) => locationSet({ ...location, [key]: event.target.value })} {...extra} />
	);
	const save = async () => {
		const result = await store.placeSave(dialog.agentId, location, isNew);
		if (result.code === 0) store.dialogClose();
	};
	return (
		<FormDialog title={isNew ? 'Add a network place' : `The place ${before.name}`} actionLabel={isNew ? 'Add' : 'Save'} isDisabled={Boolean(why)} actionWhy={why} onAction={() => void save()} onClose={store.dialogClose}
			lead="A share of another machine the agent reaches (a folder a NAS shares), and the account it reaches it as. The password is handed to the agent and kept there alone.">
			{field('name', 'Name', { autoFocus: isNew, disabled: !isNew, helperText: isNew ? 'How a vault and a mount name it (nas, office)' : 'A place keeps its name' })}
			<Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }}>
				{field('host', 'Address of the machine', { placeholder: '192.168.1.4' })}
				{field('share', 'Share', { placeholder: 'Data' })}
			</Box>
			<Box sx={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 1.5 }}>
				{field('user', 'Account')}
				{field('password', 'Password', { type: 'password', autoComplete: 'new-password', helperText: isNew ? '' : 'Left empty: the agent keeps the one it has' })}
			</Box>
		</FormDialog>
	);
});

const MountDialog = observer(function MountDialog({ store, dialog }) {
	const state = agentStateRead(store.agentStateOf(dialog.agentId));
	const locationFirst = state.locationList[0]?.name ?? '';
	const [mount, mountSet] = useState({ location: locationFirst, name: mountNameOf(state.locationList[0]?.share ?? 'share'), isReadOnly: true, isNameTyped: false });
	const taken = state.mountList.some((one) => one.name === mount.name);
	const why = !mount.location ? 'Choose the place whose share is mounted.' : !mountNameIsValid(mount.name) ? 'The name is 1 to 40 of a-z, 0-9, - and _ (it names a folder of the machine).' : taken ? 'A share of this name is mounted already.' : busyWhy(store);
	const locationChoose = (name) => {
		const location = state.locationList.find((one) => one.name === name);
		mountSet({ ...mount, location: name, name: mount.isNameTyped ? mount.name : mountNameOf(location?.share ?? name) });
	};
	const save = async () => {
		const result = await store.mountAdd(dialog.agentId, { name: mount.name, location: mount.location, isReadOnly: mount.isReadOnly });
		if (result.code === 0) store.dialogClose();
	};
	return (
		<FormDialog title="Mount a share on the machine" actionLabel="Mount" isDisabled={Boolean(why)} actionWhy={why} onAction={() => void save()} onClose={store.dialogClose}
			lead="The share of a network place becomes a folder of the machine of the agent, beside the agent, and is mounted again whenever the agent starts. A vault in it is read as fast as a disk of the machine.">
			<SelectField label="From the place" value={mount.location} onChange={locationChoose}
				optionList={state.locationList.map((one) => ({ value: one.name, label: `${one.name}: //${one.host}/${one.share}` }))} />
			<TextField label="Name of its folder" value={mount.name} onChange={(event) => mountSet({ ...mount, name: event.target.value, isNameTyped: true })}
				helperText="a-z, 0-9, - and _: the folder is mnt/{name} in the folder of the agent" />
			<Box>
				<ToggleButtonGroup size="small" exclusive value={mount.isReadOnly ? 'read' : 'write'} onChange={(event, next) => { if (next) mountSet({ ...mount, isReadOnly: next === 'read' }); }} aria-label="How the share is mounted">
					<ToggleButton value="read" sx={{ px: 1.5 }}>Read only</ToggleButton>
					<ToggleButton value="write" sx={{ px: 1.5 }}>Read and write</ToggleButton>
				</ToggleButtonGroup>
				<Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>Read only is enough to read a vault, and keeps the files of the share safe from the machine.</Typography>
			</Box>
		</FormDialog>
	);
});

const RemoveDialog = observer(function RemoveDialog({ store, dialog }) {
	const isAgent = dialog.placeKind === PLACE_AGENT;
	return (
		<FormDialog title={`Remove ${dialog.name}?`} actionLabel="Remove" actionColor="error" isDisabled={Boolean(store.busy)} actionWhy={busyWhy(store)} onAction={() => void store.remove(dialog.placeKind, dialog.id)} onClose={store.dialogClose}
			lead={isAgent
				? 'The agent is forgotten here, with its queue: it cannot reach the service any more. Whatever runs on its machine stays there until it is cleaned (agent_send.py … clean).'
				: 'What is kept here of the vault goes: its files and links as they were read, the texts kept, its public links. The notes on the disk at home are not touched.'}>
			{null}
		</FormDialog>
	);
});

// ---------------------------------------------------------- the questionnaire of a vault

const VaultBrowse = observer(function VaultBrowse({ store }) {
	const add = store.vaultAdd;
	const way = store.vaultAddWay;
	useEffect(() => {
		if (add && way && add.browse.state === 'idle') void store.browse(add.partList);
	}, [store, add, way]);
	if (!add || !way) return null;
	const { browse, partList } = add;
	const rootLabel = way.id === WAY_MACHINE ? '/' : way.label;
	return (
		<Box className="obr-browse">
			<Box className="obr-browse-path">
				<Breadcrumbs separator={<ChevronRight size={12} />} aria-label="The folder looked into" sx={{ fontSize: 13 }}>
					<Link component="button" type="button" underline="hover" onClick={() => void store.browse([])}>{rootLabel}</Link>
					{partList.map((part, index) => (
						<Link key={`${index}-${part}`} component="button" type="button" underline="hover" color={index === partList.length - 1 ? 'text.primary' : undefined} onClick={() => void store.browse(partList.slice(0, index + 1))}>{part}</Link>
					))}
				</Breadcrumbs>
				{browse.state === 'loading' ? <CircularProgress size={12} sx={{ ml: 1 }} /> : null}
			</Box>
			{browse.hasObsidian ? (
				<Box className="obr-browse-found"><FolderCheck size={14} /> This folder holds a vault of Obsidian (.obsidian): it is a good root.</Box>
			) : null}
			<Box className="obr-browse-list" role="list" aria-label="Its folders">
				{browse.state === 'error' ? <Typography variant="body2" color="error" sx={{ px: 1.5, py: 1 }}>{browse.message}</Typography> : null}
				{browse.state === 'ready' && browse.entryList.length === 0 ? <Typography variant="body2" color="text.secondary" sx={{ px: 1.5, py: 1 }}>No folder in it.</Typography> : null}
				{browse.entryList.map((entry) => (
					<ButtonBase key={entry.name} className="obr-browse-row" role="listitem" onClick={() => void store.browse([...partList, entry.name])}>
						<Folder size={14} aria-hidden="true" /><span>{entry.name}</span>
					</ButtonBase>
				))}
				{browse.message && browse.state === 'ready' ? <Typography variant="caption" color="text.secondary" sx={{ px: 1.5 }}>{browse.message}</Typography> : null}
			</Box>
		</Box>
	);
});

const iconOfWay = (way) => (way.id === WAY_MACHINE ? <Monitor size={18} /> : way.kind === 'smb' ? <Network size={18} /> : <HardDrive size={18} />);

const VaultAddDialog = observer(function VaultAddDialog({ store }) {
	const add = store.vaultAdd;
	if (!add) return null;
	const isBind = Boolean(add.vaultId);
	const vaultBound = isBind ? store.vaultList.find((one) => one.vaultId === add.vaultId) : null;
	const agent = store.agentGet(add.agentId);
	const wayList = store.vaultAddWayList;
	const way = store.vaultAddWay;
	const agentOptionList = store.agentList.map((one) => ({
		value: one.agentId, label: one.name, icon: <Server size={18} />,
		description: `${agentSaysOf(one).label}${agentStateRead(one.state).hostName ? ` · on ${agentStateRead(one.state).hostName}` : ''}`,
		isDisabled: !one.isOnline, why: one.isOnline ? '' : 'It is away: it cannot look into its folders now.',
	}));
	const wayOptionList = wayList.map((one) => ({ value: one.id, label: one.label, description: one.says, icon: iconOfWay(one), isDisabled: one.isDisabled, why: one.why }));
	const access = way ? accessOfWay(way, add.partList) : null;
	const isFolderReady = Boolean(way) && add.browse.state === 'ready' && (way.id !== WAY_MACHINE || add.partList.length > 0);
	const charWhy = add.isContentIndexOn && (add.contentCharMax < CONTENT_CHAR_MIN || add.contentCharMax > CONTENT_CHAR_MAX) ? `The characters indexed of a note are ${CONTENT_CHAR_MIN} to ${CONTENT_CHAR_MAX}.` : '';
	const stepList = [
		{
			id: 'agent', label: 'Agent', title: isBind ? `Which agent reads ${vaultBound?.name ?? 'the vault'} from now on?` : 'Which agent reads the vault?',
			lead: 'The agent on the machine that reaches the folder of the notes.',
			body: <ChoiceCards value={add.agentId} onChange={(value) => store.vaultAddSet({ agentId: value })} optionList={agentOptionList} columnCount={2} label="The agent" />,
			isReady: Boolean(agent?.isOnline), why: 'Choose an agent that is online.',
		},
		{
			id: 'way', label: 'Way', title: `How does ${agent?.name ?? 'it'} reach the folder?`,
			lead: 'A share it mounted is the fastest. Mount one, or add a network place, from the page of the agent.',
			body: wayOptionList.length ? <ChoiceCards value={add.wayId} onChange={(value) => store.vaultAddSet({ wayId: value })} optionList={wayOptionList} columnCount={1} label="How it is reached" /> : <CircularProgress size={18} />,
			isReady: Boolean(way && !way.isDisabled), why: 'Choose how the folder is reached.',
		},
		{
			id: 'folder', label: 'Folder', title: 'Which folder is the vault?',
			lead: 'Walk to the folder holding the notes (the one an Obsidian vault opens), then go on.',
			body: <VaultBrowse store={store} />,
			isReady: isFolderReady, why: way?.id === WAY_MACHINE ? 'Walk into a folder: the whole machine is no vault.' : 'Wait until the folder is read.',
		},
		...(isBind ? [] : [{
			id: 'name', label: 'Options', title: 'Its name, and what is searchable',
			body: (
				<>
					<TextField label="Name" value={add.name} onChange={(event) => store.vaultAddSet({ name: event.target.value, isNameTyped: true })} />
					<Box sx={{ display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
						<FormControlLabel control={<Switch checked={add.isContentIndexOn} onChange={(event) => store.vaultAddSet({ isContentIndexOn: event.target.checked })} />} label="The text of notes searchable" />
						<NumberField value={add.contentCharMax} onChange={(value) => store.vaultAddSet({ contentCharMax: Number(value) })} min={CONTENT_CHAR_MIN} max={CONTENT_CHAR_MAX} step={1000}
							ariaLabel="Characters of a note indexed" disabled={!add.isContentIndexOn} disabledWhy="The text of notes is not indexed." sx={{ width: 150 }} />
						<Typography variant="caption" color="text.secondary">characters of each note</Typography>
					</Box>
					<FormControlLabel control={<Switch checked={add.isNoteKept} onChange={(event) => store.vaultAddSet({ isNoteKept: event.target.checked })} />} label="Note texts kept here, so a note opens while the agent is away" />
				</>
			),
			isReady: Boolean(add.name.trim()) && !charWhy, why: charWhy || 'Give the vault a name.',
		}]),
		{
			id: 'made', label: isBind ? 'Bind' : 'Make', title: isBind ? 'What will change' : 'What will be made',
			body: (
				<Box component="dl" className="obr-summary">
					{isBind ? null : <><dt>Vault</dt><dd>{add.name.trim()}</dd></>}
					<dt>Read by</dt><dd>{agent?.name ?? ''}</dd>
					<dt>The folder</dt><dd>{access ? accessLineOf(access) : ''}</dd>
					{isBind ? <><dt>Kept</dt><dd>Its files, links and settings: the new agent takes them up at its next scan.</dd></> : (
						<>
							<dt>Searchable</dt><dd>{add.isContentIndexOn ? `paths, and the text of notes up to ${add.contentCharMax.toLocaleString('en-US')} characters each` : 'paths only'}</dd>
							<dt>Then</dt><dd>its first scan starts at once; a large vault takes a few minutes</dd>
						</>
					)}
				</Box>
			),
			isReady: true,
		},
	];
	return (
		<StepDialog title={isBind ? `Bind ${vaultBound?.name ?? 'the vault'} to another agent` : 'Add a vault'} stepList={stepList} finishLabel={isBind ? 'Bind' : 'Make the vault'}
			onFinish={() => store.vaultAddFinish()} onClose={store.dialogClose} />
	);
});

export const ManageDialog = observer(function ManageDialog({ store }) {
	const dialog = store.dialog;
	if (!dialog) return null;
	// a dialog is made anew for another thing, so what was typed for one is not shown for the next
	const key = `${dialog.kind}:${dialog.agentId ?? ''}:${dialog.id ?? ''}:${dialog.location?.name ?? ''}`;
	if (dialog.kind === DIALOG_INSTALL) return <InstallDialog key={key} store={store} dialog={dialog} />;
	if (dialog.kind === DIALOG_RENAME) return <RenameDialog key={key} store={store} dialog={dialog} />;
	if (dialog.kind === DIALOG_PLACE) return <PlaceDialog key={key} store={store} dialog={dialog} />;
	if (dialog.kind === DIALOG_MOUNT) return <MountDialog key={key} store={store} dialog={dialog} />;
	if (dialog.kind === DIALOG_REMOVE) return <RemoveDialog key={key} store={store} dialog={dialog} />;
	if (dialog.kind === DIALOG_VAULT_ADD) return <VaultAddDialog store={store} />;
	return null;
});

