import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Filter, Plus, RefreshCw } from 'lucide-react';
import { AnimatedContent } from './MotionPrimitives';
import { apiClient } from '../services/api';
import type {
  Incident,
  IncidentFilters,
  IncidentSeverity,
  IncidentStatus,
} from '../types/api';
import {
  IncidentStatusBadge,
  SeverityBadge,
  formatTimestamp,
} from './StatusBadges';

interface IncidentsSectionProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  filters: IncidentFilters;
  loading: boolean;
  backendReachable: boolean;
  onSelectIncident: (incidentId: string) => void;
  onChangeFilters: (next: IncidentFilters) => void;
  onIncidentMutated: (updated?: Incident) => Promise<void>;
  onNotifyError: (message: string) => void;
  onOpenInvestigationTab: () => void;
}

const ALL_STATUSES: IncidentStatus[] = [
  'detected',
  'investigating',
  'resolved',
  'dismissed',
];
const ALL_SEVERITIES: IncidentSeverity[] = ['critical', 'high', 'medium', 'low'];

export function IncidentsSection({
  incidents,
  selectedIncidentId,
  filters,
  loading,
  backendReachable,
  onSelectIncident,
  onChangeFilters,
  onIncidentMutated,
  onNotifyError,
  onOpenInvestigationTab,
}: IncidentsSectionProps) {
  const [detailedIncident, setDetailedIncident] = useState<Incident | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [statusUpdating, setStatusUpdating] = useState(false);

  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newService, setNewService] = useState('payment-api');
  const [newSeverity, setNewSeverity] = useState<IncidentSeverity>('high');
  const [newDescription, setNewDescription] = useState('');
  const [newLogs, setNewLogs] = useState('Database connection failed\nRequest returned HTTP 500');
  const [newErrorRate, setNewErrorRate] = useState('0.35');
  const [newLatencyMs, setNewLatencyMs] = useState('2400');
  const [creating, setCreating] = useState(false);

  const onNotifyErrorRef = useRef(onNotifyError);
  const incidentsRef = useRef(incidents);
  onNotifyErrorRef.current = onNotifyError;
  incidentsRef.current = incidents;

  useEffect(() => {
    if (!selectedIncidentId || !backendReachable) {
      setDetailedIncident(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    apiClient
      .getIncident(selectedIncidentId)
      .then((record) => {
        if (!cancelled) {
          setDetailedIncident(record);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          const fallback =
            incidentsRef.current.find((i) => i.incident_id === selectedIncidentId) ?? null;
          setDetailedIncident(fallback);
          onNotifyErrorRef.current(
            err instanceof Error ? err.message : 'Failed to load incident details.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setDetailLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [selectedIncidentId, backendReachable]);

  useEffect(() => {
    if (!selectedIncidentId) return;
    const updatedFromList = incidents.find((i) => i.incident_id === selectedIncidentId);
    if (updatedFromList) {
      setDetailedIncident((prev) => (prev ? updatedFromList : prev));
    }
  }, [incidents, selectedIncidentId]);

  async function handleStatusChange(nextStatus: IncidentStatus) {
    if (!detailedIncident) return;
    setStatusUpdating(true);
    try {
      const updated = await apiClient.updateIncidentStatus(
        detailedIncident.incident_id,
        nextStatus,
      );
      setDetailedIncident(updated);
      await onIncidentMutated(updated);
    } catch (err) {
      onNotifyError(
        err instanceof Error ? err.message : 'Failed to update incident status.',
      );
    } finally {
      setStatusUpdating(false);
    }
  }

  async function handleCreateIncident(e: FormEvent) {
    e.preventDefault();
    if (!newDescription.trim()) {
      onNotifyError('Incident description is required.');
      return;
    }
    setCreating(true);
    try {
      const parsedErrorRate = Number.parseFloat(newErrorRate);
      const parsedLatency = Number.parseFloat(newLatencyMs);
      const logsList = newLogs
        .split('\n')
        .map((line) => line.trim())
        .filter(Boolean);

      const created = await apiClient.createIncident({
        service: newService.trim(),
        severity: newSeverity,
        description: newDescription.trim(),
        logs: logsList,
        metrics: {
          ...(Number.isFinite(parsedErrorRate) ? { error_rate: parsedErrorRate } : {}),
          ...(Number.isFinite(parsedLatency) ? { response_time_ms: parsedLatency } : {}),
        },
      });
      setNewDescription('');
      setShowCreateForm(false);
      await onIncidentMutated(created);
      onSelectIncident(created.incident_id);
    } catch (err) {
      onNotifyError(err instanceof Error ? err.message : 'Failed to create incident.');
    } finally {
      setCreating(false);
    }
  }

  return (
    <AnimatedContent>
    <div data-testid="incidents-section" className="space-y-5">
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Incident Management</h2>
            <p className="card-subtitle">
              Query, filter, inspect, and update persistent SQLite incidents via `/api/v1/incidents`
            </p>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!backendReachable}
            onClick={() => setShowCreateForm((prev) => !prev)}
          >
            <Plus size={15} />
            {showCreateForm ? 'Close Form' : 'Report Incident'}
          </button>
        </div>

        {showCreateForm && (
          <form
            onSubmit={handleCreateIncident}
            style={{
              padding: '16px',
              marginBottom: '16px',
              borderRadius: '8px',
              backgroundColor: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
            }}
          >
            <h3 style={{ margin: '0 0 12px', fontSize: '14px' }}>Create New Incident Record</h3>
            <div className="form-grid">
              <div className="form-field">
                <label htmlFor="inc-service">Service Name</label>
                <input
                  id="inc-service"
                  className="input-control"
                  value={newService}
                  onChange={(e) => setNewService(e.target.value)}
                  required
                />
              </div>
              <div className="form-field">
                <label htmlFor="inc-severity">Severity</label>
                <select
                  id="inc-severity"
                  className="select-control"
                  value={newSeverity}
                  onChange={(e) => setNewSeverity(e.target.value as IncidentSeverity)}
                >
                  {ALL_SEVERITIES.map((sev) => (
                    <option key={sev} value={sev}>
                      {sev.toUpperCase()}
                    </option>
                  ))}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="inc-err-rate">Error Rate (0.0 – 1.0)</label>
                <input
                  id="inc-err-rate"
                  type="number"
                  step="0.01"
                  min="0"
                  max="1"
                  className="input-control"
                  value={newErrorRate}
                  onChange={(e) => setNewErrorRate(e.target.value)}
                />
              </div>
              <div className="form-field">
                <label htmlFor="inc-latency">Response Time (ms)</label>
                <input
                  id="inc-latency"
                  type="number"
                  min="0"
                  className="input-control"
                  value={newLatencyMs}
                  onChange={(e) => setNewLatencyMs(e.target.value)}
                />
              </div>
            </div>
            <div className="form-field" style={{ marginBottom: '12px' }}>
              <label htmlFor="inc-desc">Description</label>
              <input
                id="inc-desc"
                className="input-control"
                placeholder="Summarize observed symptoms..."
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
                required
              />
            </div>
            <div className="form-field" style={{ marginBottom: '12px' }}>
              <label htmlFor="inc-logs">Application Logs (one per line)</label>
              <textarea
                id="inc-logs"
                rows={3}
                className="input-control mono"
                value={newLogs}
                onChange={(e) => setNewLogs(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? 'Saving…' : 'Create Incident'}
            </button>
          </form>
        )}

        <div className="filter-bar">
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', color: 'var(--text-secondary)', fontSize: '12px' }}>
            <Filter size={14} /> Filters:
          </span>
          <select
            aria-label="Filter by severity"
            className="select-control"
            value={filters.severity ?? ''}
            onChange={(e) =>
              onChangeFilters({
                ...filters,
                severity: (e.target.value || '') as IncidentSeverity | '',
              })
            }
          >
            <option value="">All Severities</option>
            {ALL_SEVERITIES.map((sev) => (
              <option key={sev} value={sev}>
                {sev.toUpperCase()}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            className="select-control"
            value={filters.status ?? ''}
            onChange={(e) =>
              onChangeFilters({
                ...filters,
                status: (e.target.value || '') as IncidentStatus | '',
              })
            }
          >
            <option value="">All Statuses</option>
            {ALL_STATUSES.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>

          <input
            aria-label="Filter by service"
            className="input-control"
            placeholder="Service name (e.g. payment-api)"
            value={filters.service ?? ''}
            onChange={(e) =>
              onChangeFilters({
                ...filters,
                service: e.target.value,
              })
            }
          />

          {(filters.severity || filters.status || filters.service) && (
            <button
              type="button"
              className="btn"
              onClick={() => onChangeFilters({ severity: '', status: '', service: '' })}
            >
              Reset
            </button>
          )}
        </div>

        {!backendReachable ? (
          <div className="empty-state">
            <h3>Backend Connection Offline</h3>
            <p>Unable to fetch incidents from `/api/v1/incidents`. Ensure the backend server is running.</p>
          </div>
        ) : loading && incidents.length === 0 ? (
          <div className="empty-state">
            <RefreshCw size={20} />
            <h3>Loading Incidents…</h3>
          </div>
        ) : incidents.length === 0 ? (
          <div className="empty-state">
            <h3>No Matching Incidents</h3>
            <p>No incidents matched your current filter criteria in SQLite.</p>
          </div>
        ) : (
          <div className="table-wrapper">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Incident ID</th>
                  <th>Service</th>
                  <th>Description</th>
                  <th>Severity</th>
                  <th>Status</th>
                  <th>Timestamp</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => (
                  <tr
                    key={inc.incident_id}
                    className={
                      inc.incident_id === selectedIncidentId ? 'selected-row' : undefined
                    }
                    onClick={() => onSelectIncident(inc.incident_id)}
                  >
                    <td className="mono">{inc.incident_id}</td>
                    <td className="mono">{inc.service}</td>
                    <td style={{ maxWidth: '380px' }}>{inc.description}</td>
                    <td>
                      <SeverityBadge severity={inc.severity} />
                    </td>
                    <td>
                      <IncidentStatusBadge status={inc.status} />
                    </td>
                    <td style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      {formatTimestamp(inc.timestamp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {selectedIncidentId && (
        <div className="card" data-testid="incident-detail-panel">
          {detailLoading && !detailedIncident ? (
            <p style={{ color: 'var(--text-secondary)' }}>Loading incident details…</p>
          ) : detailedIncident ? (
            <>
              <div className="card-header">
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                    <h2 className="card-title mono">{detailedIncident.incident_id}</h2>
                    <SeverityBadge severity={detailedIncident.severity} />
                    <IncidentStatusBadge status={detailedIncident.status} />
                  </div>
                  <p className="card-subtitle">
                    Service: <strong className="mono">{detailedIncident.service}</strong> · Detected:{' '}
                    {formatTimestamp(detailedIncident.timestamp)}
                  </p>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                  <label htmlFor="detail-status-select" style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    Update Status:
                  </label>
                  <select
                    id="detail-status-select"
                    className="select-control"
                    disabled={statusUpdating}
                    value={detailedIncident.status}
                    onChange={(e) => handleStatusChange(e.target.value as IncidentStatus)}
                  >
                    {ALL_STATUSES.map((st) => (
                      <option key={st} value={st}>
                        {st}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={onOpenInvestigationTab}
                  >
                    Investigate with AI
                  </button>
                </div>
              </div>

              <p style={{ margin: '0 0 16px', fontSize: '14px' }}>
                {detailedIncident.description}
              </p>

              <div className="two-col-grid">
                <div>
                  <h3 style={{ fontSize: '13px', margin: '0 0 8px', color: 'var(--text-secondary)' }}>
                    Associated Logs ({detailedIncident.logs.length})
                  </h3>
                  {detailedIncident.logs.length === 0 ? (
                    <div className="empty-state" style={{ padding: '16px' }}>
                      No logs attached to this incident.
                    </div>
                  ) : (
                    <div className="log-box">
                      {detailedIncident.logs.map((line, index) => (
                        <div key={`${index}-${line}`} className="log-line">
                          [{index + 1}] {line}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div>
                  <h3 style={{ fontSize: '13px', margin: '0 0 8px', color: 'var(--text-secondary)' }}>
                    Associated Metrics
                  </h3>
                  {Object.keys(detailedIncident.metrics).length === 0 ? (
                    <div className="empty-state" style={{ padding: '16px' }}>
                      No metrics attached to this incident.
                    </div>
                  ) : (
                    <div className="metric-kv-grid">
                      {Object.entries(detailedIncident.metrics).map(([key, val]) => (
                        <div key={key} className="metric-kv-item">
                          <div className="metric-kv-key">{key}</div>
                          <div className="metric-kv-val">
                            {key === 'error_rate'
                              ? `${(val * 100).toFixed(1)}%`
                              : Number.isInteger(val)
                                ? val
                                : val.toFixed(2)}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : null}
        </div>
      )}
    </div>
    </AnimatedContent>
  );
}
