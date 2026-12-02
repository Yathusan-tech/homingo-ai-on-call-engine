import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { HumanReviewSection } from '../components/HumanReviewSection';
import { InvestigationSection } from '../components/InvestigationSection';
import { BlurText } from '../components/MotionPrimitives';
import { MonitoringSection } from '../components/MonitoringSection';
import { OverviewSection } from '../components/OverviewSection';
import { apiClient } from '../services/api';
import type {
  HealthResponse,
  HumanReviewHistoryResponse,
  HumanReviewRecord,
  Incident,
  InvestigationReport,
  MonitoringMetricsResponse,
  MonitoringServicesResponse,
} from '../types/api';

const mockHealth: HealthResponse = {
  status: 'healthy',
  service: 'AI On-Call Engineer Backend API',
  version: '0.2.0',
  database: 'connected',
  ai_engine_ready: true,
  monitoring_mode: 'synthetic',
  timestamp: '2026-11-29T12:00:00Z',
};

const mockIncidents: Incident[] = [
  {
    incident_id: 'INC-TEST01',
    service: 'payment-api',
    severity: 'critical',
    status: 'detected',
    description: 'Database connection pool exhausted on checkout.',
    timestamp: '2026-11-29T11:58:00Z',
    logs: ['Database connection failed', 'Request returned HTTP 500'],
    metrics: { error_rate: 0.45, response_time_ms: 3200 },
  },
  {
    incident_id: 'INC-TEST02',
    service: 'auth-service',
    severity: 'medium',
    status: 'resolved',
    description: 'Transient Redis cache latency.',
    timestamp: '2026-11-29T10:30:00Z',
    logs: ['Redis ping took 480ms'],
    metrics: { error_rate: 0.02, response_time_ms: 1650 },
  },
];

const mockMetrics: MonitoringMetricsResponse = {
  data_source: 'synthetic_controlled_testbed',
  is_synthetic: true,
  collected_at: '2026-11-29T12:00:00Z',
  newly_detected_incidents: [],
  services: [
    {
      service: 'payment-api',
      health_status: 'degraded',
      error_rate: 0.45,
      response_time_ms: 3200,
      cpu_usage_percent: 72.5,
      memory_usage_percent: 68.0,
      recent_logs: ['[SYNTHETIC] Checkout DB timeout'],
      collected_at: '2026-11-29T12:00:00Z',
      is_synthetic: true,
    },
    {
      service: 'auth-service',
      health_status: 'healthy',
      error_rate: 0.005,
      response_time_ms: 85,
      cpu_usage_percent: 28.0,
      memory_usage_percent: 42.0,
      recent_logs: ['[SYNTHETIC] Auth token verified'],
      collected_at: '2026-11-29T12:00:00Z',
      is_synthetic: true,
    },
  ],
};

const mockServices: MonitoringServicesResponse = {
  data_source: 'synthetic_controlled_testbed',
  is_synthetic: true,
  checked_at: '2026-11-29T12:00:00Z',
  services: [
    {
      service: 'payment-api',
      health_status: 'degraded',
      error_rate: 0.45,
      response_time_ms: 3200,
      active_incident_count: 1,
      last_checked_at: '2026-11-29T12:00:00Z',
      is_synthetic: true,
    },
    {
      service: 'auth-service',
      health_status: 'healthy',
      error_rate: 0.005,
      response_time_ms: 85,
      active_incident_count: 0,
      last_checked_at: '2026-11-29T12:00:00Z',
      is_synthetic: true,
    },
  ],
};

const sampleMockReport: InvestigationReport = {
  investigation_id: 1,
  incident_id: 'INC-TEST01',
  incident_summary: 'Service payment-api experienced DB connectivity failures.',
  likely_root_cause: 'Database connection pool exhaustion.',
  confidence: {
    score: 0.85,
    level: 'high',
    rationale: 'Direct correlation between DB errors and 45% error rate.',
  },
  supporting_evidence: [
    {
      source_type: 'log',
      reference: 'Database connection failed',
      explanation: 'Observed DB connection error.',
    },
    {
      source_type: 'metric',
      reference: 'error_rate=0.45',
      explanation: 'Error rate spiked sharply during checkout.',
    },
  ],
  recommended_actions: [
    {
      action: 'Check active PostgreSQL connections before restarting workers.',
      priority: 'immediate',
      safety_note: 'Read-only diagnostic check.',
    },
    {
      action: 'Inspect recent connection pool configuration changes.',
      priority: 'short_term',
      safety_note: 'Review with on-call lead before rolling back.',
    },
  ],
  recommendation_ids: ['REC-00-AAA111BBB222', 'REC-01-CCC333DDD444'],
  uncertainty: 'Cannot distinguish network ACL change from DB instance overload.',
  investigation_status: 'completed',
  is_mock: true,
  attempt_count: 1,
  created_at: '2026-11-29T12:01:00Z',
  updated_at: '2026-11-29T12:01:00Z',
};

const emptyReviewHistory: HumanReviewHistoryResponse = {
  incident_id: 'INC-TEST01',
  investigation_report_id: 1,
  investigation_attempt: 1,
  total_reviews: 0,
  reviews: [],
  latest_decisions: {},
  advisory_only: true,
};

const sampleApprovedReview: HumanReviewRecord = {
  review_id: 'REV-111122223333',
  incident_id: 'INC-TEST01',
  investigation_report_id: 1,
  investigation_attempt: 1,
  recommendation_index: 0,
  recommendation_id: 'REC-00-AAA111BBB222',
  recommendation_text: 'Check active PostgreSQL connections before restarting workers.',
  recommendation_priority: 'immediate',
  recommendation_safety_note: 'Read-only diagnostic check.',
  decision: 'approved',
  reviewer: 'oncall-sre',
  notes: 'Confirmed DB console is reachable; proceeding manually.',
  created_at: '2026-11-29T12:05:00Z',
  remediation_executed: false,
};

const sampleRejectedReview: HumanReviewRecord = {
  review_id: 'REV-444455556666',
  incident_id: 'INC-TEST01',
  investigation_report_id: 1,
  investigation_attempt: 1,
  recommendation_index: 1,
  recommendation_id: 'REC-01-CCC333DDD444',
  recommendation_text: 'Inspect recent connection pool configuration changes.',
  recommendation_priority: 'short_term',
  recommendation_safety_note: 'Review with on-call lead before rolling back.',
  decision: 'rejected',
  reviewer: 'oncall-sre',
  notes: 'No config deploy occurred in the last 72h.',
  created_at: '2026-11-29T12:06:00Z',
  remediation_executed: false,
};

describe('Homingo AI On-Call Engineer Dashboard', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders Overview KPIs, active & critical incident counts, and service summaries', async () => {
    vi.spyOn(apiClient, 'getHealth').mockResolvedValue(mockHealth);
    vi.spyOn(apiClient, 'listIncidents').mockResolvedValue(mockIncidents);
    vi.spyOn(apiClient, 'getMonitoringMetrics').mockResolvedValue(mockMetrics);
    vi.spyOn(apiClient, 'getMonitoredServices').mockResolvedValue(mockServices);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('Backend Connected')).toBeInTheDocument();
    });

    expect(screen.getByTestId('kpi-active-incidents')).toHaveTextContent('1');
    expect(screen.getByTestId('kpi-critical-incidents')).toHaveTextContent('1');
    expect(screen.getByText('INC-TEST01')).toBeInTheDocument();
  });

  it('navigates to Incidents, opens incident details, and updates status via PATCH', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'getHealth').mockResolvedValue(mockHealth);
    vi.spyOn(apiClient, 'listIncidents').mockResolvedValue(mockIncidents);
    vi.spyOn(apiClient, 'getMonitoringMetrics').mockResolvedValue(mockMetrics);
    vi.spyOn(apiClient, 'getMonitoredServices').mockResolvedValue(mockServices);
    vi.spyOn(apiClient, 'getIncident').mockResolvedValue(mockIncidents[0]);
    const updateSpy = vi
      .spyOn(apiClient, 'updateIncidentStatus')
      .mockResolvedValue({ ...mockIncidents[0], status: 'investigating' });

    render(<App />);
    await waitFor(() => expect(screen.getByText('Backend Connected')).toBeInTheDocument());

    await user.click(screen.getByRole('button', { name: /Incidents/i }));
    expect(screen.getByTestId('incidents-section')).toBeInTheDocument();

    await user.click(screen.getByText('INC-TEST01'));
    await waitFor(() => {
      expect(screen.getByTestId('incident-detail-panel')).toBeInTheDocument();
      expect(screen.getByText(/Database connection failed/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/Update Status:/i), 'investigating');
    expect(updateSpy).toHaveBeenCalledWith('INC-TEST01', 'investigating');
  });

  it('displays live telemetry charts in Monitoring, missing report state when uninvestigated, and advisory safety notice in Human Review', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'getHealth').mockResolvedValue(mockHealth);
    vi.spyOn(apiClient, 'listIncidents').mockResolvedValue(mockIncidents);
    vi.spyOn(apiClient, 'getMonitoringMetrics').mockResolvedValue(mockMetrics);
    vi.spyOn(apiClient, 'getMonitoredServices').mockResolvedValue(mockServices);
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(null);
    vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(null);

    render(<App />);
    await waitFor(() => expect(screen.getByText('Backend Connected')).toBeInTheDocument());

    // Monitoring section
    await user.click(screen.getByRole('button', { name: /Monitoring/i }));
    expect(screen.getByTestId('monitoring-section')).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /Service response time comparison chart/i }),
    ).toBeInTheDocument();

    // AI Investigation section — honest missing-report state (HTTP 404 -> null), zero fabricated reports
    await user.click(screen.getByRole('button', { name: /AI Investigation/i }));
    await waitFor(() => {
      expect(screen.getByTestId('investigation-missing-state')).toBeInTheDocument();
    });
    expect(
      screen.getByText(/No AI Investigation Report Persisted Yet/i),
    ).toBeInTheDocument();

    // Human Review section — live advisory safety notice and missing-investigation empty state
    await user.click(screen.getByRole('button', { name: /Human Review/i }));
    await waitFor(() => {
      expect(screen.getByTestId('advisory-safety-banner')).toBeInTheDocument();
      expect(screen.getByTestId('review-no-investigation-state')).toBeInTheDocument();
    });
    expect(screen.getByTestId('advisory-safety-banner')).toHaveTextContent(
      /No Automatic Remediation/i,
    );
  });

  it('triggers an AI investigation on button click and renders the persisted report', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(null);
    const runSpy = vi
      .spyOn(apiClient, 'runInvestigation')
      .mockResolvedValue(sampleMockReport);
    const completedSpy = vi.fn().mockResolvedValue(undefined);

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
        onInvestigationCompleted={completedSpy}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('investigation-missing-state')).toBeInTheDocument();
    });

    await user.click(screen.getByTestId('run-investigation-btn'));

    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledWith('INC-TEST01');
      expect(screen.getByTestId('investigation-report-view')).toBeInTheDocument();
    });

    expect(completedSpy).toHaveBeenCalledWith(sampleMockReport);
    expect(screen.getByTestId('report-root-cause')).toHaveTextContent(
      'Database connection pool exhaustion.',
    );
    expect(screen.getByText(/Attempt #1/i)).toBeInTheDocument();
  });

  it('loads and displays a saved report with confidence, grounded evidence, and mock indicator', async () => {
    const fetchSpy = vi
      .spyOn(apiClient, 'fetchInvestigationReport')
      .mockResolvedValue(sampleMockReport);

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith('INC-TEST01');
      expect(screen.getByTestId('investigation-report-view')).toBeInTheDocument();
    });

    expect(screen.getByTestId('report-confidence-value')).toHaveTextContent('85% (HIGH)');
    const evidenceItems = screen.getAllByTestId('report-evidence-item');
    expect(evidenceItems).toHaveLength(2);
    expect(screen.getByText('Database connection failed')).toBeInTheDocument();
    expect(screen.getByText('error_rate=0.45')).toBeInTheDocument();
    expect(screen.getAllByTestId('report-recommendation-item')).toHaveLength(2);
    expect(screen.getByTestId('report-uncertainty')).toHaveTextContent(
      'Cannot distinguish network ACL change from DB instance overload.',
    );
    expect(screen.getByTestId('report-provider-badge')).toHaveTextContent('Mock LLM Provider');
  });

  it('displays Live LLM Provider badge when report is_mock is false', async () => {
    const liveReport: InvestigationReport = {
      ...sampleMockReport,
      is_mock: false,
    };
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(liveReport);

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('investigation-report-view')).toBeInTheDocument();
    });
    expect(screen.getByTestId('report-provider-badge')).toHaveTextContent('Live LLM Provider');
  });

  it('shows loading state while an AI investigation is running', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(null);

    let resolveInvestigation!: (report: InvestigationReport) => void;
    const pendingPromise = new Promise<InvestigationReport>((resolve) => {
      resolveInvestigation = resolve;
    });
    vi.spyOn(apiClient, 'runInvestigation').mockReturnValue(pendingPromise);

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('investigation-missing-state')).toBeInTheDocument();
    });

    await user.click(screen.getByTestId('run-investigation-btn'));

    expect(screen.getByTestId('investigation-loading-state')).toBeInTheDocument();
    expect(screen.getByTestId('run-investigation-btn')).toBeDisabled();

    resolveInvestigation(sampleMockReport);

    await waitFor(() => {
      expect(screen.queryByTestId('investigation-loading-state')).not.toBeInTheDocument();
      expect(screen.getByTestId('investigation-report-view')).toBeInTheDocument();
    });
  });

  it('displays error banner when running an AI investigation fails', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(null);
    vi.spyOn(apiClient, 'runInvestigation').mockRejectedValue(
      new Error('AI investigation timed out waiting for the LLM provider.'),
    );

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('investigation-missing-state')).toBeInTheDocument();
    });

    await user.click(screen.getByTestId('run-investigation-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('investigation-error-banner')).toBeInTheDocument();
    });
    expect(screen.getByTestId('investigation-error-banner')).toHaveTextContent(
      /AI investigation timed out waiting for the LLM provider/i,
    );
    expect(screen.queryByTestId('investigation-report-view')).not.toBeInTheDocument();
  });

  it('displays missing report state cleanly when no report exists (HTTP 404)', async () => {
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(null);

    render(
      <InvestigationSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        health={mockHealth}
        backendReachable={true}
        onSelectIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('investigation-missing-state')).toBeInTheDocument();
    });
    expect(screen.queryByTestId('investigation-report-view')).not.toBeInTheDocument();
    expect(screen.queryByTestId('investigation-error-banner')).not.toBeInTheDocument();
  });

  it('handles backend API failure gracefully with clear error banner and offline state', async () => {
    vi.spyOn(apiClient, 'getHealth').mockRejectedValue(
      new Error('Cannot reach backend at http://127.0.0.1:8000 (Failed to fetch).'),
    );
    vi.spyOn(apiClient, 'listIncidents').mockRejectedValue(new Error('Offline'));
    vi.spyOn(apiClient, 'getMonitoringMetrics').mockRejectedValue(new Error('Offline'));
    vi.spyOn(apiClient, 'getMonitoredServices').mockRejectedValue(new Error('Offline'));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId('api-error-banner')).toBeInTheDocument();
    });
    expect(screen.getByText('Backend Offline')).toBeInTheDocument();
    expect(screen.getByText('Backend Unreachable')).toBeInTheDocument();
  });
});

describe('Milestone 4 Human-in-the-Loop Review Workflow', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('displays AI recommendations with priority, safety note, pending status, and clear non-execution advisory warning', async () => {
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(emptyReviewHistory);

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('review-recommendations-list')).toBeInTheDocument();
    });

    // Clear non-execution advisory safety banner
    expect(screen.getByTestId('advisory-safety-banner')).toHaveTextContent(
      /never executes shell commands, restarts services, modifies infrastructure/i,
    );

    // Recommendations, priority, safety note, and Pending status badges
    expect(
      screen.getByText('Check active PostgreSQL connections before restarting workers.'),
    ).toBeInTheDocument();
    expect(screen.getByText(/Read-only diagnostic check\./i)).toBeInTheDocument();
    expect(screen.getByText(/Priority: immediate/i)).toBeInTheDocument();
    expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Pending Review');
    expect(screen.getByTestId('rec-status-badge-1')).toHaveTextContent('Pending Review');
    expect(screen.getByTestId('review-empty-history')).toBeInTheDocument();
  });

  it('validates reviewer label, confirms and approves a recommendation with notes, and updates audit state', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    const listSpy = vi
      .spyOn(apiClient, 'listHumanReviews')
      .mockResolvedValueOnce(emptyReviewHistory)
      .mockResolvedValueOnce({
        ...emptyReviewHistory,
        total_reviews: 1,
        reviews: [sampleApprovedReview],
        latest_decisions: {
          [sampleApprovedReview.recommendation_id]: sampleApprovedReview,
        },
      });
    const createSpy = vi
      .spyOn(apiClient, 'createHumanReview')
      .mockResolvedValue(sampleApprovedReview);

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('approve-rec-btn-0')).toBeInTheDocument();
    });

    // Click Approve -> opens explicit confirmation panel stating no automated remediation executes
    await user.click(screen.getByTestId('approve-rec-btn-0'));
    expect(screen.getByTestId('confirm-review-panel-0')).toBeInTheDocument();
    expect(screen.getByTestId('confirm-review-panel-0')).toHaveTextContent(
      /does not execute any command/i,
    );

    // Submitting without a reviewer label is rejected client-side without calling backend
    await user.click(screen.getByTestId('confirm-review-submit-btn'));
    expect(screen.getByTestId('review-validation-error')).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();

    // Provide reviewer label and optional notes, then confirm
    await user.type(screen.getByTestId('reviewer-label-input'), 'oncall-sre');
    await user.type(
      screen.getByTestId('review-notes-input'),
      'Confirmed DB console is reachable; proceeding manually.',
    );
    await user.click(screen.getByTestId('confirm-review-submit-btn'));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith('INC-TEST01', {
        recommendation_index: 0,
        recommendation_id: 'REC-00-AAA111BBB222',
        decision: 'approved',
        reviewer: 'oncall-sre',
        notes: 'Confirmed DB console is reachable; proceeding manually.',
      });
      expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Approved');
    });

    expect(listSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId('review-success-banner')).toHaveTextContent(
      /No automated remediation was executed/i,
    );
    expect(screen.getByTestId('rec-latest-decision-0')).toHaveTextContent('oncall-sre');
    expect(screen.getAllByTestId('audit-history-item')).toHaveLength(1);
  });

  it('confirms and rejects a recommendation and updates badge to Rejected', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    vi.spyOn(apiClient, 'listHumanReviews')
      .mockResolvedValueOnce(emptyReviewHistory)
      .mockResolvedValueOnce({
        ...emptyReviewHistory,
        total_reviews: 1,
        reviews: [sampleRejectedReview],
        latest_decisions: {
          [sampleRejectedReview.recommendation_id]: sampleRejectedReview,
        },
      });
    const createSpy = vi
      .spyOn(apiClient, 'createHumanReview')
      .mockResolvedValue(sampleRejectedReview);

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('reject-rec-btn-1')).toBeInTheDocument();
    });

    await user.type(screen.getByTestId('reviewer-label-input'), 'oncall-sre');
    await user.click(screen.getByTestId('reject-rec-btn-1'));
    await user.type(
      screen.getByTestId('review-notes-input'),
      'No config deploy occurred in the last 72h.',
    );
    await user.click(screen.getByTestId('confirm-review-submit-btn'));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith('INC-TEST01', {
        recommendation_index: 1,
        recommendation_id: 'REC-01-CCC333DDD444',
        decision: 'rejected',
        reviewer: 'oncall-sre',
        notes: 'No config deploy occurred in the last 72h.',
      });
      expect(screen.getByTestId('rec-status-badge-1')).toHaveTextContent('Rejected');
    });
  });

  it('loads saved review history on mount and restores decisions across simulated page refresh', async () => {
    const persistedHistory: HumanReviewHistoryResponse = {
      incident_id: 'INC-TEST01',
      investigation_report_id: 1,
      investigation_attempt: 1,
      total_reviews: 2,
      reviews: [sampleRejectedReview, sampleApprovedReview],
      latest_decisions: {
        [sampleApprovedReview.recommendation_id]: sampleApprovedReview,
        [sampleRejectedReview.recommendation_id]: sampleRejectedReview,
      },
      advisory_only: true,
    };

    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    const listSpy = vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(persistedHistory);

    const { unmount } = render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Approved');
      expect(screen.getByTestId('rec-status-badge-1')).toHaveTextContent('Rejected');
    });
    expect(screen.getAllByTestId('audit-history-item')).toHaveLength(2);

    // Simulate full browser reload by unmounting and mounting cleanly
    unmount();

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledTimes(2);
      expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Approved');
      expect(screen.getByTestId('rec-status-badge-1')).toHaveTextContent('Rejected');
    });
    expect(screen.getByTestId('rec-latest-decision-0')).toHaveTextContent('REV-111122223333');
    expect(screen.getByTestId('rec-latest-decision-1')).toHaveTextContent('REV-444455556666');
  });

  it('displays API error banner on submission failure and never fabricates saved decisions', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(emptyReviewHistory);
    vi.spyOn(apiClient, 'createHumanReview').mockRejectedValue(
      new Error('Failed to persist human review decision in SQLite.'),
    );

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('approve-rec-btn-0')).toBeInTheDocument();
    });

    await user.type(screen.getByTestId('reviewer-label-input'), 'oncall-sre');
    await user.click(screen.getByTestId('approve-rec-btn-0'));
    await user.click(screen.getByTestId('confirm-review-submit-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('review-error-banner')).toHaveTextContent(
        /Failed to persist human review decision in SQLite/i,
      );
    });
    // Must stay Pending — never pretend the decision was saved
    expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Pending Review');
    expect(screen.queryByTestId('rec-latest-decision-0')).not.toBeInTheDocument();
  });

  it('prevents duplicate submissions while a review POST is already in flight', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(sampleMockReport);
    vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(emptyReviewHistory);

    let resolveCreate!: (record: HumanReviewRecord) => void;
    const pendingCreate = new Promise<HumanReviewRecord>((resolve) => {
      resolveCreate = resolve;
    });
    const createSpy = vi.spyOn(apiClient, 'createHumanReview').mockReturnValue(pendingCreate);

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('approve-rec-btn-0')).toBeInTheDocument();
    });

    await user.type(screen.getByTestId('reviewer-label-input'), 'oncall-sre');
    await user.click(screen.getByTestId('approve-rec-btn-0'));

    const submitBtn = screen.getByTestId('confirm-review-submit-btn');
    await user.click(submitBtn);
    expect(submitBtn).toBeDisabled();
    // Attempt a second rapid click while still in flight
    await user.click(submitBtn);
    expect(createSpy).toHaveBeenCalledTimes(1);

    resolveCreate(sampleApprovedReview);
    await waitFor(() => {
      expect(screen.queryByTestId('confirm-review-panel-0')).not.toBeInTheDocument();
    });
  });

  it('does not misattribute an older recommendation decision when recommendation_id changes after re-investigation', async () => {
    const updatedReport: InvestigationReport = {
      ...sampleMockReport,
      attempt_count: 2,
      recommendation_ids: ['REC-00-NEW999HASH888', 'REC-01-CCC333DDD444'],
    };
    const historyWithOldRec0: HumanReviewHistoryResponse = {
      incident_id: 'INC-TEST01',
      investigation_report_id: 1,
      investigation_attempt: 2,
      total_reviews: 1,
      reviews: [sampleApprovedReview],
      latest_decisions: {
        [sampleApprovedReview.recommendation_id]: sampleApprovedReview,
      },
      advisory_only: true,
    };

    vi.spyOn(apiClient, 'fetchInvestigationReport').mockResolvedValue(updatedReport);
    vi.spyOn(apiClient, 'listHumanReviews').mockResolvedValue(historyWithOldRec0);

    render(
      <HumanReviewSection
        incidents={mockIncidents}
        selectedIncidentId="INC-TEST01"
        backendReachable={true}
        onOpenIncident={() => {}}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId('review-recommendations-list')).toBeInTheDocument();
    });

    // Recommendation #0 has a new hash so it must show Pending Review, NOT the old Approved decision
    expect(screen.getByTestId('rec-status-badge-0')).toHaveTextContent('Pending Review');
    expect(screen.queryByTestId('rec-latest-decision-0')).not.toBeInTheDocument();
    // Historical audit trail still preserves the older review record
    expect(screen.getAllByTestId('audit-history-item')).toHaveLength(1);
  });
});

describe('Stage 3 Frontend Styling & Reliability Regressions', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.classList.add('dark');
  });

  it('displays actual SQLite connected and degraded status in Overview without fabricating offline values', () => {
    const { rerender } = render(
      <OverviewSection
        health={mockHealth}
        incidents={mockIncidents}
        services={mockServices.services}
        loading={false}
        backendReachable={true}
        onSelectIncident={() => {}}
        onNavigateTab={() => {}}
      />,
    );

    expect(screen.getByTestId('kpi-database-status')).toHaveTextContent(/SQLite:\s*connected/i);

    rerender(
      <OverviewSection
        health={{ ...mockHealth, status: 'degraded', database: 'error' }}
        incidents={mockIncidents}
        services={mockServices.services}
        loading={false}
        backendReachable={true}
        onSelectIncident={() => {}}
        onNavigateTab={() => {}}
      />,
    );

    expect(screen.getByTestId('kpi-database-status')).toHaveTextContent(/SQLite:\s*error/i);
    expect(screen.getByTestId('kpi-database-status')).toHaveTextContent(/degraded/i);

    rerender(
      <OverviewSection
        health={null}
        incidents={[]}
        services={[]}
        loading={false}
        backendReachable={false}
        onSelectIncident={() => {}}
        onNavigateTab={() => {}}
      />,
    );

    expect(screen.getByTestId('kpi-database-status')).toHaveTextContent(/SQLite:\s*—/);
    expect(screen.getByTestId('kpi-database-status')).not.toHaveTextContent(/connected/i);
  });

  it('renders exactly two ECharts in MonitoringSection without duplicate legacy charts', () => {
    const { container } = render(
      <MonitoringSection
        metricsData={mockMetrics}
        servicesSummary={mockServices.services}
        backendReachable={true}
        onTelemetryUpdated={async () => {}}
        onNotifyError={() => {}}
      />,
    );

    const chartImgs = screen.getAllByRole('img');
    expect(chartImgs).toHaveLength(2);
    expect(
      screen.getByRole('img', { name: /Service response time comparison chart/i }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: /Service CPU and memory utilization chart/i }),
    ).toBeInTheDocument();
    expect(container.querySelector('svg[role="img"]')).toBeNull();
  });

  it('keeps TrinetraAI branding, keeps backend status visible on small screens, toggles theme, and avoids redundant getIncident fetches', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'getHealth').mockResolvedValue(mockHealth);
    vi.spyOn(apiClient, 'listIncidents').mockResolvedValue(mockIncidents);
    vi.spyOn(apiClient, 'getMonitoringMetrics').mockResolvedValue(mockMetrics);
    vi.spyOn(apiClient, 'getMonitoredServices').mockResolvedValue(mockServices);
    const getIncidentSpy = vi.spyOn(apiClient, 'getIncident').mockResolvedValue(mockIncidents[0]);

    render(<App />);
    await waitFor(() => expect(screen.getByText('Backend Connected')).toBeInTheDocument());

    // Branding remains TrinetraAI via logo image
    const brandLogo = screen.getByRole('img', { name: /TrinetraAI/i });
    expect(brandLogo).toBeInTheDocument();
    expect(brandLogo).toHaveAttribute('src', '/logo.png');

    // Backend status container is not hidden on narrow screens
    const statusPill = screen.getByTestId('backend-connection-pill');
    expect(statusPill.parentElement?.className).not.toContain('hidden');

    // Open Incidents and select an incident -> getIncident called once
    await user.click(screen.getByRole('button', { name: /Incidents/i }));
    await user.click(screen.getByText('INC-TEST01'));
    await waitFor(() => {
      expect(screen.getByTestId('incident-detail-panel')).toBeInTheDocument();
    });
    expect(getIncidentSpy).toHaveBeenCalledTimes(1);

    // Toggling theme re-renders App but must NOT trigger redundant getIncident requests
    await user.click(screen.getByRole('button', { name: /Switch to light theme/i }));
    expect(document.documentElement.classList.contains('dark')).toBe(false);
    expect(window.localStorage.getItem('trinetraai-theme')).toBe('light');
    expect(getIncidentSpy).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: /Switch to dark theme/i }));
    expect(document.documentElement.classList.contains('dark')).toBe(true);
    expect(getIncidentSpy).toHaveBeenCalledTimes(1);
  });

  it('re-triggers BlurText reveal transition when text prop changes', () => {
    const callbacks: FrameRequestCallback[] = [];
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      callbacks.push(cb);
      return callbacks.length;
    });
    vi.spyOn(window, 'cancelAnimationFrame').mockImplementation(() => {});

    const { rerender } = render(<BlurText text="Operations Overview" />);
    const el = screen.getByText('Operations Overview');
    expect(el.className).toContain('opacity-0');

    act(() => {
      callbacks.shift()?.(16);
    });
    expect(el.className).toContain('opacity-100');

    rerender(<BlurText text="System Monitoring" />);
    const updatedEl = screen.getByText('System Monitoring');
    expect(updatedEl.className).toContain('opacity-0');

    act(() => {
      callbacks.shift()?.(32);
    });
    expect(updatedEl.className).toContain('opacity-100');
  });
});
