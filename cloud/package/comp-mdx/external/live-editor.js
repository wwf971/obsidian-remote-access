// THE ONE PLACE this package imports the editor of notes from: the live editor of Yamd, a package
// of its own (yamd-code-mirror: the folder code-mirror of Yamd; @Yamd/code-mirror/doc/README.md),
// found by its name wherever it lies. Every other file of this package imports the editor from
// here, so the name of that package, and what this package uses of it, stand in one file.
//
// The editor is taken as it is where it lies when a page is served or built: nothing of it is
// copied here, and a page built again has its latest version (../../doc/README.md#the-editor).

export {
	LiveEditor, LiveView, liveConfigBuild,
	kindDefine, part, KIND_LAYER_INLINE,
	slashActionDefine, slashEffect,
	// packages of components a vault picked, loaded from a registry (@Yamd/code-mirror/doc/comp-package.md)
	compHostInstall, compPackageLoad, compPackageListMerge, compPackageStyleApply,
	draftKeeperCreate,
	// a picture on its way: a placeholder where a pasted or dropped picture will stand, until it is uploaded
	// (@Yamd/code-mirror/src/builtin/picture/picture.md)
	pictureUploadBegin, pictureUploadEnd, pictureUploadFail,
} from '@react-doc-package/yamd-code-mirror/src/index.js';
