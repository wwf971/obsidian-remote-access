export function buildMessageBarItems(messageText: string, idleText: string) {
  return [
    { id: 'message', type: 'text', text: messageText || idleText },
    ...(messageText ? [{ id: 'dismiss', type: 'button', buttonKind: 'dismiss', text: 'Dismiss' }] : []),
  ]
}
