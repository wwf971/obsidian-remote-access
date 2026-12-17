import { Folder, FolderPlus } from 'lucide-react';
import { Autocomplete, CircularProgress, TextField } from '@wwf971/react-comp-misc/mui/material.js';
import { MarkedText } from '@wwf971/react-comp-misc/mui/MarkedText.jsx';
import { OPTION_CREATE } from './vault-move.js';

// The field of a folder of the vault, in a dialog that puts something somewhere (a move, a new note,
// a new folder): a part of a path typed lists the folders holding it anywhere ("a/b" finds aa/bb/),
// each with a / at its end and what matched marked, the root as /, and always the item making a
// folder of what is typed, greyed saying why when that folder exists. It draws what it is handed;
// the finding is the store's (VaultMoveStore.js, VaultFolderFind.js).
//
//   <FolderField text optionList state message isNew path label? says? onTextChange onChoose />
//     optionList   folderOptionListOf of vault-move.js
//     state        idle | loading | ready | error of the finding; message: why it failed
//     isNew, path  the folder typed is not there yet: it will be made
export function FolderField({ text, optionList, state, message, isNew, path, label = 'Folder', says, onTextChange, onChoose }) {
	return (
		<Autocomplete
			freeSolo openOnFocus autoHighlight={false} disableClearable
			options={optionList}
			inputValue={text}
			onInputChange={(_event, value, reason) => { if (reason !== 'reset') onTextChange(value); }}
			onChange={(_event, option) => { if (option && typeof option === 'object') onChoose(option); }}
			filterOptions={(list) => list}
			getOptionLabel={(option) => (typeof option === 'string' ? option : option.path ? `${option.path}/` : '/')}
			getOptionDisabled={(option) => option.isDisabled}
			isOptionEqualToValue={(option, value) => option.kind === value.kind && option.path === value.path}
			loading={state === 'loading'}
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
				<TextField {...params} size="small" label={label} placeholder="/ (the root of the vault)"
					helperText={isNew ? `A new folder: ${path}/ is made.` : state === 'error' ? message : (says ?? 'Type a part of its path: "a/b" finds aa/bb/. Every folder ends with /.')}
					slotProps={{ ...params.slotProps, htmlInput: { ...params.inputProps, 'aria-label': 'The folder it goes to' }, input: { ...params.InputProps, endAdornment: (
						<>{state === 'loading' ? <CircularProgress size={14} /> : null}{params.InputProps.endAdornment}</>
					) } }} />
			)}
		/>
	);
}
