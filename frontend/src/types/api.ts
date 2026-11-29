/**
 * TypeScript domain models matching the FastAPI backend and AI Investigation Engine schemas.
 */

export type IncidentSeverity = 'low' | 'medium' | 'high' | 'critical';
export type IncidentStatus = 'detected' | 'investigating' | 'resolved' | 'dismissed';
export type ServiceHealthStatus = 'healthy' | 'degraded' | 'unavailable';

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  database: string;
  ai_engine_ready: boolean;
  monitoring_mode: string;
  timestamp: string;
}

export interface Incident {
  incident_id: string;
  service: string;
  severity: IncidentSeverity;
  status: IncidentStatus;
  description: string;
  timestamp: string;
  logs: string[];
  metrics: Record<string, number>;
}

export interface IncidentCreatePayload {
  incident_id?: string;
  service: string;
  severity: IncidentSeverity;
  status?: IncidentStatus;
  description: string;
  logs: string[];
  metrics: Record<string, number>;
}

export interface IncidentFilters {
  service?: string;
  status?: IncidentStatus | '';
  severity?: IncidentSeverity | '';
}

export interface ServiceTelemetrySnapshot {
  service: string;
  health_status: ServiceHealthStatus;
  error_rate: number;
  response_time_ms: number;
  cpu_usage_percent: number;
  memory_usage_percent: number;
  recent_logs: string[];
  collected_at: string;
  is_synthetic: boolean;
}

export interface ServiceStatusSummary {
  service: string;
  health_status: ServiceHealthStatus;
  error_rate: number;
  response_time_ms: number;
  active_incident_count: number;
  last_checked_at: string;
  is_synthetic: boolean;
}

export interface MonitoringMetricsResponse {
  data_source: string;
  is_synthetic: boolean;
  collected_at: string;
  services: ServiceTelemetrySnapshot[];
  newly_detected_incidents: string[];
}

export interface MonitoringServicesResponse {
  data_source: string;
  is_synthetic: boolean;
  checked_at: string;
  services: ServiceStatusSummary[];
}

export interface SyntheticTelemetryUpdatePayload {
  service: string;
  health_status: ServiceHealthStatus;
  error_rate: number;
  response_time_ms: number;
  cpu_usage_percent: number;
  memory_usage_percent: number;
  recent_logs: string[];
}

export interface SimulationUpdateResponse {
  is_synthetic: boolean;
  snapshot: ServiceTelemetrySnapshot;
  newly_detected_incidents: string[];
}

/**
 * Schemas matching `ai_engine.InvestigationReport` and backend Milestone 3/4 endpoints.
 */
export type ConfidenceLevel = 'low' | 'medium' | 'high';
export type InvestigationStatus = 'completed' | 'insufficient_evidence' | 'inconclusive';

export interface ConfidenceScore {
  score: number;
  level: ConfidenceLevel;
  rationale: string;
}

export interface SupportingEvidence {
  source_type: 'log' | 'metric';
  reference: string;
  explanation: string;
}

export interface RecommendedAction {
  action: string;
  priority: 'immediate' | 'short_term' | 'follow_up';
  safety_note: string;
}

export interface InvestigationReport {
  investigation_id?: number;
  incident_id: string;
  incident_summary: string;
  likely_root_cause: string;
  confidence: ConfidenceScore;
  supporting_evidence: SupportingEvidence[];
  recommended_actions: RecommendedAction[];
  recommendation_ids?: string[];
  uncertainty: string;
  investigation_status: InvestigationStatus;
  is_mock: boolean;
  attempt_count?: number;
  created_at?: string;
  updated_at?: string;
}

export type ReviewDecision = 'approved' | 'rejected';

export interface HumanReviewCreatePayload {
  recommendation_index?: number;
  recommendation_id?: string;
  decision: ReviewDecision;
  reviewer: string;
  notes?: string;
}

export interface HumanReviewRecord {
  review_id: string;
  incident_id: string;
  investigation_report_id: number;
  investigation_attempt: number;
  recommendation_index: number;
  recommendation_id: string;
  recommendation_text: string;
  recommendation_priority: string;
  recommendation_safety_note: string;
  decision: ReviewDecision;
  reviewer: string;
  notes: string | null;
  created_at: string;
  remediation_executed: false;
}

export interface HumanReviewHistoryResponse {
  incident_id: string;
  investigation_report_id: number;
  investigation_attempt: number;
  total_reviews: number;
  reviews: HumanReviewRecord[];
  latest_decisions: Record<string, HumanReviewRecord>;
  advisory_only: true;
}
