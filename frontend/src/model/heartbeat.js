const HEARTBEAT_URL = '/api/heartbeat'
const HEARTBEAT_INTERVAL_MS = 5000

function sendHeartbeatFetch() {
  if (typeof fetch !== 'function') return
  fetch(HEARTBEAT_URL, { method: 'POST', keepalive: true }).catch(() => {})
}

function sendHeartbeatBeacon() {
  if (typeof navigator !== 'undefined' && typeof navigator.sendBeacon === 'function') {
    navigator.sendBeacon(HEARTBEAT_URL)
  } else {
    sendHeartbeatFetch()
  }
}

if (typeof window !== 'undefined') {
  sendHeartbeatFetch()
  window.setInterval(sendHeartbeatFetch, HEARTBEAT_INTERVAL_MS)
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') {
        sendHeartbeatBeacon()
      }
    })
  }
}
