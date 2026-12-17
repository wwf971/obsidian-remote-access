import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import { FilePlus, FolderPlus, Pencil, Save, Undo2 } from 'lucide-react';
import { timeTextDisplay } from '@wwf971/react-doc';
import { Box, Button, CircularProgress, IconButton, InputAdornment, TextField, ToggleButton, ToggleButtonGroup, Tooltip, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { ActionButton, FormDialog, WhyDisabled } from '@wwf971/react-comp-misc/mui';
import { TextDiff } from '@wwf971/react-comp-misc/mui/TextDiff.jsx';
import { KIND_NOTE, fileTitleOf } from './vault-format.js';
import { lineDiffHunkList } from './vault-edit.js';
import { CREATE_NOTE } from './VaultCreateStore.js';
import { FolderField } from './VaultFolderField.jsx';

// Writing in a vault (../../doc/README.md#editing-a-note): what the bar of a tab shows of the note
// being written (Reading | Editing, whether it is saved, Save, Discard), and the dialogs of the
// store (a discard asked, a note changed at home meanwhile, a new note or folder). Everything is the
// store's (VaultStore.js, VaultCreateStore.js); nothing here is a dialog of the browser.

// the controls of the note of a tab, in its bar: the mode as a state (Reading | Editing), what
// is not saved yet, Save and Discard. no note: nothing
export const EditHead = observer(function EditHead({ store, fileId, keyOf }) {
	const entry = store.entryById[fileId];
	if (!entry || entry.state !== 'ready' || entry.file?.kind !== KIND_NOTE) return null;
	const edit = entry.edit;
	const isEditing = store.editIs(fileId);
	const isDirty = edit?.isDirty === true;
	const why = store.editWhy;
	const keyText = (id) => (keyOf(id) ? ` (${keyOf(id)})` : '');
	const mode = (
		<ToggleButtonGroup size="small" exclusive value={isEditing ? 'edit' : 'read'} disabled={Boolean(why)} aria-label="Reading or editing this note"
			onChange={(_event, next) => { if (next) store.editModeSet(fileId, next === 'edit'); }}>
			<ToggleButton value="read" sx={{ height: '24px !important', px: '8px !important' }} title={`Reading${keyText('noteEditToggle')}`}>Reading</ToggleButton>
			<ToggleButton value="edit" sx={{ height: '24px !important', px: '8px !important', gap: 0.5 }} title={`Editing${keyText('noteEditToggle')}`}><Pencil size={12} aria-hidden="true" />Editing</ToggleButton>
		</ToggleButtonGroup>
	);
	// what is not saved yet, and since when it has been kept in this browser
	let says = '';
	let saysTitle = '';
	if (isDirty) {
		says = edit.isBaseChanged ? 'Not saved · the note changed at home' : edit.isFound ? 'Not saved · found again in this browser' : 'Not saved';
		saysTitle = `${edit.isFound && edit.timeMs ? `What you typed was kept in this browser (last at ${timeTextDisplay(new Date(edit.timeMs))}) and is shown again. ` : 'What you type is kept in this browser until you save it. '}`
			+ `${edit.isBaseChanged ? 'The note on the disk at home was changed since: saving will ask which one to keep.' : 'Save writes it to the disk at home.'}`;
	}
	return (
		<>
			{isDirty ? (
				<Tooltip title={saysTitle}>
					<Typography variant="caption" className="obr-edit-says" data-tone={edit.isBaseChanged ? 'warning' : undefined} noWrap
						onClick={edit.isBaseChanged ? () => store.conflictAsk(fileId) : undefined} sx={edit.isBaseChanged ? { cursor: 'pointer' } : undefined}>{says}</Typography>
				</Tooltip>
			) : null}
			{isDirty ? (
				<>
					<ActionButton size="small" variant="contained" icon={edit.isSaving ? <CircularProgress size={12} color="inherit" /> : <Save size={13} />}
						disabled={Boolean(why) || edit.isSaving} disabledWhy={why || 'It is being saved.'} onClick={() => void store.editSave(fileId)}
						title={`Write it to the disk at home${keyText('noteSave')}`} sx={{ height: 24, minHeight: 24, px: 1 }}>Save</ActionButton>
					<Tooltip title="Discard the changes: the note as it was saved">
						<span><IconButton size="small" aria-label="Discard the changes" disabled={edit.isSaving} onClick={() => store.editDiscardAsk(fileId)}><Undo2 size={15} /></IconButton></span>
					</Tooltip>
				</>
			) : null}
			{why ? <WhyDisabled why={why}>{mode}</WhyDisabled> : mode}
		</>
	);
});

// the changes of a note given up: asked first
const DiscardDialog = observer(function DiscardDialog({ store, ask }) {
	const file = store.fileGet(ask.fileId);
	return (
		<FormDialog title="Discard the changes?" width="xs" actionLabel="Discard the changes" actionColor="error" actionIcon={<Undo2 size={15} />}
			lead={<>What you typed in <b>{file ? fileTitleOf(file) : 'this note'}</b> since it was saved is given up, here and in this browser. It cannot be taken back.</>}
			onAction={() => store.editDiscard(ask.fileId)} onClose={store.editAskClose} />
	);
});

// the note on the disk at home is another one than the page read: both shown line by line, and the
// person chooses which one stays
const ConflictDialog = observer(function ConflictDialog({ store, ask }) {
	const file = store.fileGet(ask.fileId);
	const mine = store.textShownOf(ask.fileId);
	const theirs = ask.textTheirs;
	const hunkList = useMemo(() => (typeof theirs === 'string' ? lineDiffHunkList(theirs, mine) : []), [theirs, mine]);
	const entry = store.entryById[ask.fileId];
	const isSaving = entry?.edit?.isSaving === true;
	return (
		<FormDialog title="This note was changed at home" width="lg" isDetail
			lead={<>Since you started, <b>{file ? fileTitleOf(file) : 'the note'}</b> was changed on the disk at home (in Obsidian, or from another place){ask.file?.mtimeMs ? <>, last at {timeTextDisplay(new Date(ask.file.mtimeMs))}</> : null}. Nothing was written. At the left the note as it is there now, at the right yours: choose which one stays.</>}
			headerActions={(
				<>
					<Tooltip title="What you typed is given up; the note is read again as it is on the disk at home">
						<span><Button size="small" variant="outlined" disabled={isSaving || ask.state !== 'ready'} onClick={store.conflictTakeTheirs}>Take theirs</Button></span>
					</Tooltip>
					<Tooltip title="Yours is written over the note on the disk at home">
						<span><Button size="small" variant="contained" color="warning" disabled={isSaving} startIcon={isSaving ? <CircularProgress size={12} color="inherit" /> : null} onClick={() => void store.conflictKeepMine()}>Keep mine</Button></span>
					</Tooltip>
				</>
			)}
			onClose={store.editAskClose}>
			{ask.state === 'loading' ? <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, py: 2 }}><CircularProgress size={16} /><Typography variant="body2" color="text.secondary">Reading the note as it is on the disk at home…</Typography></Box>
				: ask.state === 'error' ? <Typography variant="body2" color="error">{ask.message}</Typography>
					: hunkList.length === 0 ? <Typography variant="body2" color="text.secondary">The two hold the same lines now: either choice leaves the note as it is.</Typography>
						: (
							<Box sx={{ flex: 1, minHeight: 0, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
								<TextDiff hunkList={hunkList} layout="split" beforeTitle="On the disk at home now" afterTitle="Yours, not saved" />
							</Box>
						)}
			<Typography variant="caption" color="text.secondary" sx={{ pt: 1 }}>Closing this decides nothing: what you typed stays in this browser, and saving asks again.</Typography>
		</FormDialog>
	);
});

// a new note, or a new folder: where it goes, its name
const CreateDialog = observer(function CreateDialog({ store }) {
	const create = store.create;
	const dialog = create.dialog;
	if (!dialog) return null;
	const isNote = dialog.kind === CREATE_NOTE;
	const folder = create.folder;
	return (
		<FormDialog title={isNote ? 'New note' : 'New folder'} width="sm" actionLabel="Create" actionIcon={isNote ? <FilePlus size={15} /> : <FolderPlus size={15} />}
			lead={isNote ? 'A note is made in a folder of the vault, then opened to be written.' : 'A folder is made in the vault.'}
			isDisabled={Boolean(create.createWhy)} actionWhy={create.createWhy} onAction={() => void create.start()} onClose={create.close}>
			<FolderField text={folder.text} optionList={folder.optionList} state={folder.found.state} message={folder.found.message}
				isNew={folder.isNew} path={folder.path} label={isNote ? 'Folder' : 'In the folder'} onTextChange={folder.textSet} onChoose={create.folderChoose} />
			<TextField size="small" autoFocus label="Name" value={dialog.nameText} onChange={(event) => create.nameTextSet(event.target.value)}
				onKeyDown={(event) => { if (event.key === 'Enter' && !event.nativeEvent.isComposing && !create.createWhy) { event.preventDefault(); void create.start(); } }}
				error={Boolean(dialog.nameText) && Boolean(create.nameWhy)}
				helperText={dialog.message || (dialog.nameText && create.nameWhy) || (dialog.nameText ? `It is made at ${create.path}` : ' ')}
				slotProps={{
					htmlInput: { 'aria-label': isNote ? 'The name of the note' : 'The name of the folder', spellCheck: false },
					formHelperText: { sx: dialog.message ? { color: 'error.main' } : undefined },
					input: isNote ? { endAdornment: <InputAdornment position="end">.md</InputAdornment> } : undefined,
				}} />
		</FormDialog>
	);
});

// the dialogs of writing, of one reader
export const EditDialogs = observer(function EditDialogs({ store }) {
	const ask = store.editAsk;
	return (
		<>
			{ask?.kind === 'discard' ? <DiscardDialog store={store} ask={ask} /> : null}
			{ask?.kind === 'conflict' ? <ConflictDialog store={store} ask={ask} /> : null}
			<CreateDialog store={store} />
		</>
	);
});
