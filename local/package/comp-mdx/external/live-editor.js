// THE ONE PLACE this package imports the editor of notes from: the live editor of Yamd, a package
// of its own (yamd-code-mirror: the folder code-mirror of Yamd; @Yamd/code-mirror/doc/README.md),
// found by its name wherever it lies. Every other file of this package imports the editor from
// here, so the name of that package, and what this package uses of it, stand in one file.
//
// The editor is taken as it is where it lies when a page is served or built: nothing of it is
// copied here, and a page built again has its latest version (../../doc/README.md#the-editor).

export {
	LiveEditor, LiveView, liveConfigBuild,
	syntaxDefine, syntaxWikiLink, syntaxFrontmatter,
	kindDefine, part, KIND_LAYER_BLOCK, KIND_LAYER_INLINE, REVEAL_SOURCE,
	// a unit of this package's own (a callout, a file shown in place), drawn as the editor draws a table
	blockPartBuild, unitSourceOpen, hiddenWidgetGet,
	slashActionDefine, slashEffect,
	draftKeeperCreate,
} from '@react-doc-package/yamd-code-mirror/src/index.js';
