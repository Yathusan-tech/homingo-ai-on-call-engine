import { useMemo } from 'react';
import type { EChartsOption } from 'echarts';
import { Activity, AlertOctagon, CheckCircle2, Server } from 'lucide-react';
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
import { EChart } from './EChart';
import { AnimatedContent, AnimatedList, CountUp } from './MotionPrimitives';
import { useTheme } from '../context/ThemeContext';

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
  const { theme } = useTheme();
  const activeIncidents = incidents.filter(
    (inc) => inc.status === 'detected' || inc.status === 'investigating',
  );
  const criticalActiveCount = activeIncidents.filter(
    (inc) => inc.severity === 'critical',
  ).length;
  const healthyServicesCount = services.filter(
    (svc) => svc.health_status === 'healthy',
  ).length;

  const severityChartOption = useMemo<EChartsOption>(() => {
    const counts = {
      critical: incidents.filter((i) => i.severity === 'critical').length,
      high: incidents.filter((i) => i.severity === 'high').length,
      medium: incidents.filter((i) => i.severity === 'medium').length,
      low: incidents.filter((i) => i.severity === 'low').length,
    };

    const isDark = theme === 'dark';
    const textColor = isDark ? '#B5A9A1' : '#5F5E58';
    const gridColor = isDark ? '#3D352E' : '#C9C6BF';
    const tooltipBg = isDark ? '#211A15' : '#FEFCF8';
    const tooltipText = isDark ? '#F0EDE5' : '#302923';

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: tooltipBg,
        borderColor: gridColor,
        textStyle: { color: tooltipText, fontSize: 12 },
      },
      grid: { left: 36, right: 16, top: 16, bottom: 28 },
      xAxis: {
        type: 'category',
        data: ['Critical', 'High', 'Medium', 'Low'],
        axisLabel: { color: textColor, fontSize: 11 },
        axisLine: { lineStyle: { color: gridColor } },
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        axisLabel: { color: textColor, fontSize: 11 },
        splitLine: { lineStyle: { color: gridColor, type: 'dashed' } },
      },
      series: [
        {
          name: 'Incidents',
          type: 'bar',
          barWidth: '42%',
          data: [
            { value: counts.critical, itemStyle: { color: isDark ? '#F26151' : '#AE3025' } },
            { value: counts.high, itemStyle: { color: isDark ? '#DF732D' : '#9B4500' } },
            { value: counts.medium, itemStyle: { color: '#898B64' } },
            { value: counts.low, itemStyle: { color: isDark ? '#665D55' : '#92918A' } },
          ],
          itemStyle: { borderRadius: [2, 2, 0, 0] },
        },
      ],
    };
  }, [incidents, theme]);

  if (loading && !health && incidents.length === 0) {
    return (
      <div className="p-6 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container text-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
        Loading operational overview…
      </div>
    );
  }

  return (
    <AnimatedContent className="space-y-6">
      {/* KPI Grid */}
      <section className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4" aria-label="Operational KPIs">
        <div
          className="p-4 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container"
          data-testid="kpi-active-incidents"
        >
          <div className="flex items-center justify-between text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mb-2">
            <span className="font-medium uppercase tracking-wider">Active Incidents</span>
            <Activity size={15} className="text-muted-olive" />
          </div>
          <div className="text-2xl font-semibold font-mono text-light-on-surface dark:text-dark-on-surface">
            <CountUp value={activeIncidents.length} />
          </div>
          <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-1">
            {incidents.length} total recorded
          </p>
        </div>

        <div
          className="p-4 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container"
          data-testid="kpi-critical-incidents"
        >
          <div className="flex items-center justify-between text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mb-2">
            <span className="font-medium uppercase tracking-wider">Critical Alerts</span>
            <AlertOctagon size={15} className="text-light-critical dark:text-dark-critical" />
          </div>
          <div className="text-2xl font-semibold font-mono text-light-critical dark:text-dark-critical">
            <CountUp value={criticalActiveCount} />
          </div>
          <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-1">
            Requires immediate triage
          </p>
        </div>

        <div className="p-4 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container">
          <div className="flex items-center justify-between text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mb-2">
            <span className="font-medium uppercase tracking-wider">Healthy Services</span>
            <CheckCircle2 size={15} className="text-light-healthy dark:text-dark-healthy" />
          </div>
          <div className="text-2xl font-semibold font-mono text-light-on-surface dark:text-dark-on-surface">
            <CountUp value={healthyServicesCount} />
            <span className="text-sm font-normal text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {' / '}
              {services.length}
            </span>
          </div>
          <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-1">
            {backendReachable ? 'Telemetry active' : 'Backend Unreachable'}
          </p>
        </div>

        <div
          className="p-4 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container"
          data-testid="kpi-ai-engine"
        >
          <div className="flex items-center justify-between text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mb-2">
            <span className="font-medium uppercase tracking-wider">AI Engine &amp; SQLite</span>
            <Server size={15} className="text-muted-olive" />
          </div>
          <div className="text-lg font-semibold font-mono text-light-on-surface dark:text-dark-on-surface">
            {health?.ai_engine_ready ? 'Ready' : 'Unavailable'}
          </div>
          <p
            className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5"
            data-testid="kpi-database-status"
          >
            <span>
              SQLite:{' '}
              <strong
                className={`font-mono ${
                  health?.database === 'connected'
                    ? 'text-light-healthy dark:text-dark-healthy'
                    : health?.database
                      ? 'text-light-critical-text dark:text-dark-critical-text'
                      : ''
                }`}
              >
                {health?.database ?? '—'}
              </strong>
            </span>
            {health?.status === 'degraded' && (
              <span className="badge badge-health-degraded">degraded</span>
            )}
            <span>· Mode: {health?.monitoring_mode ?? '—'}</span>
          </p>
        </div>
      </section>

      {/* Main 12-col Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Recent Incidents */}
        <section className="lg:col-span-7 rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container flex flex-col">
          <div className="px-4 py-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Incidents</h2>
            <button
              type="button"
              onClick={() => onNavigateTab('incidents')}
              className="text-xs font-medium text-light-primary-text dark:text-dark-primary-text hover:underline"
            >
              View all →
            </button>
          </div>
          <div className="p-4 flex-1">
            {incidents.length === 0 ? (
              <p className="text-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                No incidents recorded yet.
              </p>
            ) : (
              <AnimatedList>
                {incidents.slice(0, 6).map((inc) => (
                  <button
                    key={inc.incident_id}
                    type="button"
                    onClick={() => onSelectIncident(inc.incident_id)}
                    className="w-full text-left p-3 rounded border border-light-outline-variant/70 dark:border-dark-outline-variant/70 hover:border-muted-olive bg-light-surface-container-low/50 dark:bg-dark-surface-container-low/50 transition-colors flex flex-wrap items-center justify-between gap-2"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-mono text-xs font-semibold text-light-on-surface dark:text-dark-on-surface">
                          {inc.incident_id}
                        </span>
                        <span className="text-xs font-medium text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {inc.service}
                        </span>
                        <SeverityBadge severity={inc.severity} />
                        <IncidentStatusBadge status={inc.status} />
                      </div>
                      <p className="text-xs text-light-on-surface-variant dark:text-dark-on-surface-variant mt-1 truncate">
                        {inc.description}
                      </p>
                    </div>
                    <span className="font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0">
                      {formatTimestamp(inc.timestamp)}
                    </span>
                  </button>
                ))}
              </AnimatedList>
            )}
          </div>
        </section>

        {/* Severity Distribution + Monitored Services */}
        <div className="lg:col-span-5 space-y-6">
          <section className="rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container">
            <div className="px-4 py-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
              <h2 className="text-sm font-semibold">Severity Distribution</h2>
              <span className="text-[11px] font-mono text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Live SQLite
              </span>
            </div>
            <div className="p-4">
              <EChart
                option={severityChartOption}
                height={180}
                ariaLabel="Incident severity distribution bar chart"
              />
            </div>
          </section>

          <section className="rounded border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container dark:bg-dark-surface-container">
            <div className="px-4 py-3 border-b border-light-outline-variant dark:border-dark-outline-variant flex items-center justify-between">
              <h2 className="text-sm font-semibold">Monitored Services</h2>
              <button
                type="button"
                onClick={() => onNavigateTab('monitoring')}
                className="text-xs font-medium text-light-primary-text dark:text-dark-primary-text hover:underline"
              >
                Telemetry →
              </button>
            </div>
            <div className="p-4 space-y-2">
              {services.length === 0 ? (
                <p className="text-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No monitored services reported.
                </p>
              ) : (
                services.map((svc) => (
                  <div
                    key={svc.service}
                    className="p-2.5 rounded border border-light-outline-variant/70 dark:border-dark-outline-variant/70 flex items-center justify-between gap-2"
                  >
                    <div>
                      <div className="text-xs font-medium font-mono">{svc.service}</div>
                      <div className="text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {svc.active_incident_count} active incident(s)
                      </div>
                    </div>
                    <ServiceHealthBadge status={svc.health_status} />
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      </div>
    </AnimatedContent>
  );
}
