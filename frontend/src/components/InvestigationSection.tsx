import { useCallback, useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import {
  AlertCircle,
  BrainCircuit,
  FileSearch,
  Play,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import { AnimatedContent } from './MotionPrimitives';
import { EChart } from './EChart';
import { useTheme } from '../context/ThemeContext';
import { apiClient } from '../services/api';
import type {
  HealthResponse,
  Incident,
  InvestigationReport,
} from '../types/api';
import { IncidentStatusBadge, SeverityBadge, formatTimestamp } from './StatusBadges';

interface InvestigationSectionProps {
  incidents: Incident[];
  selectedIncidentId: string | null;
  health: HealthResponse | null;
  backendReachable: boolean;
  reportsByIncidentId?: Record<string, InvestigationReport>;
  onSelectIncident: (incidentId: string) => void;
  onReportLoaded?: (incidentId: string, report: InvestigationReport | null) => void;
  onInvestigationCompleted?: (report: InvestigationReport) => Promise<void>;
  onOpenReviewTab?: (incidentId: string) => void;
}

export function InvestigationSection({
  incidents,
  selectedIncidentId,
  health,
  backendReachable,
  reportsByIncidentId = {},
  onSelectIncident,
  onReportLoaded,
  onInvestigationCompleted,
  onOpenReviewTab,
}: InvestigationSectionProps) {
  const activeId = selectedIncidentId ?? incidents[0]?.incident_id ?? null;
  const selectedIncident = incidents.find((i) => i.incident_id === activeId) ?? null;

  const [fetchedReport, setFetchedReport] = useState<InvestigationReport | null>(
    activeId ? (reportsByIncidentId[activeId] ?? null) : null,
  );
  const [loadingReport, setLoadingReport] = useState(false);
  const [runningInvestigation, setRunningInvestigation] = useState(false);
  const [sectionError, setSectionError] = useState<string | null>(null);

  const report = fetchedReport ?? (activeId ? (reportsByIncidentId[activeId] ?? null) : null);

  const loadPersistedReport = useCallback(
    async (incidentId: string) => {
      if (!backendReachable || !apiClient.aiInvestigationEndpointSupported) {
        return;
      }
      setLoadingReport(true);
      setSectionError(null);
      try {
        const persisted = await apiClient.fetchInvestigationReport(incidentId);
        setFetchedReport(persisted);
        onReportLoaded?.(incidentId, persisted);
      } catch (err) {
        setFetchedReport(null);
        setSectionError(
          err instanceof Error
            ? err.message
            : 'Failed to retrieve persisted investigation report.',
        );
      } finally {
        setLoadingReport(false);
      }
    },
    [backendReachable, onReportLoaded],
  );

  useEffect(() => {
    if (!activeId) {
      setFetchedReport(null);
      setSectionError(null);
      return;
    }

    // If a report was already passed via props for this incident, show it immediately
    // while keeping backend sync available via Refresh.
    const cached = reportsByIncidentId[activeId] ?? null;
    setFetchedReport(cached);

    if (!backendReachable) {
      setSectionError('Backend is offline. Cannot retrieve saved investigation reports.');
      return;
    }

    let cancelled = false;
    setLoadingReport(true);
    setSectionError(null);

    apiClient
      .fetchInvestigationReport(activeId)
      .then((persisted) => {
        if (!cancelled) {
          setFetchedReport(persisted);
          onReportLoaded?.(activeId, persisted);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setSectionError(
            err instanceof Error
              ? err.message
              : 'Failed to retrieve persisted investigation report.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingReport(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeId, backendReachable]);

  async function handleRunInvestigation() {
    if (!activeId || !backendReachable || runningInvestigation) {
      return;
    }
    setRunningInvestigation(true);
    setSectionError(null);
    try {
      const generated = await apiClient.runInvestigation(activeId);
      setFetchedReport(generated);
      onReportLoaded?.(activeId, generated);
      if (onInvestigationCompleted) {
        await onInvestigationCompleted(generated);
      }
    } catch (err) {
      setSectionError(
        err instanceof Error
          ? err.message
          : 'AI investigation failed due to an unexpected error.',
      );
    } finally {
      setRunningInvestigation(false);
    }
  }

  const { theme } = useTheme();
  const confidenceGaugeOption = useMemo<EChartsOption>(() => {
    const scorePct = report ? Math.round(report.confidence.score * 100) : 0;
    const isDark = theme === 'dark';
    return {
      series: [
        {
          type: 'gauge',
          startAngle: 180,
          endAngle: 0,
          min: 0,
          max: 100,
          radius: '100%',
          center: ['50%', '75%'],
          progress: { show: true, width: 10, itemStyle: { color: '#898B64' } },
          axisLine: {
            lineStyle: {
              width: 10,
              color: [[1, isDark ? '#3D352E' : '#E5E2DA']],
            },
          },
          pointer: { show: false },
          axisTick: { show: false },
          splitLine: { show: false },
          axisLabel: { show: false },
          detail: {
            valueAnimation: true,
            offsetCenter: [0, '-15%'],
            fontSize: 20,
            fontWeight: 600,
            fontFamily: 'Source Code Pro, monospace',
            color: isDark ? '#F0EDE5' : '#302923',
            formatter: '{value}%',
          },
          data: [{ value: scorePct }],
        },
      ],
    };
  }, [report, theme]);

  return (
    <AnimatedContent>
    <div data-testid="investigation-section" className="space-y-5">
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">AI Incident Investigation</h2>
            <p className="card-subtitle">
              Execute evidence-grounded root-cause analysis via the standalone Python AI engine and
              persist validated reports in SQLite
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <span className="badge badge-synthetic">
              AI Engine Module: {health?.ai_engine_ready ? 'Ready' : 'Unknown'}
            </span>
            <span
              className={`badge ${
                backendReachable && apiClient.aiInvestigationEndpointSupported
                  ? 'badge-health-healthy'
                  : 'badge-health-unavailable'
              }`}
            >
              API Endpoint:{' '}
              {!backendReachable
                ? 'Offline'
                : apiClient.aiInvestigationEndpointSupported
                  ? 'Connected'
                  : 'Pending'}
            </span>
          </div>
        </div>

        <div className="filter-bar" style={{ marginBottom: 0, justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <label
              htmlFor="inv-incident-select"
              style={{ fontSize: '13px', color: 'var(--text-secondary)' }}
            >
              Target Incident:
            </label>
            <select
              id="inv-incident-select"
              className="select-control"
              value={activeId ?? ''}
              onChange={(e) => onSelectIncident(e.target.value)}
              disabled={incidents.length === 0 || runningInvestigation}
            >
              {incidents.length === 0 ? (
                <option value="">No recorded incidents available</option>
              ) : (
                incidents.map((inc) => (
                  <option key={inc.incident_id} value={inc.incident_id}>
                    {inc.incident_id} — {inc.service} ({inc.severity.toUpperCase()})
                  </option>
                ))
              )}
            </select>
          </div>

          {selectedIncident && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn"
                disabled={!backendReachable || loadingReport || runningInvestigation}
                onClick={() => void loadPersistedReport(selectedIncident.incident_id)}
              >
                <RefreshCw size={14} />
                Refresh Report
              </button>
              <button
                type="button"
                className="btn btn-primary"
                data-testid="run-investigation-btn"
                disabled={!backendReachable || runningInvestigation}
                onClick={() => void handleRunInvestigation()}
              >
                <Play size={14} />
                {runningInvestigation
                  ? 'Investigating…'
                  : report
                    ? 'Re-run Investigation'
                    : 'Run AI Investigation'}
              </button>
              {report && onOpenReviewTab && (
                <button
                  type="button"
                  className="btn"
                  data-testid="open-human-review-btn"
                  disabled={runningInvestigation}
                  onClick={() => onOpenReviewTab(selectedIncident.incident_id)}
                >
                  Review Recommendations
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      {sectionError && (
        <div className="alert-banner error" role="alert" data-testid="investigation-error-banner">
          <div className="alert-banner-body">
            <AlertCircle size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
            <div>
              <strong>Investigation Error:</strong> {sectionError}
            </div>
          </div>
        </div>
      )}

      {runningInvestigation && (
        <div className="card" data-testid="investigation-loading-state">
          <div className="empty-state">
            <RefreshCw size={24} color="var(--accent-blue)" />
            <h3>Running AI Investigation…</h3>
            <p>
              Analyzing supplied incident logs and metrics for{' '}
              <strong className="mono">{activeId}</strong>, validating grounded evidence, and
              persisting the structured report in SQLite.
            </p>
          </div>
        </div>
      )}

      {!runningInvestigation && !selectedIncident ? (
        <div className="card">
          <div className="empty-state">
            <BrainCircuit size={28} color="var(--text-secondary)" />
            <h3>No Incident Selected for Investigation</h3>
            <p>
              Create an incident in Incident Management or simulate an anomaly in Monitoring, then
              select it here to run an AI investigation.
            </p>
          </div>
        </div>
      ) : !runningInvestigation && loadingReport && !report ? (
        <div className="card" data-testid="investigation-fetching-state">
          <div className="empty-state">
            <RefreshCw size={22} color="var(--text-secondary)" />
            <h3>Loading Persisted Investigation Report…</h3>
          </div>
        </div>
      ) : !runningInvestigation && !report ? (
        <div className="card" data-testid="investigation-missing-state">
          <div className="card-header">
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h3 className="card-title mono">{selectedIncident?.incident_id}</h3>
                {selectedIncident && <SeverityBadge severity={selectedIncident.severity} />}
                {selectedIncident && <IncidentStatusBadge status={selectedIncident.status} />}
              </div>
              {selectedIncident && (
                <p className="card-subtitle">
                  Service: <strong className="mono">{selectedIncident.service}</strong> · Detected:{' '}
                  {formatTimestamp(selectedIncident.timestamp)}
                </p>
              )}
            </div>
          </div>

          <div className="empty-state">
            <FileSearch size={28} color="var(--text-secondary)" />
            <h3>No AI Investigation Report Persisted Yet</h3>
            <p style={{ marginBottom: '16px' }}>
              No investigation report exists in SQLite for{' '}
              <strong className="mono">{selectedIncident?.incident_id}</strong>. Click{' '}
              <strong>Run AI Investigation</strong> to analyze its{' '}
              {selectedIncident?.logs.length ?? 0} log entries and{' '}
              {Object.keys(selectedIncident?.metrics ?? {}).length} metric signals.
            </p>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!backendReachable || runningInvestigation}
              onClick={() => void handleRunInvestigation()}
            >
              <Play size={14} />
              Run AI Investigation
            </button>
          </div>
        </div>
      ) : !runningInvestigation && report ? (
        <div className="card" data-testid="investigation-report-view">
          <div className="card-header">
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h2 className="card-title mono">Report: {report.incident_id}</h2>
                <span className="badge badge-status">{report.investigation_status}</span>
                {report.is_mock ? (
                  <span className="badge badge-synthetic" data-testid="report-provider-badge">
                    Mock LLM Provider
                  </span>
                ) : (
                  <span className="badge badge-health-healthy" data-testid="report-provider-badge">
                    Live LLM Provider
                  </span>
                )}
                {typeof report.attempt_count === 'number' && (
                  <span className="badge badge-status mono">
                    Attempt #{report.attempt_count}
                  </span>
                )}
              </div>
              <p className="card-subtitle" style={{ marginTop: '6px' }}>
                {report.incident_summary}
              </p>
              {report.updated_at && (
                <p className="card-subtitle" style={{ fontSize: '11px', marginTop: '4px' }}>
                  Persisted in SQLite · Updated: {formatTimestamp(report.updated_at)}
                </p>
              )}
            </div>

            <div style={{ textAlign: 'right' }}>
              <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Confidence</div>
              <div
                className="mono"
                data-testid="report-confidence-value"
                style={{ fontSize: '18px', fontWeight: 700 }}
              >
                {(report.confidence.score * 100).toFixed(0)}% ({report.confidence.level.toUpperCase()})
              </div>
            </div>
          </div>

          <div className="two-col-grid" style={{ marginBottom: '16px' }}>
            <div
              style={{
                backgroundColor: 'var(--bg-elevated)',
                padding: '14px',
                borderRadius: '8px',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <h3 style={{ margin: '0 0 6px', fontSize: '13px', color: 'var(--accent-blue)' }}>
                Likely Root Cause Hypothesis
              </h3>
              <p style={{ margin: 0 }} data-testid="report-root-cause">
                {report.likely_root_cause}
              </p>
              <p style={{ margin: '8px 0 0', fontSize: '12px', color: 'var(--text-secondary)' }}>
                <strong>Confidence Rationale:</strong> {report.confidence.rationale}
              </p>
            </div>

            <div
              style={{
                backgroundColor: 'var(--bg-elevated)',
                padding: '14px',
                borderRadius: '8px',
                border: '1px solid var(--border-subtle)',
              }}
            >
              <h3
                style={{
                  margin: '0 0 6px',
                  fontSize: '13px',
                  color: 'var(--sev-medium)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '6px',
                }}
              >
                <ShieldAlert size={14} /> Uncertainty & Open Questions
              </h3>
              <p style={{ margin: 0 }} data-testid="report-uncertainty">
                {report.uncertainty}
              </p>
            </div>
          </div>

          <div className="two-col-grid">
            <div>
              <h3 style={{ fontSize: '13px', margin: '0 0 8px', color: 'var(--text-secondary)' }}>
                Grounded Supporting Evidence ({report.supporting_evidence.length})
              </h3>
              {report.supporting_evidence.map((ev, idx) => (
                <div
                  key={`${idx}-${ev.reference}`}
                  data-testid="report-evidence-item"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    padding: '10px 12px',
                    borderRadius: '6px',
                    marginBottom: '8px',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '4px', flexWrap: 'wrap' }}>
                    <span className="badge badge-status">{ev.source_type}</span>
                    <code className="mono">{ev.reference}</code>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    {ev.explanation}
                  </div>
                </div>
              ))}
            </div>

            <div>
              <h3 style={{ fontSize: '13px', margin: '0 0 8px', color: 'var(--text-secondary)' }}>
                Advisory Recommended Actions ({report.recommended_actions.length})
              </h3>
              {report.recommended_actions.map((rec, idx) => (
                <div
                  key={`${idx}-${rec.action}`}
                  data-testid="report-recommendation-item"
                  style={{
                    backgroundColor: 'var(--bg-elevated)',
                    padding: '10px 12px',
                    borderRadius: '6px',
                    marginBottom: '8px',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', marginBottom: '4px' }}>
                    <strong style={{ fontSize: '13px' }}>{rec.action}</strong>
                    <span className="badge badge-status">{rec.priority}</span>
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                    Safety Note: {rec.safety_note}
                  </div>
                </div>
              ))}
            </div>
          </div>
          <div className="mt-4 p-3 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low/50 dark:bg-dark-surface-container-low/50">
            <div className="text-[11px] font-mono uppercase tracking-wider text-light-on-surface-variant dark:text-dark-on-surface-variant mb-1">
              Confidence Calibration
            </div>
            <EChart
              option={confidenceGaugeOption}
              height={130}
              ariaLabel="AI Investigation confidence gauge"
            />
          </div>
        </div>
      ) : null}
    </div>
    </AnimatedContent>
  );
}
