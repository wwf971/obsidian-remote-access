import { observer } from 'mobx-react-lite'
import { useState } from 'react'
import { MessageBar, PanelPopup } from '@wwf971/react-comp-misc'
import { buildMessageBarItems } from '../comp-custom/messageBarItems'
import { serviceStore } from '../store/serviceStore'
import './0b-database-schema.css'

type MessageState = {
  status: 'idle' | 'loading' | 'success' | 'error'
  messageText: string
}

const TestDatabaseSchema = observer(() => {
  const [checkMessageState, setCheckMessageState] = useState<MessageState>({
    status: 'idle',
    messageText: '',
  })
  const [reinitMessageState, setReinitMessageState] = useState<MessageState>({
    status: 'idle',
    messageText: '',
  })
  const [isConfirmVisible, setIsConfirmVisible] = useState(false)

  const isLocked = serviceStore.isDatabaseSchemaChecking || serviceStore.isDatabaseReiniting

  return (
    <div className="test-item-database-schema-root">
      <div className="ui-page-head">
        <div className="ui-page-title">database schema</div>
        <div className="ui-page-desc">
          Check verifies required tables and columns. Re-init runs init_db.sql and event_push.sql on the current database.
        </div>
      </div>

      <div className="test-item-database-schema-section">
        <div className="ui-area-title">1. schema check</div>
        <div className="ui-control-btn-group test-item-database-schema-line">
          <button
            type="button"
            className="ui-control-btn"
            disabled={isLocked}
            onClick={async () => {
              setCheckMessageState({
                status: 'loading',
                messageText: 'Checking database schema',
              })
              const result = await serviceStore.requestCheckDatabaseSchema()
              setCheckMessageState({
                status: result.isSuccess ? 'success' : 'error',
                messageText: result.messageText,
              })
            }}
          >
            <span>Check DB Schema</span>
          </button>
          <span className="test-item-database-schema-desc-text">POST /database/check</span>
        </div>
        <MessageBar
          data={{
            messageState: checkMessageState,
            idleText: 'ready',
            contentItems: buildMessageBarItems(checkMessageState.messageText, 'ready'),
          }}
          config={{
            isBusy: checkMessageState.status === 'loading',
            isOneLine: true,
            isPersistent: true,
          }}
          onEvent={(eventType) => {
            if (eventType === 'dismissMessageRequest') {
              setCheckMessageState({ status: 'idle', messageText: '' })
            }
          }}
        />
      </div>

      <hr className="ui-divider" />

      <div className="test-item-database-schema-section">
        <div className="ui-area-title">2. re-initialize</div>
        <div className="ui-control-btn-group test-item-database-schema-line">
          <button
            type="button"
            className="ui-control-btn is-danger"
            disabled={isLocked}
            onClick={() => setIsConfirmVisible(true)}
          >
            <span>Re-Init Database</span>
          </button>
          <span className="test-item-database-schema-desc-text">POST /database/reinit (W permission)</span>
        </div>
        <MessageBar
          data={{
            messageState: reinitMessageState,
            idleText: 'ready',
            contentItems: buildMessageBarItems(reinitMessageState.messageText, 'ready'),
          }}
          config={{
            isBusy: reinitMessageState.status === 'loading',
            isOneLine: true,
            isPersistent: true,
          }}
          onEvent={(eventType) => {
            if (eventType === 'dismissMessageRequest') {
              setReinitMessageState({ status: 'idle', messageText: '' })
            }
          }}
        />
      </div>

      {isConfirmVisible ? (
        <PanelPopup
          type="confirm"
          title="Confirm Re-Init"
          message="Run init_db.sql and event_push.sql on current database?"
          confirmText="Re-Init"
          cancelText="Cancel"
          isDanger={true}
          onCancel={() => setIsConfirmVisible(false)}
          onConfirm={async () => {
            setIsConfirmVisible(false)
            setReinitMessageState({
              status: 'loading',
              messageText: 'Submitting re-init request',
            })
            const result = await serviceStore.requestReinitDatabase()
            setReinitMessageState({
              status: result.isSuccess ? 'success' : 'error',
              messageText: result.messageText,
            })
          }}
        />
      ) : null}
    </div>
  )
})

export default TestDatabaseSchema
