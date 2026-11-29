import { Activity, AlertOctagon, AlertTriangle, CheckCircle2, Server } from 'lucide-react';
import type {
  HealthResponse,
  Incident,
  ServiceStatusSummary,
} from '../types/api';
import {
  IncidentStatusBadge,
  ServiceHealthBadge,
  SeverityBadge,
  formatTimestamp,
} from './StatusBadges';

interface OverviewSectionProps {
  health: HealthResponse | null;
  incidents: Incident[];
  services: ServiceStatusSummary[];
  loading: boolean;
  backendReachable: boolean;
  onSelectIncident: (incidentId: string) => void;
  onNavigateTab: (tab: 'incidents' | 'monitoring' | 'investigation') => void;
}

export function OverviewSection({
  health,
  incidents,
  services,
  loading,
  backendReachable,
  onSelectIncident,
  onNavigateTab,
}: OverviewSectionProps) {
  const activeIncidents = incidents.filter(
    (inc) => inc.status === 'detected' || inc.status === 'investigating',
  );
  const criticalActiveCount = activeIncidents.filter(
    (inc) => inc.severity === 'critical',
  ).length;
  const healthyServicesCount = services.filter(
    (svc) => svc.health_status === 'healthy',
  ).length;

  const overallStatusLabel = !backendReachable
    ? 'Backend Unreachable'
    : criticalActiveCount > 0
      ? 'Critical Incident Active'
      : activeIncidents.length > 0
        ? 'Degraded — Active Incidents'
        : health?.status === 'healthy'
          ? 'All Systems Operational'
          : 'Degraded';

  const recentIncidents = incidents.slice(0, 6);

  return (
    <div data-testid="overview-section" style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <div className="kpi-grid">
        <div className="card">
          <div className="kpi-label">
            <span>Overall System Health</span>
            {backendReachable && activeIncidents.length === 0 ? (
              <CheckCircle2 size={16} color="var(--status-healthy)" />
            ) : (
              <AlertTriangle size={16} color="var(--sev-high)" />
            )}
          </div>
          <div className="kpi-value" style={{ fontSize: '20px', marginTop: '12px' }}>
            {loading && !health ? 'Checking…' : overallStatusLabel}
          </div>
          <div className="kpi-meta">
            {health
              ? `DB: ${health.database} · AI Engine: ${health.ai_engine_ready ? 'Ready' : 'Unavailable'}`
              : 'Waiting for FastAPI /api/v1/health'}
          </div>
        </div>

        <div className="card">
          <div className="kpi-label">
            <span>Active Incidents</span>
            <Activity size={16} color="var(--accent-blue)" />
          </div>
          <div className="kpi-value" data-testid="kpi-active-incidents">
            {backendReachable ? activeIncidents.length : '—'}
          </div>
          <div className="kpi-meta">
            {backendReachable
              ? `${incidents.length} total recorded in SQLite`
              : 'Live data unavailable'}
          </div>
        </div>

        <div className="card">
          <div className="kpi-label">
            <span>Critical Active Incidents</span>
            <AlertOctagon size={16} color="var(--sev-critical)" />
          </div>
          <div
            className="kpi-value"
            data-testid="kpi-critical-incidents"
            style={{
              color: criticalActiveCount > 0 ? 'var(--sev-critical)' : 'var(--text-primary)',
            }}
          >
            {backendReachable ? criticalActiveCount : '—'}
          </div>
          <div className="kpi-meta">
            {criticalActiveCount > 0
              ? 'Immediate on-call attention required'
              : 'No critical incidents active'}
          </div>
        </div>

        <div className="card">
          <div className="kpi-label">
            <span>Monitored Services</span>
            <Server size={16} color="var(--status-healthy)" />
          </div>
          <div className="kpi-value">
            {backendReachable && services.length > 0
              ? `${healthyServicesCount} / ${services.length}`
              : '—'}
          </div>
          <div className="kpi-meta">
            {backendReachable && services.length > 0
              ? 'Healthy services (synthetic testbed)'
              : 'No service telemetry available'}
          </div>
        </div>
      </div>

      <div className="two-col-grid">
        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Recent Incident Activity</h2>
              <p className="card-subtitle">Latest incidents retrieved from SQLite</p>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => onNavigateTab('incidents')}
            >
              View All
            </button>
          </div>

          {!backendReachable ? (
            <div className="empty-state">
              <h3>Incident Feed Unavailable</h3>
              <p>Connect to the FastAPI backend to load recorded incidents.</p>
            </div>
          ) : recentIncidents.length === 0 ? (
            <div className="empty-state">
              <h3>No Incidents Recorded</h3>
              <p>
                Zero incidents exist in SQLite right now. Create an incident or simulate a
                monitoring threshold breach in the Monitoring tab.
              </p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Service</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th>Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {recentIncidents.map((incident) => (
                    <tr
                      key={incident.incident_id}
                      onClick={() => onSelectIncident(incident.incident_id)}
                    >
                      <td className="mono">{incident.incident_id}</td>
                      <td>{incident.service}</td>
                      <td>
                        <SeverityBadge severity={incident.severity} />
                      </td>
                      <td>
                        <IncidentStatusBadge status={incident.status} />
                      </td>
                      <td style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                        {formatTimestamp(incident.timestamp)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h2 className="card-title">Service Health Summary</h2>
              <p className="card-subtitle">Controlled synthetic services monitored by backend</p>
            </div>
            <button
              type="button"
              className="btn"
              onClick={() => onNavigateTab('monitoring')}
            >
              Open Metrics
            </button>
          </div>

          {!backendReachable ? (
            <div className="empty-state">
              <h3>Service Health Unavailable</h3>
              <p>Backend monitoring endpoint could not be reached.</p>
            </div>
          ) : services.length === 0 ? (
            <div className="empty-state">
              <h3>No Monitored Services</h3>
              <p>No service summaries returned by `/api/v1/monitoring/services`.</p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Service</th>
                    <th>Health</th>
                    <th>Error Rate</th>
                    <th>Latency</th>
                    <th>Active Alerts</th>
                  </tr>
                </thead>
                <tbody>
                  {services.map((svc) => (
                    <tr key={svc.service} onClick={() => onNavigateTab('monitoring')}>
                      <td className="mono">{svc.service}</td>
                      <td>
                        <ServiceHealthBadge status={svc.health_status} />
                      </td>
                      <td className="mono">{(svc.error_rate * 100).toFixed(1)}%</td>
                      <td className="mono">{svc.response_time_ms.toFixed(0)} ms</td>
                      <td className="mono">{svc.active_incident_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
