/**
 * AtmoGraph API & WebSocket Integration Service
 * Connects React UI to FastAPI REST, GNN Prediction, NLP Ingestion,
 * Auth, Telemetry Profiler, and Real-Time WebSocket endpoints.
 */

const BASE_URL = import.meta.env.VITE_API_URL ?? '';
const WS_URL =
  import.meta.env.VITE_WS_URL ||
  (BASE_URL
    ? BASE_URL.replace(/^http/, 'ws') + '/ws/ripple-stream'
    : `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/ripple-stream`);

async function safeJsonFetch(url, options = {}) {
  const res = await fetch(url, options);
  const rateLimit = {
    limit: res.headers.get('X-RateLimit-Limit'),
    remaining: res.headers.get('X-RateLimit-Remaining'),
    reset: res.headers.get('X-RateLimit-Reset'),
  };
  if (!res.ok) {
    let errDetail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      errDetail = errBody?.error?.message || errBody?.detail || errDetail;
    } catch {
      // ignore non-JSON error
    }
    throw new Error(errDetail);
  }
  const data = await res.json();
  return { data, rateLimit };
}

export async function fetchHealth() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/health`);
    return data;
  } catch (err) {
    console.warn('API health check unreachable:', err);
    return null;
  }
}

export async function fetchNeo4jHealth() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/health/neo4j`);
    return data;
  } catch (err) {
    console.warn('Neo4j health check unreachable:', err);
    return null;
  }
}

export async function fetchGraphTopology() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/graph/topology`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch live topology from backend, using fallback:', err);
    return null;
  }
}

export async function fetchSyntheticTopology(nodeCount = 60, edgeDensity = 1.6) {
  const { data } = await safeJsonFetch(
    `${BASE_URL}/api/v1/graph/synthetic?node_count=${nodeCount}&edge_density=${edgeDensity}`
  );
  return data;
}

export async function fetchGraphMetrics() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/graph/metrics`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch live metrics, using fallback:', err);
    return null;
  }
}

export async function simulateDisruption(
  targetNodeId,
  severity = 'High',
  description = 'Port strike & congestion delay',
  delayAddedDays = 14.0
) {
  const { data } = await safeJsonFetch(
    `${BASE_URL}/api/v1/graph/simulate-disruption`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        target_node_id: targetNodeId,
        new_risk_level: severity,
        disruption_description: description,
        delay_added_days: Number(delayAddedDays) || 14.0,
      }),
    }
  );
  return data;
}

export async function runRipplePrediction(
  rootNodeId,
  severity = 'HIGH',
  alertId = null
) {
  const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/predictions/ripple`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      root_node_id: rootNodeId,
      severity: String(severity).toUpperCase(),
      alert_id: alertId,
    }),
  });
  return data;
}

export async function fetchLatestPrediction() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/predictions/latest`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch latest GNN prediction:', err);
    return null;
  }
}

export async function fetchNlpAlerts(severity = null) {
  try {
    const query = severity ? `?severity=${encodeURIComponent(severity)}` : '';
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/nlp/alerts${query}`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch NLP alerts:', err);
    return [];
  }
}

export async function ingestNlpNews(payload) {
  const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/nlp/ingest`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return data;
}

export async function fetchProfilerTelemetry() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/telemetry/profiler`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch profiler telemetry:', err);
    return null;
  }
}

export async function resetProfilerTelemetry() {
  const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/telemetry/profiler`, {
    method: 'DELETE',
  });
  return data;
}

export async function fetchWsStatus() {
  try {
    const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/ws/status`);
    return data;
  } catch (err) {
    console.warn('Failed to fetch WS status:', err);
    return null;
  }
}

export async function loginWithCredentials(username, password) {
  const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/auth/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  return data;
}

export async function fetchCurrentUserProfile(token) {
  const { data } = await safeJsonFetch(`${BASE_URL}/api/v1/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return data;
}

/**
 * Create a resilient WebSocket connection to /ws/ripple-stream with
 * exponential backoff reconnection and heartbeat pings.
 */
export function createRippleSocket({ onMessage, onStatusChange }) {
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
    onStatusChange?.('connecting');

    try {
      ws = new WebSocket(`${WS_URL}?client_id=${clientId}`);
    } catch {
      scheduleReconnect();
      return;
    }

    ws.onopen = () => {
      retryAttempt = 0;
      onStatusChange?.('connected');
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
    const delay = Math.min(15000, 1000 * Math.pow(2, retryAttempt));
    retryAttempt += 1;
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
    close() {
      closedByUser = true;
      clearTimers();
      ws?.close();
    },
  };
}
