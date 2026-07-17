import { useEffect, useRef } from 'react'
import { PathBar, SpinningCircle } from '@wwf971/react-comp-misc'
import './TabPathTitle.css'

type TabPathTitleData = {
  path: string
  isEditing: boolean
  isPending: boolean
  errorText: string
}

type TabPathTitleProps = {
  data: TabPathTitleData
  onEvent?: (eventType: string, eventData?: Record<string, unknown>) => void | Promise<unknown>
}

const TabPathTitle = ({ data, onEvent }: TabPathTitleProps) => {
  const editRef = useRef<HTMLDivElement | null>(null)
  const isCancelBlurRef = useRef(false)
  const isComposingRef = useRef(false)
  const isSubmitRef = useRef(false)
  const pathSegments = data.path.split('/').filter(Boolean)
  const fileName = pathSegments[pathSegments.length - 1] || ''
  const parentPath = pathSegments.length > 1 ? `/${pathSegments.slice(0, -1).join('/')}/` : '/'

  useEffect(() => {
    const element = editRef.current
    if (!data.isEditing || !element) return
    element.textContent = fileName
    element.focus()
    const selection = window.getSelection()
    const range = document.createRange()
    range.selectNodeContents(element)
    selection?.removeAllRanges()
    selection?.addRange(range)
  }, [data.isEditing, fileName])

  const submitEdit = () => {
    if (data.isPending || isSubmitRef.current || isComposingRef.current) return
    const nameNext = `${editRef.current?.textContent || ''}`.trim()
    if (!nameNext || nameNext === fileName) {
      onEvent?.('editCancelRequest')
      return
    }
    isSubmitRef.current = true
    const result = onEvent?.('renameRequest', { nameNext })
    void Promise.resolve(result).finally(() => {
      isSubmitRef.current = false
    })
  }

  if (!data.isEditing) {
    return (
      <div className="tab-path-title-root">
        <PathBar
          pathData={{
            segments: pathSegments.map((name) => ({ name })),
          }}
          addSlashBeforeFirstSeg={true}
          appendTrailingSlash={false}
          allowEditText={false}
          height={30}
          onPathSegClicked={(segmentIndex: number) => {
            if (segmentIndex === pathSegments.length - 1) {
              onEvent?.('editStartRequest')
              return
            }
            const path = `/${pathSegments.slice(0, segmentIndex + 1).join('/')}/`
            onEvent?.('folderFocusRequest', { path })
          }}
        />
      </div>
    )
  }

  return (
    <div className={`tab-path-title-root tab-path-title-edit-row ${data.isPending ? 'is-pending' : ''}`}>
      <div className="tab-path-title-parent">{parentPath}</div>
      <div
        ref={editRef}
        className="tab-path-title-edit"
        contentEditable={!data.isPending}
        suppressContentEditableWarning={true}
        onCompositionStart={() => {
          isComposingRef.current = true
        }}
        onCompositionEnd={() => {
          isComposingRef.current = false
        }}
        onBlur={() => {
          if (isCancelBlurRef.current) {
            isCancelBlurRef.current = false
            return
          }
          submitEdit()
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.nativeEvent.isComposing) {
            event.preventDefault()
            submitEdit()
          }
          if (event.key === 'Escape') {
            event.preventDefault()
            isCancelBlurRef.current = true
            event.currentTarget.textContent = fileName
            onEvent?.('editCancelRequest')
          }
        }}
      />
      {data.isPending ? (
        <div className="tab-path-title-pending">
          <SpinningCircle width={13} height={13} />
        </div>
      ) : null}
      {data.errorText ? <div className="tab-path-title-error">{data.errorText}</div> : null}
    </div>
  )
}

export default TabPathTitle
