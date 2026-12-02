import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  BrainCircuit,
  LayoutDashboard,
  Moon,
  RefreshCw,
  Sun,
  UserCheck,
  X,
} from 'lucide-react';
import { ThemeProvider, useTheme } from './context/ThemeContext';
import { BlurText } from './components/MotionPrimitives';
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
  return (
    <ThemeProvider>
      <DashboardShell />
    </ThemeProvider>
  );
}

function DashboardShell() {
  const { theme, toggleTheme } = useTheme();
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

  const tabMetadata: Record<DashboardTab, { title: string; subtitle: string; perspective: string }> = {
    overview: {
      title: 'Operations Overview',
      subtitle: 'Live operational posture, active alerts, and monitored service health',
      perspective: 'OBSERVE',
    },
    incidents: {
      title: 'Incidents',
      subtitle: 'Inspect telemetry logs/metrics and manage SQLite incident lifecycle states',
      perspective: 'OBSERVE',
    },
    monitoring: {
      title: 'System Monitoring',
      subtitle: 'Controlled testbed telemetry, threshold rules, and deduplicated alerting',
      perspective: 'OBSERVE',
    },
    investigation: {
      title: 'AI Investigation',
      subtitle: 'Root-cause analysis, grounded evidence, and uncertainty calibration',
      perspective: 'INVESTIGATE',
    },
    review: {
      title: 'Human Review',
      subtitle: 'Engineer-in-the-loop verification for advisory corrective actions',
      perspective: 'DECIDE',
    },
  };

  const handleNotifyError = useCallback((msg: string) => {
    setErrorBanner(msg);
  }, []);

  const navBtnBase =
    'w-auto lg:w-full shrink-0 flex items-center justify-between px-3 py-2 text-sm font-medium rounded border transition-colors text-left cursor-pointer';
  const navBtnActive =
    'bg-light-primary-container/60 text-light-on-primary-container border-light-primary/40 dark:bg-dark-primary-container dark:text-dark-on-primary-container dark:border-dark-primary/50';
  const navBtnIdle =
    'border-transparent text-light-on-surface-variant hover:bg-light-surface-container-high/60 hover:text-light-on-surface dark:text-dark-on-surface-variant dark:hover:bg-dark-surface-container-high dark:hover:text-dark-on-surface';

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-light-surface text-light-on-surface dark:bg-dark-surface dark:text-dark-on-surface">
      <aside
        className="w-full lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container-low flex flex-col justify-between"
        aria-label="Primary Navigation"
      >
        <div>
          <div className="px-4 py-3.5 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center gap-3">
            <div className="w-14 h-11 sm:w-16 sm:h-12 shrink-0 rounded-xl bg-white/95 shadow-xs ring-1 ring-light-outline-variant/50 dark:ring-white/15 flex items-center justify-center overflow-hidden">
              <img
                src="/logo.png"
                alt="TrinetraAI"
                className="w-full h-full object-cover object-[50%_18%] origin-center scale-[2.0]"
              />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] leading-snug text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Three perspectives. One reliable operation.
              </p>
            </div>
          </div>

          <nav className="p-3 flex lg:flex-col gap-1 overflow-x-auto">
            <button
              type="button"
              className={`${navBtnBase} ${activeTab === 'overview' ? navBtnActive : navBtnIdle}`}
              onClick={() => setActiveTab('overview')}
            >
              <span className="flex items-center gap-2.5 whitespace-nowrap">
                <LayoutDashboard size={16} />
                Overview
              </span>
            </button>

            <button
              type="button"
              className={`${navBtnBase} ${activeTab === 'incidents' ? navBtnActive : navBtnIdle}`}
              onClick={() => setActiveTab('incidents')}
            >
              <span className="flex items-center gap-2.5 whitespace-nowrap">
                <AlertCircle size={16} />
                Incidents
              </span>
              {backendReachable && activeIncidentCount > 0 && (
                <span className="ml-2 px-1.5 py-0.5 text-[11px] font-mono rounded bg-light-critical-container text-light-on-critical-container dark:bg-dark-critical-container dark:text-dark-on-critical-container tabular-nums">
                  {activeIncidentCount}
                </span>
              )}
            </button>

            <button
              type="button"
              className={`${navBtnBase} ${activeTab === 'monitoring' ? navBtnActive : navBtnIdle}`}
              onClick={() => setActiveTab('monitoring')}
            >
              <span className="flex items-center gap-2.5 whitespace-nowrap">
                <Activity size={16} />
                Monitoring
              </span>
            </button>

            <button
              type="button"
              className={`${navBtnBase} ${activeTab === 'investigation' ? navBtnActive : navBtnIdle}`}
              onClick={() => setActiveTab('investigation')}
            >
              <span className="flex items-center gap-2.5 whitespace-nowrap">
                <BrainCircuit size={16} />
                AI Investigation
              </span>
            </button>

            <button
              type="button"
              className={`${navBtnBase} ${activeTab === 'review' ? navBtnActive : navBtnIdle}`}
              onClick={() => setActiveTab('review')}
            >
              <span className="flex items-center gap-2.5 whitespace-nowrap">
                <UserCheck size={16} />
                Human Review
              </span>
            </button>
          </nav>
        </div>

        <div className="px-3 py-2.5 lg:p-3 border-t border-light-outline-variant dark:border-dark-outline-variant">
          <div
            className="flex items-center gap-2.5 px-3 py-2 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container"
            data-testid="backend-connection-pill"
          >
            <span
              className={`w-2 h-2 rounded-full shrink-0 ${
                backendReachable
                  ? 'bg-light-healthy dark:bg-dark-healthy'
                  : 'bg-light-critical dark:bg-dark-critical'
              }`}
            />
            <div className="min-w-0 flex items-center justify-between gap-2 flex-1 lg:block">
              <div className="text-xs font-medium text-light-on-surface dark:text-dark-on-surface whitespace-nowrap">
                {backendReachable ? 'Backend Connected' : 'Backend Offline'}
              </div>
              <div className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                {getApiBaseUrl()}
              </div>
            </div>
          </div>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="px-6 py-4 border-b border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low/50 dark:bg-dark-surface-container-low/50 flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 mb-0.5">
              <span className="text-[10px] font-mono uppercase tracking-widest px-1.5 py-0.5 rounded bg-muted-olive/15 text-light-primary-text dark:text-dark-primary-text">
                {tabMetadata[activeTab].perspective}
              </span>
            </div>
            <h1 className="text-xl font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
              <BlurText key={activeTab} text={tabMetadata[activeTab].title} />
            </h1>
            <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-0.5">
              {tabMetadata[activeTab].subtitle}
            </p>
          </div>

          <div className="flex items-center gap-2">
            {health && (
              <span className="px-2 py-1 text-xs font-mono rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant">
                v{health.version}
              </span>
            )}
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors"
            >
              {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
              <span className="hidden sm:inline">{theme === 'dark' ? 'Light' : 'Dark'}</span>
            </button>
            <button
              type="button"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border border-light-primary/40 bg-light-primary text-light-on-primary dark:bg-dark-primary dark:text-dark-on-primary hover:opacity-90 disabled:opacity-50 transition-opacity"
              onClick={() => void fetchDashboardState(filters)}
              disabled={loading}
            >
              <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
              {loading ? 'Refreshing…' : 'Refresh'}
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 space-y-6">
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
              onNotifyError={handleNotifyError}
              onOpenInvestigationTab={() => setActiveTab('investigation')}
            />
          )}

          {activeTab === 'monitoring' && (
            <MonitoringSection
              metricsData={metricsData}
              servicesSummary={servicesSummary}
              backendReachable={backendReachable}
              onTelemetryUpdated={handleTelemetryUpdated}
              onNotifyError={handleNotifyError}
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
