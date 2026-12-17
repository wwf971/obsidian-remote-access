import { createContext } from 'react';

// What a note being drawn hands to what the editor draws inside it (a picture shown in place, a
// callout, another note shown in place): the store of the reader, the entry of the note, how deep
// in notes shown in place it stands. The editor draws its widgets in the React tree of the page, so
// they read it as any component does.
//
//   { store, entryId, depth }
export const NoteContext = createContext(null);
