import { useCallback, useEffect, useRef, useState } from 'react';
import { AnimatedContent } from './MotionPrimitives';
import {
  AlertCircle,
  BrainCircuit,
  CheckCircle2,
  Clock,
  History,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../services/api';
import type {
  HumanReviewHistoryResponse,
  HumanReviewRecord,
  Incident,
  InvestigationReport,
  ReviewDecision,
} from '../types/api';
import { IncidentStatusBadge, SeverityBadge, formatTimestamp } from './StatusBadges';

interface HumanReviewSectionProps {
  incidents: Incident[];
  selectedIncidentId?: string | null;
  backendReachable: boolean;
  reportsByIncidentId?: Record<string, InvestigationReport>;
  onSelectIncident?: (incidentId: string) => void;
  onOpenIncident: (incidentId: string) => void;
  onOpenInvestigationTab?: (incidentId: string) => void;
  onReportLoaded?: (incidentId: string, report: InvestigationReport | null) => void;
}

interface PendingConfirmation {
  recommendationIndex: number;
  recommendationId?: string;
  recommendationText: string;
  priority: string;
  decision: ReviewDecision;
}

const REVIEWER_MIN_LENGTH = 2;
const REVIEWER_MAX_LENGTH = 80;
const NOTES_MAX_LENGTH = 1000;

export function HumanReviewSection({
  incidents,
  selectedIncidentId = null,
  backendReachable,
  reportsByIncidentId = {},
  onSelectIncident,
  onOpenIncident,
  onOpenInvestigationTab,
  onReportLoaded,
}: HumanReviewSectionProps) {
  const [localSelectedId, setLocalSelectedId] = useState<string | null>(
    selectedIncidentId ?? incidents[0]?.incident_id ?? null,
  );
  const activeId = selectedIncidentId ?? localSelectedId ?? incidents[0]?.incident_id ?? null;
  const selectedIncident = incidents.find((i) => i.incident_id === activeId) ?? null;

  const [fetchedReport, setFetchedReport] = useState<InvestigationReport | null>(
    activeId ? (reportsByIncidentId[activeId] ?? null) : null,
  );
  const [reviewHistory, setReviewHistory] = useState<HumanReviewHistoryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);

  const [reviewerLabel, setReviewerLabel] = useState('');
  const [reviewNotes, setReviewNotes] = useState('');
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const [pendingConfirmation, setPendingConfirmation] = useState<PendingConfirmation | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submittingRef = useRef(false);

  const report = fetchedReport ?? (activeId ? (reportsByIncidentId[activeId] ?? null) : null);

  const activeIncidents = incidents.filter(
    (i) => i.status === 'detected' || i.status === 'investigating',
  );

  function handleIncidentChange(nextId: string) {
    setLocalSelectedId(nextId);
    setPendingConfirmation(null);
    setValidationMessage(null);
    setSuccessBanner(null);
    onSelectIncident?.(nextId);
  }

  const loadIncidentReviewState = useCallback(
    async (incidentId: string) => {
      if (!backendReachable) {
        setErrorBanner('Backend is offline. Cannot load investigation recommendations or review history.');
        return;
      }
      setLoading(true);
      setErrorBanner(null);
      try {
        const persistedReport = await apiClient.fetchInvestigationReport(incidentId);
        setFetchedReport(persistedReport);
        onReportLoaded?.(incidentId, persistedReport);

        if (persistedReport) {
          const history = await apiClient.listHumanReviews(incidentId);
          setReviewHistory(history);
        } else {
          setReviewHistory(null);
        }
      } catch (err) {
        setReviewHistory(null);
        setErrorBanner(
          err instanceof Error
            ? err.message
            : 'Failed to retrieve recommendations and human review history.',
        );
      } finally {
        setLoading(false);
      }
    },
    [backendReachable, onReportLoaded],
  );

  useEffect(() => {
    if (!activeId) {
      setFetchedReport(null);
      setReviewHistory(null);
      setErrorBanner(null);
      return;
    }

    const cached = reportsByIncidentId[activeId] ?? null;
    setFetchedReport(cached);
    setPendingConfirmation(null);
    setValidationMessage(null);

    if (!backendReachable) {
      setErrorBanner('Backend is offline. Cannot load investigation recommendations or review history.');
      return;
    }

    let cancelled = false;
    setLoading(true);
    setErrorBanner(null);

    apiClient
      .fetchInvestigationReport(activeId)
      .then(async (persistedReport) => {
        if (cancelled) return;
        setFetchedReport(persistedReport);
        onReportLoaded?.(activeId, persistedReport);

        if (!persistedReport) {
          setReviewHistory(null);
          return;
        }
        const history = await apiClient.listHumanReviews(activeId);
        if (!cancelled) {
          setReviewHistory(history);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorBanner(
            err instanceof Error
              ? err.message
              : 'Failed to retrieve recommendations and human review history.',
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeId, backendReachable]);

  function getLatestDecision(index: number, recId?: string): HumanReviewRecord | null {
    if (!reviewHistory) return null;
    if (recId) {
      return reviewHistory.latest_decisions[recId] ?? null;
    }
    const fallback = reviewHistory.reviews.find((r) => r.recommendation_index === index);
    return fallback ?? null;
  }

  function openConfirmation(
    recommendationIndex: number,
    recommendationId: string | undefined,
    recommendationText: string,
    priority: string,
    decision: ReviewDecision,
  ) {
    setValidationMessage(null);
    setErrorBanner(null);
    setSuccessBanner(null);
    setReviewNotes('');
    setPendingConfirmation({
      recommendationIndex,
      recommendationId,
      recommendationText,
      priority,
      decision,
    });
  }

  async function handleConfirmSubmit() {
    if (!activeId || !pendingConfirmation || !backendReachable) {
      return;
    }
    if (submittingRef.current) {
      return;
    }

    const cleanedReviewer = reviewerLabel.trim();
    if (cleanedReviewer.length < REVIEWER_MIN_LENGTH || cleanedReviewer.length > REVIEWER_MAX_LENGTH) {
      setValidationMessage(
        `Please enter a reviewer label between ${REVIEWER_MIN_LENGTH} and ${REVIEWER_MAX_LENGTH} characters before confirming.`,
      );
      return;
    }

    const cleanedNotes = reviewNotes.trim();
    if (cleanedNotes.length > NOTES_MAX_LENGTH) {
      setValidationMessage(`Review notes must be at most ${NOTES_MAX_LENGTH} characters.`);
      return;
    }

    submittingRef.current = true;
    setSubmitting(true);
    setValidationMessage(null);
    setErrorBanner(null);
    setSuccessBanner(null);

    try {
      const saved = await apiClient.createHumanReview(activeId, {
        recommendation_index: pendingConfirmation.recommendationIndex,
        ...(pendingConfirmation.recommendationId
          ? { recommendation_id: pendingConfirmation.recommendationId }
          : {}),
        decision: pendingConfirmation.decision,
        reviewer: cleanedReviewer,
        ...(cleanedNotes ? { notes: cleanedNotes } : {}),
      });

      // Reload authoritative audit trail from SQLite after backend confirmation
      try {
        const refreshedHistory = await apiClient.listHumanReviews(activeId);
        if (refreshedHistory) {
          setReviewHistory(refreshedHistory);
        }
      } catch {
        // Fallback: merge the backend-confirmed record into local state if refresh fails
        setReviewHistory((prev) => {
          const prevReviews = prev?.reviews ?? [];
          const nextReviews = [saved, ...prevReviews];
          const nextLatest = {
            ...(prev?.latest_decisions ?? {}),
            [saved.recommendation_id]: saved,
          };
          return {
            incident_id: activeId,
            investigation_report_id: saved.investigation_report_id,
            investigation_attempt: saved.investigation_attempt,
            total_reviews: nextReviews.length,
            reviews: nextReviews,
            latest_decisions: nextLatest,
            advisory_only: true,
          };
        });
      }

      setPendingConfirmation(null);
      setReviewNotes('');
      setSuccessBanner(
        `Recorded ${saved.decision.toUpperCase()} decision (${saved.review_id}) by ${saved.reviewer}. No automated remediation was executed.`,
      );
    } catch (err) {
      setErrorBanner(
        err instanceof Error
          ? err.message
          : 'Failed to persist human review decision in SQLite.',
      );
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  return (
    <AnimatedContent>
    <div
      data-testid="human-review-section"
      className="space-y-5"
    >
      {/* Header + Advisory Safety Notice */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Human-in-the-Loop Action Review</h2>
            <p className="card-subtitle">
              Review individual AI recommendations and persist immutable approval or rejection
              decisions to the SQLite audit trail
            </p>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            <span className="badge badge-health-healthy">Review Persistence: Active</span>
            <span className="badge badge-synthetic">Advisory Gate Only</span>
          </div>
        </div>

        <div
          className="alert-banner warning"
          role="note"
          data-testid="advisory-safety-banner"
          style={{ marginBottom: '16px' }}
        >
          <div className="alert-banner-body">
            <ShieldCheck size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
            <div>
              <strong>Advisory Decision Audit Only — No Automatic Remediation</strong>
              <p style={{ margin: '4px 0 0', fontSize: '13px' }}>
                Approving or rejecting a recommendation records an immutable human decision in
                SQLite for auditability and team handoff. TrinetraAI <strong>never</strong> executes
                shell commands, restarts services, modifies infrastructure, or alters the original
                AI recommendation text.
              </p>
            </div>
          </div>
        </div>

        {/* Target Incident + Reviewer Label Controls */}
        <div className="form-grid" style={{ marginBottom: 0, alignItems: 'end' }}>
          <div className="form-field">
            <label htmlFor="review-incident-select">Target Incident</label>
            <select
              id="review-incident-select"
              className="select-control"
              value={activeId ?? ''}
              onChange={(e) => handleIncidentChange(e.target.value)}
              disabled={incidents.length === 0 || submitting}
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

          <div className="form-field">
            <label htmlFor="human-reviewer-input">Reviewer Label (2–80 chars)</label>
            <input
              id="human-reviewer-input"
              data-testid="reviewer-label-input"
              type="text"
              className="input-control"
              placeholder="e.g. oncall-sre or Priya Nair"
              value={reviewerLabel}
              maxLength={REVIEWER_MAX_LENGTH}
              disabled={submitting}
              onChange={(e) => {
                setReviewerLabel(e.target.value);
                if (validationMessage) setValidationMessage(null);
              }}
            />
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
            {activeId && (
              <button
                type="button"
                className="btn"
                data-testid="refresh-reviews-btn"
                disabled={!backendReachable || loading || submitting}
                onClick={() => void loadIncidentReviewState(activeId)}
              >
                <RefreshCw size={14} />
                Refresh Reviews
              </button>
            )}
          </div>
        </div>
      </div>

      {errorBanner && (
        <div className="alert-banner error" role="alert" data-testid="review-error-banner">
          <div className="alert-banner-body">
            <AlertCircle size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
            <div>
              <strong>Human Review Error:</strong> {errorBanner}
            </div>
          </div>
        </div>
      )}

      {successBanner && (
        <div className="alert-banner info" role="status" data-testid="review-success-banner">
          <div className="alert-banner-body">
            <CheckCircle2 size={18} style={{ marginTop: '2px', flexShrink: 0 }} />
            <div>{successBanner}</div>
          </div>
        </div>
      )}

      {/* Main Content: Recommendations + Confirmation Flow */}
      {!selectedIncident ? (
        <div className="card">
          <div className="empty-state">
            <UserCheck size={28} color="var(--text-secondary)" />
            <h3>No Incident Selected</h3>
            <p>
              Create or detect an incident and run an AI investigation to review recommended
              corrective actions here.
            </p>
          </div>
        </div>
      ) : loading && !report ? (
        <div className="card" data-testid="review-loading-state">
          <div className="empty-state">
            <RefreshCw size={22} color="var(--text-secondary)" />
            <h3>Loading Investigation Recommendations &amp; Review History…</h3>
          </div>
        </div>
      ) : !report ? (
        <div className="card" data-testid="review-no-investigation-state">
          <div className="empty-state">
            <BrainCircuit size={28} color="var(--text-secondary)" />
            <h3>No Persisted AI Investigation for {selectedIncident.incident_id}</h3>
            <p style={{ marginBottom: '16px' }}>
              Run an AI investigation first to generate grounded, advisory recommendations for
              human review.
            </p>
            {onOpenInvestigationTab && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onOpenInvestigationTab(selectedIncident.incident_id)}
              >
                Open AI Investigation
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="card" data-testid="review-recommendations-list">
          <div className="card-header">
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                <h3 className="card-title mono">
                  Recommendations for {report.incident_id}
                </h3>
                <SeverityBadge severity={selectedIncident.severity} />
                <IncidentStatusBadge status={selectedIncident.status} />
                {report.is_mock && <span className="badge badge-synthetic">Mock LLM Report</span>}
              </div>
              <p className="card-subtitle" style={{ marginTop: '4px' }}>
                Root cause hypothesis: {report.likely_root_cause}
              </p>
            </div>
            <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
              {report.recommended_actions.length} recommendation(s) ·{' '}
              {reviewHistory?.total_reviews ?? 0} audit decision(s)
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {report.recommended_actions.map((rec, idx) => {
              const recId = report.recommendation_ids?.[idx];
              const latest = getLatestDecision(idx, recId);
              const isConfirming = pendingConfirmation?.recommendationIndex === idx;

              const statusBadge =
                latest?.decision === 'approved' ? (
                  <span
                    className="badge badge-health-healthy"
                    data-testid={`rec-status-badge-${idx}`}
                  >
                    <CheckCircle2 size={12} /> Approved
                  </span>
                ) : latest?.decision === 'rejected' ? (
                  <span
                    className="badge badge-sev-critical"
                    data-testid={`rec-status-badge-${idx}`}
                  >
                    <XCircle size={12} /> Rejected
                  </span>
                ) : (
                  <span className="badge badge-status" data-testid={`rec-status-badge-${idx}`}>
                    <Clock size={12} /> Pending Review
                  </span>
                );

              return (
                <div
                  key={recId ?? `${idx}-${rec.action}`}
                  data-testid={`review-rec-card-${idx}`}
                  style={{
                    padding: '14px 16px',
                    borderRadius: '8px',
                    backgroundColor: 'var(--bg-elevated)',
                    border:
                      latest?.decision === 'approved'
                        ? '1px solid var(--status-healthy)'
                        : latest?.decision === 'rejected'
                          ? '1px solid var(--sev-critical)'
                          : '1px solid var(--border-subtle)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'flex-start',
                      gap: '12px',
                      flexWrap: 'wrap',
                    }}
                  >
                    <div style={{ flex: 1, minWidth: '240px' }}>
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '8px',
                          marginBottom: '6px',
                          flexWrap: 'wrap',
                        }}
                      >
                        {statusBadge}
                        <span className="badge badge-status">Priority: {rec.priority}</span>
                        {recId && (
                          <code className="mono" style={{ color: 'var(--text-muted)' }}>
                            {recId}
                          </code>
                        )}
                      </div>
                      <div style={{ fontWeight: 600, fontSize: '14px', marginBottom: '6px' }}>
                        {rec.action}
                      </div>
                      <div
                        style={{
                          fontSize: '12px',
                          color: 'var(--text-secondary)',
                          display: 'flex',
                          alignItems: 'center',
                          gap: '6px',
                        }}
                      >
                        <ShieldAlert size={13} style={{ flexShrink: 0, color: 'var(--sev-medium)' }} />
                        <span>
                          <strong>Safety Note:</strong> {rec.safety_note}
                        </span>
                      </div>
                    </div>

                    <div style={{ display: 'flex', gap: '8px', flexShrink: 0 }}>
                      <button
                        type="button"
                        className="btn"
                        data-testid={`approve-rec-btn-${idx}`}
                        disabled={!backendReachable || submitting}
                        style={{
                          borderColor: 'var(--status-healthy)',
                          color: 'var(--status-healthy)',
                        }}
                        onClick={() =>
                          openConfirmation(idx, recId, rec.action, rec.priority, 'approved')
                        }
                      >
                        <CheckCircle2 size={14} />
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn"
                        data-testid={`reject-rec-btn-${idx}`}
                        disabled={!backendReachable || submitting}
                        style={{
                          borderColor: 'var(--sev-critical)',
                          color: 'var(--sev-critical)',
                        }}
                        onClick={() =>
                          openConfirmation(idx, recId, rec.action, rec.priority, 'rejected')
                        }
                      >
                        <XCircle size={14} />
                        Reject
                      </button>
                    </div>
                  </div>

                  {/* Latest Persisted Decision Summary */}
                  {latest && (
                    <div
                      data-testid={`rec-latest-decision-${idx}`}
                      style={{
                        marginTop: '10px',
                        padding: '8px 12px',
                        borderRadius: '6px',
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-subtle)',
                        fontSize: '12px',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          gap: '8px',
                          flexWrap: 'wrap',
                        }}
                      >
                        <span>
                          <strong>Latest Saved Decision:</strong>{' '}
                          <span className="mono">{latest.decision.toUpperCase()}</span> by{' '}
                          <strong>{latest.reviewer}</strong>
                        </span>
                        <span className="mono" style={{ color: 'var(--text-secondary)' }}>
                          {formatTimestamp(latest.created_at)} · {latest.review_id}
                        </span>
                      </div>
                      {latest.notes && (
                        <div style={{ marginTop: '4px', color: 'var(--text-secondary)' }}>
                          <strong>Notes:</strong> {latest.notes}
                        </div>
                      )}
                    </div>
                  )}

                  {/* Explicit Pre-Submission Confirmation Panel */}
                  {isConfirming && pendingConfirmation && (
                    <div
                      data-testid={`confirm-review-panel-${idx}`}
                      style={{
                        marginTop: '12px',
                        padding: '14px',
                        borderRadius: '8px',
                        backgroundColor: 'var(--bg-surface)',
                        border:
                          pendingConfirmation.decision === 'approved'
                            ? '1px solid var(--status-healthy)'
                            : '1px solid var(--sev-critical)',
                      }}
                    >
                      <div style={{ fontWeight: 600, marginBottom: '6px' }}>
                        Confirm{' '}
                        {pendingConfirmation.decision === 'approved' ? 'Approval' : 'Rejection'} —
                        Advisory Record Only
                      </div>
                      <p
                        style={{
                          margin: '0 0 10px',
                          fontSize: '12px',
                          color: 'var(--text-secondary)',
                        }}
                      >
                        This appends an immutable audit record to SQLite for{' '}
                        <code className="mono">{report.incident_id}</code>. Confirming does{' '}
                        <strong>not</strong> execute any command, restart any service, or apply
                        automated remediation.
                      </p>

                      <div className="form-field" style={{ marginBottom: '10px' }}>
                        <label htmlFor={`review-notes-input-${idx}`}>
                          Optional Review Notes ({reviewNotes.length}/{NOTES_MAX_LENGTH})
                        </label>
                        <textarea
                          id={`review-notes-input-${idx}`}
                          data-testid="review-notes-input"
                          className="input-control"
                          rows={2}
                          maxLength={NOTES_MAX_LENGTH}
                          disabled={submitting}
                          placeholder="Add rationale, verification check results, or handoff notes (optional)"
                          value={reviewNotes}
                          onChange={(e) => setReviewNotes(e.target.value)}
                        />
                      </div>

                      {validationMessage && (
                        <div
                          role="alert"
                          data-testid="review-validation-error"
                          style={{
                            marginBottom: '10px',
                            fontSize: '12px',
                            fontWeight: 500,
                            color: 'var(--sev-critical)',
                          }}
                        >
                          {validationMessage}
                        </div>
                      )}

                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn-primary"
                          data-testid="confirm-review-submit-btn"
                          disabled={submitting || !backendReachable}
                          onClick={() => void handleConfirmSubmit()}
                        >
                          {submitting
                            ? 'Saving Decision…'
                            : pendingConfirmation.decision === 'approved'
                              ? 'Confirm Approval (Record Only)'
                              : 'Confirm Rejection (Record Only)'}
                        </button>
                        <button
                          type="button"
                          className="btn"
                          data-testid="cancel-review-btn"
                          disabled={submitting}
                          onClick={() => {
                            setPendingConfirmation(null);
                            setValidationMessage(null);
                          }}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Bottom Grid: Immutable Audit History + Active Incidents Triage */}
      <div className="two-col-grid">
        <div className="card" data-testid="review-audit-history">
          <div className="card-header">
            <div>
              <h3 className="card-title" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                <History size={15} /> Immutable Review Audit Trail
              </h3>
              <p className="card-subtitle">
                Append-only SQLite history for {activeId ?? 'selected incident'} (newest first)
              </p>
            </div>
            {reviewHistory && (
              <span className="badge badge-status mono">
                {reviewHistory.total_reviews} record(s)
              </span>
            )}
          </div>

          {!reviewHistory || reviewHistory.reviews.length === 0 ? (
            <div className="empty-state" data-testid="review-empty-history">
              <h3>No Review Decisions Recorded Yet</h3>
              <p>
                Once an engineer approves or rejects a recommendation, every decision is preserved
                permanently in this audit log.
              </p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {reviewHistory.reviews.map((item) => (
                <div
                  key={item.review_id}
                  data-testid="audit-history-item"
                  style={{
                    padding: '10px 12px',
                    borderRadius: '6px',
                    backgroundColor: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      gap: '8px',
                      alignItems: 'center',
                      flexWrap: 'wrap',
                      marginBottom: '4px',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                      <span
                        className={`badge ${
                          item.decision === 'approved'
                            ? 'badge-health-healthy'
                            : 'badge-sev-critical'
                        }`}
                      >
                        {item.decision}
                      </span>
                      <strong style={{ fontSize: '13px' }}>{item.reviewer}</strong>
                      <code className="mono" style={{ color: 'var(--text-muted)' }}>
                        {item.review_id}
                      </code>
                    </div>
                    <span className="mono" style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
                      {formatTimestamp(item.created_at)}
                    </span>
                  </div>
                  <div style={{ fontSize: '12px', marginBottom: '4px' }}>
                    <span className="mono" style={{ color: 'var(--text-muted)' }}>
                      #{item.recommendation_index + 1}
                    </span>{' '}
                    {item.recommendation_text}
                  </div>
                  {item.notes && (
                    <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                      Notes: {item.notes}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Active Incidents Requiring Engineer Triage</h3>
              <p className="card-subtitle">
                Live SQLite incidents currently in `detected` or `investigating` status
              </p>
            </div>
          </div>

          {activeIncidents.length === 0 ? (
            <div className="empty-state">
              <h3>Queue Clear</h3>
              <p>No active (`detected` or `investigating`) incidents require triage right now.</p>
            </div>
          ) : (
            <div className="table-wrapper">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Incident</th>
                    <th>Service</th>
                    <th>Severity</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {activeIncidents.map((inc) => (
                    <tr
                      key={inc.incident_id}
                      className={inc.incident_id === activeId ? 'selected-row' : ''}
                      onClick={() => handleIncidentChange(inc.incident_id)}
                    >
                      <td className="mono">{inc.incident_id}</td>
                      <td className="mono">{inc.service}</td>
                      <td>
                        <SeverityBadge severity={inc.severity} />
                      </td>
                      <td>
                        <IncidentStatusBadge status={inc.status} />
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn"
                          onClick={(e) => {
                            e.stopPropagation();
                            onOpenIncident(inc.incident_id);
                          }}
                        >
                          Manage Status
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
    </AnimatedContent>
  );
}
