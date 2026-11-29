import { useState, type FormEvent } from 'react';
import { BarChart3, Sliders } from 'lucide-react';
import { apiClient } from '../services/api';
import type {
  MonitoringMetricsResponse,
  ServiceHealthStatus,
  ServiceStatusSummary,
} from '../types/api';
import { ServiceHealthBadge, formatTimestamp } from './StatusBadges';

interface MonitoringSectionProps {
  metricsData: MonitoringMetricsResponse | null;
  servicesSummary: ServiceStatusSummary[];
  backendReachable: boolean;
  onTelemetryUpdated: (newlyCreatedIncidentIds: string[]) => Promise<void>;
  onNotifyError: (message: string) => void;
}

export function MonitoringSection({
  metricsData,
  servicesSummary,
  backendReachable,
  onTelemetryUpdated,
  onNotifyError,
}: MonitoringSectionProps) {
  const [showSimPanel, setShowSimPanel] = useState(false);
  const [simService, setSimService] = useState('payment-api');
  const [simHealth, setSimHealth] = useState<ServiceHealthStatus>('degraded');
  const [simErrorRate, setSimErrorRate] = useState('0.28');
  const [simLatency, setSimLatency] = useState('2200');
  const [simCpu, setSimCpu] = useState('68');
  const [simMem, setSimMem] = useState('74');
  const [simLog, setSimLog] = useState(
    '[SYNTHETIC] Database connection pool timeout on payment-api',
  );
  const [simSubmitting, setSimSubmitting] = useState(false);

  const snapshots = metricsData?.services ?? [];
  const maxLatency = Math.max(
    3500,
    ...snapshots.map((s) => s.response_time_ms),
  );

  async function handleSimulateSubmit(e: FormEvent) {
    e.preventDefault();
    setSimSubmitting(true);
    try {
      const resp = await apiClient.simulateServiceTelemetry(
        {
          service: simService.trim(),
          health_status: simHealth,
          error_rate: Number.parseFloat(simErrorRate) || 0,
          response_time_ms: Number.parseFloat(simLatency) || 0,
          cpu_usage_percent: Number.parseFloat(simCpu) || 0,
          memory_usage_percent: Number.parseFloat(simMem) || 0,
          recent_logs: simLog
            .split('\n')
            .map((l) => l.trim())
            .filter(Boolean),
        },
        true,
      );
      await onTelemetryUpdated(resp.newly_detected_incidents);
      setShowSimPanel(false);
    } catch (err) {
      onNotifyError(
        err instanceof Error ? err.message : 'Failed to update synthetic telemetry.',
      );
    } finally {
      setSimSubmitting(false);
    }
  }

  if (!backendReachable || !metricsData) {
    return (
      <div className="card" data-testid="monitoring-unavailable">
        <div className="card-header">
          <div>
            <h2 className="card-title">Service Monitoring & Telemetry</h2>
            <p className="card-subtitle">Real-time operational metrics from FastAPI backend</p>
          </div>
          <span className="badge badge-sev-critical">Telemetry Unavailable</span>
        </div>
        <div className="empty-state">
          <h3>Live Backend Telemetry Unavailable</h3>
          <p>
            Could not retrieve `/api/v1/monitoring/metrics` or `/api/v1/monitoring/services`.
            No cached or fabricated metrics are shown while the backend is unreachable.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div data-testid="monitoring-section" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="alert-banner info">
        <div className="alert-banner-body">
          <BarChart3 size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
          <div>
            <strong>Live Backend Connection (`{metricsData.data_source}`)</strong> — Displaying
            live telemetry retrieved from FastAPI (`/api/v1/monitoring/metrics` at{' '}
            {formatTimestamp(metricsData.collected_at)}).{' '}
            {metricsData.is_synthetic && (
              <span>
                Backend marks this feed as <code>is_synthetic: true</code> (controlled testbed).
              </span>
            )}
          </div>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => setShowSimPanel((prev) => !prev)}
        >
          <Sliders size={14} />
          {showSimPanel ? 'Close Simulator' : 'Simulate Anomaly'}
        </button>
      </div>

      {showSimPanel && (
        <div className="card">
          <h3 className="card-title" style={{ marginBottom: '4px' }}>
            Controlled Testbed Telemetry Simulator (`POST /api/v1/monitoring/simulate`)
          </h3>
          <p className="card-subtitle" style={{ marginBottom: '14px' }}>
            Inject synthetic degradation to verify backend threshold detection and deduplication rules.
          </p>
          <form onSubmit={handleSimulateSubmit}>
            <div className="form-grid">
              <div className="form-field">
                <label htmlFor="sim-service">Service</label>
                <select
                  id="sim-service"
                  className="select-control"
                  value={simService}
                  onChange={(e) => setSimService(e.target.value)}
                >
                  <option value="payment-api">payment-api</option>
                  <option value="auth-service">auth-service</option>
                  <option value="order-worker">order-worker</option>
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="sim-health">Health Status</label>
                <select
                  id="sim-health"
                  className="select-control"
                  value={simHealth}
                  onChange={(e) => setSimHealth(e.target.value as ServiceHealthStatus)}
                >
                  <option value="healthy">healthy</option>
                  <option value="degraded">degraded</option>
                  <option value="unavailable">unavailable</option>
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="sim-err">Error Rate (0.0–1.0)</label>
                <input
                  id="sim-err"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="input-control"
                  value={simErrorRate}
                  onChange={(e) => setSimErrorRate(e.target.value)}
                />
              </div>
              <div className="form-field">
                <label htmlFor="sim-lat">Latency (ms)</label>
                <input
                  id="sim-lat"
                  type="number"
                  min="0"
                  className="input-control"
                  value={simLatency}
                  onChange={(e) => setSimLatency(e.target.value)}
                />
              </div>
              <div className="form-field">
                <label htmlFor="sim-cpu">CPU (%)</label>
                <input
                  id="sim-cpu"
                  type="number"
                  min="0"
                  max="100"
                  className="input-control"
                  value={simCpu}
                  onChange={(e) => setSimCpu(e.target.value)}
                />
              </div>
              <div className="form-field">
                <label htmlFor="sim-mem">Memory (%)</label>
                <input
                  id="sim-mem"
                  type="number"
                  min="0"
                  max="100"
                  className="input-control"
                  value={simMem}
                  onChange={(e) => setSimMem(e.target.value)}
                />
              </div>
            </div>
            <div className="form-field" style={{ marginBottom: '12px' }}>
              <label htmlFor="sim-logs">Recent Logs</label>
              <textarea
                id="sim-logs"
                rows={2}
                className="input-control mono"
                value={simLog}
                onChange={(e) => setSimLog(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={simSubmitting}>
              {simSubmitting ? 'Applying…' : 'Apply Synthetic State & Evaluate Rules'}
            </button>
          </form>
        </div>
      )}

      <div className="two-col-grid">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Error Rate & Response Latency</h2>
              <p className="card-subtitle">
                Thresholds: Error Rate ≥ 10% · Response Time ≥ 1500 ms
              </p>
            </div>
            <span className="badge badge-synthetic">Live API</span>
          </div>

          <svg
            role="img"
            aria-label="Service response time comparison chart"
            viewBox={`0 0 520 ${Math.max(120, snapshots.length * 52 + 20)}`}
            style={{ width: '100%', height: 'auto', display: 'block', marginBottom: '12px' }}
          >
            {snapshots.map((svc, idx) => {
              const y = idx * 50 + 16;
              const widthPct = Math.min(1, svc.response_time_ms / maxLatency);
              const barW = Math.max(6, Math.round(widthPct * 300));
              const barColor =
                svc.response_time_ms >= 3000
                  ? '#f43f5e'
                  : svc.response_time_ms >= 1500
                    ? '#fb923c'
                    : '#38bdf8';

              return (
                <g key={svc.service} transform={`translate(0, ${y})`}>
                  <text x="0" y="14" fill="#f8fafc" fontSize="12" fontFamily="monospace">
                    {svc.service}
                  </text>
                  <rect x="135" y="2" width="300" height="16" rx="6" fill="#172033" />
                  <rect x="135" y="2" width={barW} height="16" rx="6" fill={barColor} />
                  <text x="445" y="14" fill="#94a3b8" fontSize="12" fontFamily="monospace">
                    {svc.response_time_ms.toFixed(0)} ms
                  </text>
                  <text x="135" y="32" fill="#64748b" fontSize="11">
                    Error rate: {(svc.error_rate * 100).toFixed(2)}%
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">CPU & Memory Utilization</h2>
              <p className="card-subtitle">Saturation threshold: ≥ 90% utilization</p>
            </div>
            <span className="badge badge-synthetic">Live API</span>
          </div>

          {snapshots.map((svc) => (
            <div
              key={svc.service}
              style={{
                paddingBottom: '12px',
                marginBottom: '12px',
                borderBottom: '1px solid var(--border-subtle)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
                <strong className="mono">{svc.service}</strong>
                <ServiceHealthBadge status={svc.health_status} />
              </div>

              <div className="chart-row">
                <div className="chart-row-header">
                  <span style={{ color: 'var(--text-secondary)' }}>CPU</span>
                  <span className="mono">{svc.cpu_usage_percent.toFixed(1)}%</span>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{
                      width: `${Math.min(100, svc.cpu_usage_percent)}%`,
                      backgroundColor:
                        svc.cpu_usage_percent >= 90 ? 'var(--sev-critical)' : 'var(--accent-blue)',
                    }}
                  />
                </div>
              </div>

              <div className="chart-row" style={{ marginBottom: 0 }}>
                <div className="chart-row-header">
                  <span style={{ color: 'var(--text-secondary)' }}>Memory</span>
                  <span className="mono">{svc.memory_usage_percent.toFixed(1)}%</span>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{
                      width: `${Math.min(100, svc.memory_usage_percent)}%`,
                      backgroundColor:
                        svc.memory_usage_percent >= 90
                          ? 'var(--sev-critical)'
                          : 'var(--accent-indigo)',
                    }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Service Telemetry & Recent Logs</h2>
            <p className="card-subtitle">
              Combined view of `/api/v1/monitoring/services` and `/api/v1/monitoring/metrics`
            </p>
          </div>
        </div>

        <div className="kpi-grid">
          {snapshots.map((svc) => {
            const summary = servicesSummary.find((s) => s.service === svc.service);
            return (
              <div
                key={svc.service}
                style={{
                  backgroundColor: 'var(--bg-elevated)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: '8px',
                  padding: '14px',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px' }}>
                  <strong className="mono">{svc.service}</strong>
                  <ServiceHealthBadge status={svc.health_status} />
                </div>
                <div style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '8px' }}>
                  Active Incidents:{' '}
                  <strong className="mono" style={{ color: 'var(--text-primary)' }}>
                    {summary ? summary.active_incident_count : 0}
                  </strong>
                </div>
                <div className="log-box" style={{ maxHeight: '110px' }}>
                  {svc.recent_logs.map((log, idx) => (
                    <div key={`${idx}-${log}`} className="log-line">
                      {log}
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
