"""Tests for Milestone 4 Human-in-the-Loop Review API, SQLite audit persistence, and safety guarantees."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from backend.app.config import BackendConfig
from backend.app.main import create_app


def _create_incident_and_investigate(
    client: TestClient,
    incident_id: str,
    service: str = "payment-api",
) -> dict:
    """Helper to create an incident and run a mock AI investigation."""
    create_resp = client.post(
        "/api/v1/incidents",
        json={
            "incident_id": incident_id,
            "service": service,
            "severity": "critical",
            "description": f"Database connectivity failure on {service}.",
            "logs": [
                "Database connection failed",
                "Request returned HTTP 500",
            ],
            "metrics": {
                "error_rate": 0.45,
                "response_time_ms": 3200.0,
            },
        },
    )
    assert create_resp.status_code == 201

    inv_resp = client.post(f"/api/v1/incidents/{incident_id}/investigate")
    assert inv_resp.status_code == 200
    report = inv_resp.json()
    assert len(report["recommended_actions"]) >= 2
    assert len(report["recommendation_ids"]) == len(report["recommended_actions"])
    return report


class TestHumanReviewEndpoints:
    """Covers approval, rejection, audit history, validation, isolation, concurrency, and restart persistence."""

    def test_successful_approval_and_immutable_investigation_report(
        self,
        test_client: TestClient,
    ) -> None:
        report = _create_incident_and_investigate(test_client, "INC-REV-01")
        original_actions = report["recommended_actions"]
        first_rec_id = report["recommendation_ids"][0]

        resp = test_client.post(
            "/api/v1/incidents/INC-REV-01/investigation/reviews",
            json={
                "recommendation_index": 0,
                "recommendation_id": first_rec_id,
                "decision": "approved",
                "reviewer": "oncall-sre",
                "notes": "Verified DB console metrics before scheduling manual check.",
            },
        )
        assert resp.status_code == 201
        review = resp.json()
        assert review["review_id"].startswith("REV-")
        assert review["incident_id"] == "INC-REV-01"
        assert review["investigation_report_id"] == report["investigation_id"]
        assert review["investigation_attempt"] == 1
        assert review["recommendation_index"] == 0
        assert review["recommendation_id"] == first_rec_id
        assert review["recommendation_text"] == original_actions[0]["action"]
        assert review["recommendation_priority"] == original_actions[0]["priority"]
        assert review["recommendation_safety_note"] == original_actions[0]["safety_note"]
        assert review["decision"] == "approved"
        assert review["reviewer"] == "oncall-sre"
        assert review["notes"] == "Verified DB console metrics before scheduling manual check."
        assert review["remediation_executed"] is False
        assert "created_at" in review

        # Original AI investigation recommendations remain completely immutable
        after_report = test_client.get("/api/v1/incidents/INC-REV-01/investigation").json()
        assert after_report["recommended_actions"] == original_actions

    def test_successful_rejection_without_notes_and_single_record_lookup(
        self,
        test_client: TestClient,
    ) -> None:
        report = _create_incident_and_investigate(test_client, "INC-REV-02")
        second_rec_id = report["recommendation_ids"][1]

        create_resp = test_client.post(
            "/api/v1/incidents/INC-REV-02/investigation/reviews",
            json={
                "recommendation_id": second_rec_id,
                "decision": "rejected",
                "reviewer": "Alex Rivera",
            },
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created["decision"] == "rejected"
        assert created["recommendation_index"] == 1
        assert created["recommendation_id"] == second_rec_id
        assert created["notes"] is None
        assert created["remediation_executed"] is False

        # Retrieve the specific review record via GET /{review_id}
        get_resp = test_client.get(
            f"/api/v1/incidents/INC-REV-02/investigation/reviews/{created['review_id']}"
        )
        assert get_resp.status_code == 200
        fetched = get_resp.json()
        assert fetched == created

    def test_review_history_retrieval_and_audit_trail_preservation(
        self,
        test_client: TestClient,
    ) -> None:
        report = _create_incident_and_investigate(test_client, "INC-REV-AUDIT")
        rec_0 = report["recommendation_ids"][0]
        rec_1 = report["recommendation_ids"][1]

        # Empty history initially
        empty_resp = test_client.get("/api/v1/incidents/INC-REV-AUDIT/investigation/reviews")
        assert empty_resp.status_code == 200
        assert empty_resp.json()["total_reviews"] == 0
        assert empty_resp.json()["reviews"] == []
        assert empty_resp.json()["latest_decisions"] == {}
        assert empty_resp.json()["advisory_only"] is True

        # 1) Approve recommendation #0
        r1 = test_client.post(
            "/api/v1/incidents/INC-REV-AUDIT/investigation/reviews",
            json={
                "recommendation_index": 0,
                "recommendation_id": rec_0,
                "decision": "approved",
                "reviewer": "sre-primary",
                "notes": "Initial approval for manual verification.",
            },
        ).json()

        # 2) Reject recommendation #1
        r2 = test_client.post(
            "/api/v1/incidents/INC-REV-AUDIT/investigation/reviews",
            json={
                "recommendation_index": 1,
                "recommendation_id": rec_1,
                "decision": "rejected",
                "reviewer": "sre-primary",
                "notes": "Deferring pool config rollback until DBA review.",
            },
        ).json()

        # 3) Later supersede recommendation #0 with a rejection — MUST keep both in audit trail!
        r3 = test_client.post(
            "/api/v1/incidents/INC-REV-AUDIT/investigation/reviews",
            json={
                "recommendation_index": 0,
                "recommendation_id": rec_0,
                "decision": "rejected",
                "reviewer": "sre-lead",
                "notes": "New telemetry shows firewall issue instead.",
            },
        ).json()

        history_resp = test_client.get("/api/v1/incidents/INC-REV-AUDIT/investigation/reviews")
        assert history_resp.status_code == 200
        history = history_resp.json()
        assert history["total_reviews"] == 3
        assert [item["review_id"] for item in history["reviews"]] == [
            r3["review_id"],
            r2["review_id"],
            r1["review_id"],
        ]
        # Latest effective decision for rec_0 is r3 (rejected), while r1 remains intact
        assert history["latest_decisions"][rec_0]["review_id"] == r3["review_id"]
        assert history["latest_decisions"][rec_0]["decision"] == "rejected"
        assert history["latest_decisions"][rec_1]["review_id"] == r2["review_id"]
        assert history["latest_decisions"][rec_1]["decision"] == "rejected"

        # Original r1 is still individually retrievable and unaltered
        r1_lookup = test_client.get(
            f"/api/v1/incidents/INC-REV-AUDIT/investigation/reviews/{r1['review_id']}"
        )
        assert r1_lookup.status_code == 200
        assert r1_lookup.json()["decision"] == "approved"
        assert r1_lookup.json()["reviewer"] == "sre-primary"

    def test_review_persistence_across_app_restarts(
        self,
        sqlite_db_url: str,
    ) -> None:
        app1 = create_app(config=BackendConfig(database_url=sqlite_db_url))
        with TestClient(app1) as client1:
            report = _create_incident_and_investigate(client1, "INC-REV-PERSIST")
            r_approve = client1.post(
                "/api/v1/incidents/INC-REV-PERSIST/investigation/reviews",
                json={
                    "recommendation_index": 0,
                    "recommendation_id": report["recommendation_ids"][0],
                    "decision": "approved",
                    "reviewer": "oncall-alice",
                    "notes": "Approved for manual console inspection.",
                },
            )
            assert r_approve.status_code == 201
            saved_id = r_approve.json()["review_id"]

        # Restart fresh FastAPI app against the same SQLite database
        app2 = create_app(config=BackendConfig(database_url=sqlite_db_url))
        with TestClient(app2) as client2:
            hist = client2.get("/api/v1/incidents/INC-REV-PERSIST/investigation/reviews")
            assert hist.status_code == 200
            data = hist.json()
            assert data["total_reviews"] == 1
            assert data["reviews"][0]["review_id"] == saved_id
            assert data["reviews"][0]["decision"] == "approved"
            assert data["reviews"][0]["reviewer"] == "oncall-alice"

            single = client2.get(
                f"/api/v1/incidents/INC-REV-PERSIST/investigation/reviews/{saved_id}"
            )
            assert single.status_code == 200
            assert single.json()["notes"] == "Approved for manual console inspection."

    def test_missing_incident_and_missing_investigation_return_404(
        self,
        test_client: TestClient,
    ) -> None:
        valid_body = {
            "recommendation_index": 0,
            "decision": "approved",
            "reviewer": "oncall-sre",
        }

        # Missing incident
        assert (
            test_client.post(
                "/api/v1/incidents/INC-DOES-NOT-EXIST/investigation/reviews",
                json=valid_body,
            ).status_code
            == 404
        )
        assert (
            test_client.get(
                "/api/v1/incidents/INC-DOES-NOT-EXIST/investigation/reviews"
            ).status_code
            == 404
        )
        assert (
            test_client.get(
                "/api/v1/incidents/INC-DOES-NOT-EXIST/investigation/reviews/REV-123456789012"
            ).status_code
            == 404
        )

        # Incident exists, but no AI investigation has been run yet
        create_resp = test_client.post(
            "/api/v1/incidents",
            json={
                "incident_id": "INC-NO-INV",
                "service": "auth-service",
                "severity": "medium",
                "description": "Latency spike without investigation yet.",
                "logs": ["Slow token verification"],
                "metrics": {"response_time_ms": 1800.0},
            },
        )
        assert create_resp.status_code == 201

        assert (
            test_client.post(
                "/api/v1/incidents/INC-NO-INV/investigation/reviews",
                json=valid_body,
            ).status_code
            == 404
        )
        assert (
            test_client.get("/api/v1/incidents/INC-NO-INV/investigation/reviews").status_code
            == 404
        )
        assert (
            test_client.get(
                "/api/v1/incidents/INC-NO-INV/investigation/reviews/REV-123456789012"
            ).status_code
            == 404
        )

    def test_invalid_recommendation_references_rejected_with_422(
        self,
        test_client: TestClient,
    ) -> None:
        report = _create_incident_and_investigate(test_client, "INC-REV-BADREF")

        # Out-of-bounds index
        out_of_range = test_client.post(
            "/api/v1/incidents/INC-REV-BADREF/investigation/reviews",
            json={
                "recommendation_index": 99,
                "decision": "approved",
                "reviewer": "oncall-sre",
            },
        )
        assert out_of_range.status_code == 422

        # Mismatched index vs recommendation_id
        mismatched = test_client.post(
            "/api/v1/incidents/INC-REV-BADREF/investigation/reviews",
            json={
                "recommendation_index": 0,
                "recommendation_id": report["recommendation_ids"][1],
                "decision": "approved",
                "reviewer": "oncall-sre",
            },
        )
        assert mismatched.status_code == 422

        # Arbitrary fabricated recommendation_id
        fabricated = test_client.post(
            "/api/v1/incidents/INC-REV-BADREF/investigation/reviews",
            json={
                "recommendation_id": "REC-00-DEADBEEFCAFE",
                "decision": "rejected",
                "reviewer": "oncall-sre",
            },
        )
        assert fabricated.status_code == 422

        # Missing both index and recommendation_id
        missing_ref = test_client.post(
            "/api/v1/incidents/INC-REV-BADREF/investigation/reviews",
            json={
                "decision": "approved",
                "reviewer": "oncall-sre",
            },
        )
        assert missing_ref.status_code == 422

    def test_invalid_decision_reviewer_and_oversized_notes_rejected(
        self,
        test_client: TestClient,
    ) -> None:
        _create_incident_and_investigate(test_client, "INC-REV-VAL")

        # Invalid decision strings (must be exact lowercase 'approved' or 'rejected')
        for bad_decision in ["execute", "APPROVED", "pending", ""]:
            resp = test_client.post(
                "/api/v1/incidents/INC-REV-VAL/investigation/reviews",
                json={
                    "recommendation_index": 0,
                    "decision": bad_decision,
                    "reviewer": "oncall-sre",
                },
            )
            assert resp.status_code == 422

        # Invalid reviewer labels (blank, 1 char, >80 chars, control chars/newline)
        for bad_reviewer in ["", "   ", "a", "x" * 81, "sre\nadmin", "sre\x00user"]:
            resp = test_client.post(
                "/api/v1/incidents/INC-REV-VAL/investigation/reviews",
                json={
                    "recommendation_index": 0,
                    "decision": "approved",
                    "reviewer": bad_reviewer,
                },
            )
            assert resp.status_code == 422

        # Oversized notes (>1000 chars)
        oversized_notes = test_client.post(
            "/api/v1/incidents/INC-REV-VAL/investigation/reviews",
            json={
                "recommendation_index": 0,
                "decision": "approved",
                "reviewer": "oncall-sre",
                "notes": "N" * 1001,
            },
        )
        assert oversized_notes.status_code == 422

        # Confirm zero invalid records were persisted
        hist = test_client.get("/api/v1/incidents/INC-REV-VAL/investigation/reviews").json()
        assert hist["total_reviews"] == 0

    def test_review_isolation_between_incidents(
        self,
        test_client: TestClient,
    ) -> None:
        report_a = _create_incident_and_investigate(test_client, "INC-ISO-A", service="payment-api")
        report_b = _create_incident_and_investigate(test_client, "INC-ISO-B", service="payment-api")

        # Recommendation IDs are incident-scoped and never collide
        assert report_a["recommendation_ids"][0] != report_b["recommendation_ids"][0]

        # Attempting to submit Incident A's recommendation_id against Incident B must fail (422)
        cross_rec = test_client.post(
            "/api/v1/incidents/INC-ISO-B/investigation/reviews",
            json={
                "recommendation_id": report_a["recommendation_ids"][0],
                "decision": "approved",
                "reviewer": "oncall-sre",
            },
        )
        assert cross_rec.status_code == 422

        # Record a valid review on Incident A
        rev_a = test_client.post(
            "/api/v1/incidents/INC-ISO-A/investigation/reviews",
            json={
                "recommendation_index": 0,
                "recommendation_id": report_a["recommendation_ids"][0],
                "decision": "approved",
                "reviewer": "sre-a",
            },
        )
        assert rev_a.status_code == 201
        rev_a_id = rev_a.json()["review_id"]

        # Attempting to read Incident A's review_id via Incident B must return 404
        cross_lookup = test_client.get(
            f"/api/v1/incidents/INC-ISO-B/investigation/reviews/{rev_a_id}"
        )
        assert cross_lookup.status_code == 404

        # Incident B's history remains completely isolated (empty)
        hist_b = test_client.get("/api/v1/incidents/INC-ISO-B/investigation/reviews").json()
        assert hist_b["total_reviews"] == 0

    def test_concurrent_review_submissions_are_safely_persisted(
        self,
        sqlite_db_url: str,
    ) -> None:
        app = create_app(config=BackendConfig(database_url=sqlite_db_url))
        with TestClient(app) as client:
            report = _create_incident_and_investigate(client, "INC-REV-CONC")
            rec_ids = report["recommendation_ids"]

            def submit_one(i: int) -> int:
                idx = i % len(rec_ids)
                decision = "approved" if i % 2 == 0 else "rejected"
                resp = client.post(
                    "/api/v1/incidents/INC-REV-CONC/investigation/reviews",
                    json={
                        "recommendation_index": idx,
                        "recommendation_id": rec_ids[idx],
                        "decision": decision,
                        "reviewer": f"oncall-eng-{i}",
                        "notes": f"Concurrent submission #{i}",
                    },
                )
                return resp.status_code

            with ThreadPoolExecutor(max_workers=8) as pool:
                statuses = list(pool.map(submit_one, range(8)))

            assert statuses == [201] * 8

            hist = client.get("/api/v1/incidents/INC-REV-CONC/investigation/reviews").json()
            assert hist["total_reviews"] == 8
            unique_ids = {item["review_id"] for item in hist["reviews"]}
            assert len(unique_ids) == 8

    def test_review_read_failures_roll_back_session_and_return_500(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        from sqlalchemy.exc import SQLAlchemyError
        from sqlalchemy.orm import Session

        _create_incident_and_investigate(test_client, "INC-REV-READ-ERR")

        rollback_calls: list[bool] = []
        orig_rollback = Session.rollback
        orig_scalars = Session.scalars

        def tracking_rollback(self):  # type: ignore[no-untyped-def]
            rollback_calls.append(True)
            return orig_rollback(self)

        # Fail on the review table query (second scalars call after loading investigation report)
        call_count = {"n": 0}

        def fail_on_second_scalars(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            call_count["n"] += 1
            if call_count["n"] >= 2:
                raise SQLAlchemyError("simulated review history read failure")
            return orig_scalars(self, *args, **kwargs)

        monkeypatch.setattr(Session, "rollback", tracking_rollback)
        monkeypatch.setattr(Session, "scalars", fail_on_second_scalars)

        list_resp = test_client.get("/api/v1/incidents/INC-REV-READ-ERR/investigation/reviews")
        assert list_resp.status_code == 500
        assert "review history" in list_resp.json()["detail"].lower()
        assert len(rollback_calls) == 1

        call_count["n"] = 0
        get_resp = test_client.get(
            "/api/v1/incidents/INC-REV-READ-ERR/investigation/reviews/REV-123456789012"
        )
        assert get_resp.status_code == 500
        assert "review record" in get_resp.json()["detail"].lower()
        assert len(rollback_calls) == 2
