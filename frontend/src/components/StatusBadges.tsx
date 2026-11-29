import type {
  IncidentSeverity,
  IncidentStatus,
  ServiceHealthStatus,
} from '../types/api';

export function SeverityBadge({ severity }: { severity: IncidentSeverity }) {
  return (
    <span className={`badge badge-sev-${severity}`} data-testid={`severity-badge-${severity}`}>
      {severity}
    </span>
  );
}

export function IncidentStatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span className="badge badge-status" data-testid={`status-badge-${status}`}>
      {status}
    </span>
  );
}

export function ServiceHealthBadge({ status }: { status: ServiceHealthStatus }) {
  return (
    <span className={`badge badge-health-${status}`} data-testid={`health-badge-${status}`}>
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
