import type {
  IncidentSeverity,
  IncidentStatus,
  ServiceHealthStatus,
} from '../types/api';

const BASE_BADGE =
  'inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono font-medium uppercase tracking-wider border';

const SEVERITY_STYLES: Record<IncidentSeverity, string> = {
  critical:
    'bg-light-critical-container text-light-on-critical-container border-light-critical/30 dark:bg-dark-critical-container dark:text-dark-on-critical-container dark:border-dark-critical/30',
  high:
    'bg-light-warning-container text-light-on-warning-container border-light-warning/30 dark:bg-dark-warning-container dark:text-dark-on-warning-container dark:border-dark-warning/30',
  medium:
    'bg-light-primary-container text-light-on-primary-container border-light-primary/30 dark:bg-dark-primary-container dark:text-dark-on-primary-container dark:border-dark-primary/30',
  low:
    'bg-light-surface-container-high text-light-on-surface-variant border-light-outline-variant dark:bg-dark-surface-container-high dark:text-dark-on-surface-variant dark:border-dark-outline-variant',
};

const HEALTH_STYLES: Record<ServiceHealthStatus, string> = {
  healthy:
    'bg-light-healthy-container text-light-on-healthy-container border-light-healthy/30 dark:bg-dark-healthy-container dark:text-dark-on-healthy-container dark:border-dark-healthy/30',
  degraded:
    'bg-light-warning-container text-light-on-warning-container border-light-warning/30 dark:bg-dark-warning-container dark:text-dark-on-warning-container dark:border-dark-warning/30',
  unavailable:
    'bg-light-critical-container text-light-on-critical-container border-light-critical/30 dark:bg-dark-critical-container dark:text-dark-on-critical-container dark:border-dark-critical/30',
};

export function SeverityBadge({ severity }: { severity: IncidentSeverity }) {
  return (
    <span
      className={`${BASE_BADGE} ${SEVERITY_STYLES[severity]}`}
      data-testid={`severity-badge-${severity}`}
    >
      {severity}
    </span>
  );
}

export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`${BASE_BADGE} bg-light-surface-container-low text-light-on-surface border-light-outline-variant dark:bg-dark-surface-container-low dark:text-dark-on-surface dark:border-dark-outline-variant`}
      data-testid={`status-badge-${status}`}
    >
      {status}
    </span>
  );
}

export function ServiceHealthBadge({ status }: { status: ServiceHealthStatus }) {
  return (
    <span
      className={`${BASE_BADGE} ${HEALTH_STYLES[status]}`}
      data-testid={`health-badge-${status}`}
    >
      {status}
    </span>
  );
}

export function formatTimestamp(isoString: string | undefined | null): string {
  if (!isoString) {
    return '—';
  }
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) {
    return isoString;
  }
  return parsed.toLocaleString();
}
