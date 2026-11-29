/**
 * Centralized API client for the AI On-Call Engineer FastAPI backend.
 *
 * Uses `VITE_API_BASE_URL` (defaults to `http://127.0.0.1:8000`).
 * Never fabricates data on failure and never calls unimplemented backend endpoints.
 */

import type {
  HealthResponse,
  HumanReviewCreatePayload,
  HumanReviewHistoryResponse,
  HumanReviewRecord,
  Incident,
  IncidentCreatePayload,
  IncidentFilters,
  IncidentStatus,
  InvestigationReport,
  MonitoringMetricsResponse,
  MonitoringServicesResponse,
  SimulationUpdateResponse,
  SyntheticTelemetryUpdatePayload,
} from '../types/api';

const DEFAULT_API_BASE_URL = 'http://127.0.0.1:8000';

export function getApiBaseUrl(): string {
  const configured = import.meta.env?.VITE_API_BASE_URL;
  if (typeof configured === 'string' && configured.trim().length > 0) {
    return configured.trim().replace(/\/+$/, '');
  }
  return DEFAULT_API_BASE_URL;
}

export class ApiClientError extends Error {
  public readonly statusCode: number | null;
  public readonly endpoint: string;

  constructor(message: string, endpoint: string, statusCode: number | null = null) {
    super(message);
    this.name = 'ApiClientError';
    this.endpoint = endpoint;
    this.statusCode = statusCode;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const baseUrl = getApiBaseUrl();
  const url = `${baseUrl}${path}`;

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    const detail = err instanceof Error ? err.message : 'Network error';
    throw new ApiClientError(
      `Cannot reach backend at ${baseUrl} (${detail}). Verify the FastAPI server is running.`,
      path,
      null,
    );
  }

  if (!response.ok) {
    let errorDetail = `HTTP ${response.status} ${response.statusText}`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload?.detail === 'string') {
        errorDetail = payload.detail;
      } else if (Array.isArray(payload?.detail)) {
        errorDetail = payload.detail
          .map((item) => (typeof item === 'object' && item && 'msg' in item ? String(item.msg) : JSON.stringify(item)))
          .join('; ');
      }
    } catch {
      // Keep status text fallback when error body is not JSON
    }
    throw new ApiClientError(errorDetail, path, response.status);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  /**
   * Checks versioned backend health (`GET /api/v1/health`).
   */
  getHealth(): Promise<HealthResponse> {
    return requestJson<HealthResponse>('/api/v1/health');
  },

  /**
   * Lists incidents (`GET /api/v1/incidents`) with optional server-side filtering.
   */
  listIncidents(filters?: IncidentFilters): Promise<Incident[]> {
    const params = new URLSearchParams();
    if (filters?.service?.trim()) {
      params.set('service', filters.service.trim());
    }
    if (filters?.status) {
      params.set('status', filters.status);
    }
    if (filters?.severity) {
      params.set('severity', filters.severity);
    }
    const query = params.toString();
    return requestJson<Incident[]>(`/api/v1/incidents${query ? `?${query}` : ''}`);
  },

  /**
   * Retrieves full details for a single incident (`GET /api/v1/incidents/{incident_id}`).
   */
  getIncident(incidentId: string): Promise<Incident> {
    return requestJson<Incident>(`/api/v1/incidents/${encodeURIComponent(incidentId)}`);
  },

  /**
   * Creates a new incident (`POST /api/v1/incidents`).
   */
  createIncident(payload: IncidentCreatePayload): Promise<Incident> {
    return requestJson<Incident>('/api/v1/incidents', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  /**
   * Updates an incident's lifecycle status (`PATCH /api/v1/incidents/{incident_id}/status`).
   */
  updateIncidentStatus(incidentId: string, status: IncidentStatus): Promise<Incident> {
    return requestJson<Incident>(
      `/api/v1/incidents/${encodeURIComponent(incidentId)}/status`,
      {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      },
    );
  },

  /**
   * Retrieves synthetic telemetry snapshots across monitored services (`GET /api/v1/monitoring/metrics`).
   */
  getMonitoringMetrics(evaluateRules = true): Promise<MonitoringMetricsResponse> {
    return requestJson<MonitoringMetricsResponse>(
      `/api/v1/monitoring/metrics?evaluate_rules=${evaluateRules ? 'true' : 'false'}`,
    );
  },

  /**
   * Retrieves service health summaries and active incident counts (`GET /api/v1/monitoring/services`).
   */
  getMonitoredServices(): Promise<MonitoringServicesResponse> {
    return requestJson<MonitoringServicesResponse>('/api/v1/monitoring/services');
  },

  /**
   * Injects controlled synthetic telemetry to test detection rules (`POST /api/v1/monitoring/simulate`).
   */
  simulateServiceTelemetry(
    payload: SyntheticTelemetryUpdatePayload,
    evaluateRules = true,
  ): Promise<SimulationUpdateResponse> {
    return requestJson<SimulationUpdateResponse>(
      `/api/v1/monitoring/simulate?evaluate_rules=${evaluateRules ? 'true' : 'false'}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    );
  },

  /**
   * Milestone 3 AI Investigation and Milestone 4 Human Review endpoints are live.
   */
  aiInvestigationEndpointSupported: true as boolean,
  humanReviewActionPersistenceSupported: true as boolean,

  /**
   * Retrieves the persisted AI investigation report (`GET /api/v1/incidents/{incident_id}/investigation`).
   * Returns `null` cleanly when HTTP 404 indicates no report has been generated yet.
   * Re-throws `ApiClientError` for all real errors (500, 502, 504, network offline).
   */
  async fetchInvestigationReport(incidentId: string): Promise<InvestigationReport | null> {
    try {
      return await requestJson<InvestigationReport>(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigation`,
      );
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return null;
      }
      throw err;
    }
  },

  /**
   * Triggers an AI investigation (`POST /api/v1/incidents/{incident_id}/investigate`)
   * and returns the validated, persisted report.
   */
  runInvestigation(incidentId: string): Promise<InvestigationReport> {
    return requestJson<InvestigationReport>(
      `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigate`,
      {
        method: 'POST',
      },
    );
  },

  /**
   * Records an immutable human approval or rejection decision for a single AI recommendation
   * (`POST /api/v1/incidents/{incident_id}/investigation/reviews`).
   * Advisory only: never executes automated remediation.
   */
  createHumanReview(
    incidentId: string,
    payload: HumanReviewCreatePayload,
  ): Promise<HumanReviewRecord> {
    return requestJson<HumanReviewRecord>(
      `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigation/reviews`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    );
  },

  /**
   * Retrieves the append-only human review audit history for an incident's investigation
   * (`GET /api/v1/incidents/{incident_id}/investigation/reviews`).
   * Returns `null` cleanly when HTTP 404 indicates no investigation exists yet.
   */
  async listHumanReviews(incidentId: string): Promise<HumanReviewHistoryResponse | null> {
    try {
      return await requestJson<HumanReviewHistoryResponse>(
        `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigation/reviews`,
      );
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 404) {
        return null;
      }
      throw err;
    }
  },

  /**
   * Retrieves a single persisted human review decision by ID
   * (`GET /api/v1/incidents/{incident_id}/investigation/reviews/{review_id}`).
   */
  getHumanReview(incidentId: string, reviewId: string): Promise<HumanReviewRecord> {
    return requestJson<HumanReviewRecord>(
      `/api/v1/incidents/${encodeURIComponent(incidentId)}/investigation/reviews/${encodeURIComponent(reviewId)}`,
    );
  },
};
