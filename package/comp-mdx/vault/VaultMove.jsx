import { useEffect, useRef } from 'react';
import { observer } from 'mobx-react-lite';
import { AlertTriangle, ArrowRight, Check, Circle, Folder, FolderPlus, Minus, X } from 'lucide-react';
import { Autocomplete, Box, CircularProgress, FormControlLabel, InputAdornment, LinearProgress, Switch, TextField, Typography } from '@wwf971/react-comp-misc/mui/material.js';
import { DataTable, FormDialog } from '@wwf971/react-comp-misc/mui';
import { MarkedText } from '@wwf971/react-comp-misc/mui/MarkedText.jsx';
import { filePathShownOf } from './vault-format.js';
import {
	LINK_DONE, LINK_FAILED, LINK_LEFT, LINK_PROCESSING, LINK_STATE_WORD, LINK_UNCHANGED, MOVE_DONE, MOVE_FAILED, MOVE_STATE_WORD, OPTION_CREATE, moveIsEnded,
} from './vault-move.js';
import { VIEW_PROGRESS } from './VaultMoveStore.js';

// Moving or renaming a file (../../doc/README.md#moving-a-file): the dialog of the move as it is made
// ready (a folder chosen among those found as one types, a name, whether the links to it are written
// anew, what the move would change), then the same dialog watching the move the agent makes: its state
// and each link, the one being written spinning. Everything is the store's (VaultMoveStore.js).

// a link and what becomes of it, as a mark: the one being written spins
function LinkStateMark({ state }) {
	const word = LINK_STATE_WORD[state] ?? state;
	let mark;
	if (state === LINK_PROCESSING) mark = <CircularProgress size={14} thickness={5} aria-label={word} />;
	else if (state === LINK_DONE) mark = <Check size={15} className="obr-move-mark-done" aria-label={word} />;
	else if (state === LINK_FAILED) mark = <X size={15} className="obr-move-mark-failed" aria-label={word} />;
	else if (state === LINK_LEFT) mark = <AlertTriangle size={14} className="obr-move-mark-left" aria-label={word} />;
	else if (state === LINK_UNCHANGED) mark = <Minus size={15} className="obr-move-mark-unchanged" aria-label={word} />;
	else mark = <Circle size={12} className="obr-move-mark-pending" aria-label={word} />;
	return (
		<span className="obr-move-state" data-state={state} title={word}>
			<span className="obr-move-state-mark">{mark}</span>
			<span className="obr-move-state-word">{word}</span>
		</span>
	);
}

// what a link is now and what it becomes ("Plan" -> "Archive/Plan"; one that stays: as it is); a link
// not written says why under it
function LinkChange({ row }) {
	const isWritten = row.rawNew && row.rawNew !== row.raw && row.state !== LINK_UNCHANGED && row.state !== LINK_LEFT;
	return (
		<span className="obr-move-link-cell">
			<span className="obr-move-link" title={isWritten ? `${row.raw} → ${row.rawNew}` : row.raw}>
				<span className="obr-move-link-raw" data-old={isWritten ? '' : undefined}>{row.raw}</span>
				{isWritten ? <><ArrowRight size={12} className="obr-move-link-arrow" aria-hidden="true" /><span className="obr-move-link-raw">{row.rawNew}</span></> : null}
			</span>
			{row.state === LINK_FAILED && row.message ? <span className="obr-move-link-why">{row.message}</span> : null}
		</span>
	);
}

function linkColumnListOf() {
	return [
		{ key: 'state', title: 'State', isNoWrap: true, widthSample: 'left as written: no longer finds it', render: (row) => <LinkStateMark state={row.state} /> },
		{ key: 'note', title: 'In the note', widthSample: 'Projects/Long folder/A long note name', render: (row) => (
			<span className="obr-move-note" title={row.srcPath}>{row.isOwn ? 'the note itself' : filePathShownOf({ path: row.srcPath, kind: 'note', ext: '.md' })}<span className="obr-move-line">line {row.line}</span></span>
		) },
		{ key: 'link', title: 'The link', render: (row) => <LinkChange row={row} /> },
	];
}

// ------------------------------------------------------------------ making the move ready

const MoveForm = observer(function MoveForm({ move }) {
	const dialog = move.dialog;
	const plan = move.plan;
	const summary = move.planSummary;
	const optionList = move.folderOptionList;
	const pathWhy = move.pathWhy;
	return (
		<FormDialog
			title="Move or rename"
			lead={<>It is now <b>{dialog.pathOld}</b>. Another folder, another name, or both: the file keeps everything else, its backlinks too.</>}
			actionLabel="Move" actionIcon={<ArrowRight size={15} />} isDisabled={Boolean(move.moveWhy)} actionWhy={move.moveWhy}
			onAction={() => void move.start()} onClose={move.close} width="md">
			<Autocomplete
				freeSolo openOnFocus autoHighlight={false} disableClearable
				options={optionList}
				inputValue={dialog.folderText}
				onInputChange={(_event, value, reason) => { if (reason !== 'reset') move.folderTextSet(value); }}
				onChange={(_event, option) => { if (option && typeof option === 'object') move.folderChoose(option); }}
				filterOptions={(list) => list}
				getOptionLabel={(option) => (typeof option === 'string' ? option : option.path ? `${option.path}/` : '/')}
				getOptionDisabled={(option) => option.isDisabled}
				isOptionEqualToValue={(option, value) => option.kind === value.kind && option.path === value.path}
				loading={move.folder.state === 'loading'}
				renderOption={({ key, ...optionProps }, option) => (
					<li key={`${option.kind}:${option.path}`} {...optionProps} className={`${optionProps.className ?? ''} obr-move-option`} data-kind={option.kind}>
						{option.kind === OPTION_CREATE ? <FolderPlus size={15} className="obr-move-option-icon" /> : <Folder size={15} className="obr-move-option-icon" />}
						<span className="obr-move-option-words">
							{option.kind === OPTION_CREATE ? <span>{option.label}</span> : <MarkedText text={option.label} markList={option.markList} className="obr-move-option-path" />}
							{option.isDisabled && option.why ? <span className="obr-move-option-why">{option.why}</span> : null}
						</span>
					</li>
				)}
				renderInput={(params) => (
					<TextField {...params} size="small" label="Folder" placeholder="/ (the root of the vault)"
						helperText={move.isFolderNew ? `A new folder: the move makes ${move.folderPath}/.` : move.folder.state === 'error' ? move.folder.message : 'Type a part of its path: "a/b" finds aa/bb/. Every folder ends with /.'}
						slotProps={{ ...params.slotProps, htmlInput: { ...params.inputProps, 'aria-label': 'The folder it goes to' }, input: { ...params.InputProps, endAdornment: (
							<>{move.folder.state === 'loading' ? <CircularProgress size={14} /> : null}{params.InputProps.endAdornment}</>
						) } }} />
				)}
			/>
			<TextField size="small" label="Name" value={dialog.nameText} onChange={(event) => move.nameTextSet(event.target.value)}
				error={Boolean(move.nameWhy)} helperText={move.nameWhy || ' '}
				slotProps={{ htmlInput: { 'aria-label': 'Its name', spellCheck: false }, input: dialog.ext ? { endAdornment: <InputAdornment position="end">{dialog.ext}</InputAdornment> } : undefined }} />
			<Box className="obr-move-plan">
				<FormControlLabel
					control={<Switch size="small" checked={dialog.isLinkUpdated} onChange={(event) => move.linkUpdateSet(event.target.checked)} slotProps={{ input: { 'aria-label': 'Update the links to it' } }} />}
					label={<Typography variant="body2" fontWeight={600}>Update the links to it</Typography>} />
				<Typography variant="body2" color={plan.state === 'error' ? 'error' : 'text.secondary'} className="obr-move-plan-says">
					{pathWhy ? 'Choose another folder or name to see what the move would change.'
						: plan.state === 'error' ? plan.message
							: plan.state === 'ready' && plan.pathNew === move.pathNew ? summary.text
								: 'Looking at what the move would change…'}
				</Typography>
				<Box className="obr-move-table" data-dim={plan.state !== 'ready' || plan.pathNew !== move.pathNew ? '' : undefined}>
					<DataTable tableId="obsidian-remote-move-plan" rowList={move.planRowList} rowKey={(row) => row.id} columnList={linkColumnListOf()}
						empty={plan.state === 'ready' ? 'No link points to it.' : 'The links to it show here.'} />
				</Box>
			</Box>
		</FormDialog>
	);
});

// ----------------------------------------------------------------------- watching it

const MoveProgress = observer(function MoveProgress({ move }) {
	const job = move.job;
	const state = job?.move?.state ?? '';
	const count = move.jobCount;
	const isEnded = moveIsEnded(job?.move);
	const fraction = count.writeCount ? (count.doneCount + count.failedCount) / count.writeCount : isEnded ? 1 : 0;
	// the link being written is kept in sight (when it changes: what the reader scrolled to stays otherwise)
	const tableRef = useRef(null);
	const processingId = move.jobRowList.find((row) => row.state === LINK_PROCESSING)?.id ?? '';
	useEffect(() => {
		if (!processingId) return;
		tableRef.current?.querySelector('.obr-move-state[data-state="processing"]')?.scrollIntoView({ block: 'center' });
	}, [processingId]);
	return (
		<FormDialog title={isEnded ? (state === MOVE_DONE ? 'Moved' : 'Not moved') : 'Moving'}
			lead={job ? <><b>{job.pathOld}</b> → <b>{job.pathNew}</b>. {isEnded ? '' : 'This window may be closed: the move goes on, and the line at the bottom says how it goes.'}</> : ''}
			onClose={move.close} width="md">
			<Box className="obr-move-progress" data-state={state}>
				<span className="obr-move-progress-mark">
					{!isEnded ? <CircularProgress size={16} thickness={5} /> : state === MOVE_DONE ? <Check size={18} className="obr-move-mark-done" /> : <X size={18} className="obr-move-mark-failed" />}
				</span>
				<Typography variant="body2" fontWeight={600}>{MOVE_STATE_WORD[state] ?? 'Starting'}</Typography>
				<Typography variant="body2" color="text.secondary" className="obr-move-progress-count">
					{count.writeCount ? `${count.doneCount} of ${count.writeCount} link${count.writeCount === 1 ? '' : 's'} written${count.failedCount ? `, ${count.failedCount} not` : ''}` : 'No link to write'}
				</Typography>
			</Box>
			<LinearProgress variant="determinate" value={Math.round(fraction * 100)} color={state === MOVE_FAILED || count.failedCount ? 'warning' : 'primary'} aria-label="How far the links are written" />
			{state === MOVE_FAILED && job?.move?.message ? <Typography variant="body2" color="error">{job.move.message}</Typography> : null}
			{job?.message ? <Typography variant="body2" color="text.secondary">{job.message}</Typography> : null}
			<Box className="obr-move-table" ref={tableRef}>
				<DataTable tableId="obsidian-remote-move-progress" rowList={move.jobRowList} rowKey={(row) => row.id} columnList={linkColumnListOf()} empty="No link points to it." />
			</Box>
		</FormDialog>
	);
});

export const MoveDialog = observer(function MoveDialog({ store }) {
	const move = store.move;
	if (!move.dialog) return null;
	return move.dialog.view === VIEW_PROGRESS ? <MoveProgress move={move} /> : <MoveForm move={move} />;
});

// the cell of the status line while a move runs, and after it ended (a click shows its panel)
export function moveStatusCellOf(move) {
	const job = move.job;
	if (!job) return null;
	const count = move.jobCount;
	const state = job.move?.state ?? '';
	const name = job.pathNew.split('/').at(-1);
	if (!moveIsEnded(job.move)) {
		return { id: 'move', text: `Moving ${name}${count.writeCount ? `: ${count.doneCount} of ${count.writeCount} links` : '…'}`, tone: 'info', title: 'How the move goes: a click shows each link', onClick: move.panelOpen };
	}
	return state === MOVE_DONE
		? { id: 'move', text: `Moved ${name}${count.failedCount ? `, ${count.failedCount} link${count.failedCount === 1 ? '' : 's'} not written` : ''}`, tone: count.failedCount ? 'warning' : 'success', title: 'A click shows each link of the move', onClick: move.panelOpen }
		: { id: 'move', text: `Not moved: ${name}`, tone: 'error', title: job.move?.message || 'A click shows why', onClick: move.panelOpen };
}

