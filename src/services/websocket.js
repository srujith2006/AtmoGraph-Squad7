/**
 * Dedicated Resilient WebSocket Client for AtmoGraph Real-Time Streaming.
 * Implements jittered exponential backoff reconnection, retry telemetry,
 * manual reconnect support, and periodic heartbeat pings.
 */

const DEFAULT_BASE_URL = import.meta.env.VITE_API_URL ?? '';

export function resolveWebSocketUrl() {
  if (import.meta.env.VITE_WS_URL) {
    return import.meta.env.VITE_WS_URL;
  }
  if (DEFAULT_BASE_URL) {
    return DEFAULT_BASE_URL.replace(/^http/, 'ws') + '/ws/ripple-stream';
  }
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws/ripple-stream`;
}

export function createRippleSocket({ onMessage, onStatusChange, onReconnectAttempt }) {
  let ws = null;
  let closedByUser = false;
  let retryAttempt = 0;
  let reconnectTimer = null;
  let heartbeatTimer = null;

  const clientId = `ui-${Math.random().toString(36).slice(2, 8)}`;

  function clearTimers() {
    if (reconnectTimer) clearTimeout(reconnectTimer);
    if (heartbeatTimer) clearInterval(heartbeatTimer);
    reconnectTimer = null;
    heartbeatTimer = null;
  }

  function connect() {
    if (closedByUser) return;
    clearTimers();
    onStatusChange?.(retryAttempt > 0 ? 'reconnecting' : 'connecting');

    try {
      const wsUrl = resolveWebSocketUrl();
      ws = new WebSocket(`${wsUrl}?client_id=${clientId}`);
    } catch {
      scheduleReconnect();
      return;
    }

    ws.onopen = () => {
      const hadDropped = retryAttempt > 0;
      retryAttempt = 0;
      onReconnectAttempt?.(0);
      onStatusChange?.('connected');
      if (hadDropped) {
        onMessage?.({ type: 'ws_reconnected', client_id: clientId });
      }
      heartbeatTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'ping' }));
        }
      }, 25000);
    };

    ws.onmessage = (event) => {
      try {
        const parsed = JSON.parse(event.data);
        if (parsed?.type !== 'pong') {
          onMessage?.(parsed);
        }
      } catch {
        // ignore non-JSON frames
      }
    };

    ws.onclose = () => {
      clearTimers();
      if (!closedByUser) {
        onStatusChange?.('reconnecting');
        scheduleReconnect();
      } else {
        onStatusChange?.('disconnected');
      }
    };

    ws.onerror = () => {
      ws?.close();
    };
  }

  function scheduleReconnect() {
    if (closedByUser) return;
    retryAttempt += 1;
    onReconnectAttempt?.(retryAttempt);
    // Exponential backoff with +/- 20% jitter capped at 15s
    const baseDelay = Math.min(15000, 1000 * Math.pow(2, retryAttempt - 1));
    const jitter = baseDelay * 0.2 * (Math.random() * 2 - 1);
    const delay = Math.max(500, Math.round(baseDelay + jitter));
    reconnectTimer = setTimeout(connect, delay);
  }

  connect();

  return {
    sendRippleTrigger(nodeId, severity = 'CRITICAL') {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(
          JSON.stringify({
            type: 'simulate_ripple',
            node_id: nodeId,
            severity,
          })
        );
        return true;
      }
      return false;
    },
    reconnectNow() {
      if (closedByUser) return;
      retryAttempt = 0;
      onReconnectAttempt?.(0);
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
      } else {
        connect();
      }
    },
    close() {
      closedByUser = true;
      clearTimers();
      ws?.close();
    },
  };
}
