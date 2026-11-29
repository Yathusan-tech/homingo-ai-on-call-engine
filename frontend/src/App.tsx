import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BrainCircuit,
  LayoutDashboard,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  X,
} from 'lucide-react';
import { apiClient, getApiBaseUrl } from './services/api';
import type {
  HealthResponse,
  Incident,
  IncidentFilters,
  InvestigationReport,
  MonitoringMetricsResponse,
  ServiceStatusSummary,
} from './types/api';
import { OverviewSection } from './components/OverviewSection';
import { IncidentsSection } from './components/IncidentsSection';
import { MonitoringSection } from './components/MonitoringSection';
import { InvestigationSection } from './components/InvestigationSection';
import { HumanReviewSection } from './components/HumanReviewSection';

export type DashboardTab =
  | 'overview'
  | 'incidents'
  | 'monitoring'
  | 'investigation'
  | 'review';

export function App() {
  const [activeTab, setActiveTab] = useState<DashboardTab>('overview');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [allIncidents, setAllIncidents] = useState<Incident[]>([]);
  const [filteredIncidents, setFilteredIncidents] = useState<Incident[]>([]);
  const [filters, setFilters] = useState<IncidentFilters>({
    severity: '',
    status: '',
    service: '',
  });
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  const [reportsByIncidentId, setReportsByIncidentId] = useState<
    Record<string, InvestigationReport>
  >({});
  const [metricsData, setMetricsData] = useState<MonitoringMetricsResponse | null>(null);
  const [servicesSummary, setServicesSummary] = useState<ServiceStatusSummary[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [backendReachable, setBackendReachable] = useState<boolean>(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [infoBanner, setInfoBanner] = useState<string | null>(null);

  const fetchDashboardState = useCallback(
    async (currentFilters: IncidentFilters) => {
      setLoading(true);
      try {
        const [healthResp, allIncResp, filteredIncResp, metricsResp, servicesResp] =
          await Promise.all([
            apiClient.getHealth(),
            apiClient.listIncidents(),
            apiClient.listIncidents(currentFilters),
            apiClient.getMonitoringMetrics(true),
            apiClient.getMonitoredServices(),
          ]);

        setHealth(healthResp);
        setAllIncidents(allIncResp);
        setFilteredIncidents(filteredIncResp);
        setMetricsData(metricsResp);
        setServicesSummary(servicesResp.services);
        setBackendReachable(true);
        setErrorBanner(null);

        if (metricsResp.newly_detected_incidents.length > 0) {
          // Refresh incident lists if monitoring evaluation detected a new breach
          const [refreshedAll, refreshedFiltered] = await Promise.all([
            apiClient.listIncidents(),
            apiClient.listIncidents(currentFilters),
          ]);
          setAllIncidents(refreshedAll);
          setFilteredIncidents(refreshedFiltered);
        }
      } catch (err) {
        setBackendReachable(false);
        setErrorBanner(
          err instanceof Error
            ? err.message
            : 'Unable to communicate with the FastAPI backend.',
        );
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    void fetchDashboardState(filters);
  }, [fetchDashboardState, filters]);

  const activeIncidentCount = allIncidents.filter(
    (inc) => inc.status === 'detected' || inc.status === 'investigating',
  ).length;

  function handleSelectIncidentFromAnywhere(incidentId: string) {
    setSelectedIncidentId(incidentId);
    setActiveTab('incidents');
  }

  async function handleTelemetryUpdated(newlyDetectedIds: string[]) {
    if (newlyDetectedIds.length > 0) {
      setInfoBanner(
        `Monitoring rules triggered ${newlyDetectedIds.length} new incident(s): ${newlyDetectedIds.join(', ')}`,
      );
    } else {
      setInfoBanner('Synthetic telemetry updated (no duplicate incidents created).');
    }
    await fetchDashboardState(filters);
  }

  const tabMetadata: Record<DashboardTab, { title: string; subtitle: string }> = {
    overview: {
      title: 'System Reliability Overview',
      subtitle: 'Live operational posture, active alerts, and monitored service health',
    },
    incidents: {
      title: 'Incident Management',
      subtitle: 'Inspect telemetry logs/metrics and manage SQLite incident lifecycle states',
    },
    monitoring: {
      title: 'Service Monitoring & Metrics',
      subtitle: 'Controlled testbed telemetry, threshold rules, and deduplicated alerting',
    },
    investigation: {
      title: 'AI Investigation Engine',
      subtitle: 'Root-cause analysis, grounded evidence, and uncertainty calibration',
    },
    review: {
      title: 'Human Review & Safety Gate',
      subtitle: 'Engineer-in-the-loop verification for advisory corrective actions',
    },
  };

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Primary Navigation">
        <div className="sidebar-brand">
          <div className="brand-icon">
            <ShieldAlert size={20} />
          </div>
          <div>
            <p className="brand-title">Homingo</p>
            <p className="brand-subtitle">The AI On-Call Engineer</p>
          </div>
        </div>

        <nav className="sidebar-nav">
          <button
            type="button"
            className={`nav-button ${activeTab === 'overview' ? 'active' : ''}`}
            onClick={() => setActiveTab('overview')}
          >
            <span className="nav-button-label">
              <LayoutDashboard size={16} />
              Overview
            </span>
          </button>

          <button
            type="button"
            className={`nav-button ${activeTab === 'incidents' ? 'active' : ''}`}
            onClick={() => setActiveTab('incidents')}
          >
            <span className="nav-button-label">
              <AlertCircle size={16} />
              Incidents
            </span>
            {backendReachable && activeIncidentCount > 0 && (
              <span className="nav-count">{activeIncidentCount}</span>
            )}
          </button>

          <button
            type="button"
            className={`nav-button ${activeTab === 'monitoring' ? 'active' : ''}`}
            onClick={() => setActiveTab('monitoring')}
          >
            <span className="nav-button-label">
              <Activity size={16} />
              Monitoring
            </span>
          </button>

          <button
            type="button"
            className={`nav-button ${activeTab === 'investigation' ? 'active' : ''}`}
            onClick={() => setActiveTab('investigation')}
          >
            <span className="nav-button-label">
              <BrainCircuit size={16} />
              AI Investigation
            </span>
          </button>

          <button
            type="button"
            className={`nav-button ${activeTab === 'review' ? 'active' : ''}`}
            onClick={() => setActiveTab('review')}
          >
            <span className="nav-button-label">
              <UserCheck size={16} />
              Human Review
            </span>
          </button>
        </nav>

        <div className="sidebar-footer">
          <div className="connection-pill" data-testid="backend-connection-pill">
            <span
              className={`status-dot ${backendReachable ? 'online' : 'offline'}`}
            />
            <div style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
              <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                {backendReachable ? 'Backend Connected' : 'Backend Offline'}
              </div>
              <div className="mono" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                {getApiBaseUrl()}
              </div>
            </div>
          </div>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="topbar-heading">
            <h1>{tabMetadata[activeTab].title}</h1>
            <p>{tabMetadata[activeTab].subtitle}</p>
          </div>

          <div className="topbar-actions">
            {health && (
              <span className="badge badge-status mono">v{health.version}</span>
            )}
            <button
              type="button"
              className="btn"
              onClick={() => void fetchDashboardState(filters)}
              disabled={loading}
            >
              <RefreshCw size={14} />
              {loading ? 'Refreshing…' : 'Refresh'}
            </button>
          </div>
        </header>

        <main className="page-content">
          {errorBanner && (
            <div className="alert-banner error" role="alert" data-testid="api-error-banner">
              <div className="alert-banner-body">
                <AlertCircle size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
                <div>
                  <strong>API Communication Issue:</strong> {errorBanner}
                </div>
              </div>
              <button
                type="button"
                className="btn"
                aria-label="Dismiss error"
                onClick={() => setErrorBanner(null)}
              >
                <X size={14} />
              </button>
            </div>
          )}

          {infoBanner && (
            <div className="alert-banner info" role="status">
              <div className="alert-banner-body">
                <span>{infoBanner}</span>
              </div>
              <button
                type="button"
                className="btn"
                aria-label="Dismiss notice"
                onClick={() => setInfoBanner(null)}
              >
                <X size={14} />
              </button>
            </div>
          )}

          {activeTab === 'overview' && (
            <OverviewSection
              health={health}
              incidents={allIncidents}
              services={servicesSummary}
              loading={loading}
              backendReachable={backendReachable}
              onSelectIncident={handleSelectIncidentFromAnywhere}
              onNavigateTab={(tab) => setActiveTab(tab)}
            />
          )}

          {activeTab === 'incidents' && (
            <IncidentsSection
              incidents={filteredIncidents}
              selectedIncidentId={selectedIncidentId}
              filters={filters}
              loading={loading}
              backendReachable={backendReachable}
              onSelectIncident={(id) => setSelectedIncidentId(id)}
              onChangeFilters={(next) => setFilters(next)}
              onIncidentMutated={async () => {
                await fetchDashboardState(filters);
              }}
              onNotifyError={(msg) => setErrorBanner(msg)}
              onOpenInvestigationTab={() => setActiveTab('investigation')}
            />
          )}

          {activeTab === 'monitoring' && (
            <MonitoringSection
              metricsData={metricsData}
              servicesSummary={servicesSummary}
              backendReachable={backendReachable}
              onTelemetryUpdated={handleTelemetryUpdated}
              onNotifyError={(msg) => setErrorBanner(msg)}
            />
          )}

          {activeTab === 'investigation' && (
            <InvestigationSection
              incidents={allIncidents}
              selectedIncidentId={selectedIncidentId}
              health={health}
              backendReachable={backendReachable}
              reportsByIncidentId={reportsByIncidentId}
              onSelectIncident={(id) => setSelectedIncidentId(id)}
              onReportLoaded={(incidentId, loaded) => {
                setReportsByIncidentId((prev) => {
                  const next = { ...prev };
                  if (loaded) {
                    next[incidentId] = loaded;
                  } else {
                    delete next[incidentId];
                  }
                  return next;
                });
              }}
              onInvestigationCompleted={async (report) => {
                setInfoBanner(
                  `AI investigation completed for ${report.incident_id} (${report.is_mock ? 'Mock LLM' : 'Live LLM'}, attempt #${report.attempt_count ?? 1}).`,
                );
                await fetchDashboardState(filters);
              }}
              onOpenReviewTab={(incidentId) => {
                setSelectedIncidentId(incidentId);
                setActiveTab('review');
              }}
            />
          )}

          {activeTab === 'review' && (
            <HumanReviewSection
              incidents={allIncidents}
              selectedIncidentId={selectedIncidentId}
              backendReachable={backendReachable}
              reportsByIncidentId={reportsByIncidentId}
              onSelectIncident={(id) => setSelectedIncidentId(id)}
              onOpenIncident={handleSelectIncidentFromAnywhere}
              onOpenInvestigationTab={(id) => {
                setSelectedIncidentId(id);
                setActiveTab('investigation');
              }}
              onReportLoaded={(incidentId, loaded) => {
                setReportsByIncidentId((prev) => {
                  const next = { ...prev };
                  if (loaded) {
                    next[incidentId] = loaded;
                  } else {
                    delete next[incidentId];
                  }
                  return next;
                });
              }}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
