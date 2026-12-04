from hashlib import sha256

from sqlalchemy import select

from app.main import MAX_PDF_BYTES
from app.models import Analysis, User


def signup(client, email="person@example.com", password="correct-horse"):
    return client.post(
        "/auth/signup",
        json={"name": "Person", "email": email, "password": password},
    )


def test_signup_login_me_and_logout(client):
    response = signup(client, email="  PERSON@Example.com ")
    assert response.status_code == 201
    assert response.json()["email"] == "person@example.com"
    signup_cookie = response.headers["set-cookie"].lower()
    assert "httponly" in signup_cookie
    assert "samesite=none" in signup_cookie
    assert "secure" in signup_cookie
    assert client.get("/auth/me").json() == response.json()

    logout = client.post("/auth/logout")
    logout_cookie = logout.headers["set-cookie"].lower()
    assert "samesite=none" in logout_cookie
    assert "secure" in logout_cookie
    assert client.get("/auth/me").status_code == 401

    login = client.post(
        "/auth/login",
        json={"email": "PERSON@example.com", "password": "correct-horse"},
    )
    assert login.status_code == 200
    login_cookie = login.headers["set-cookie"].lower()
    assert "samesite=none" in login_cookie
    assert "secure" in login_cookie
    assert client.get("/auth/me").json()["email"] == "person@example.com"


def test_duplicate_signup_returns_409(client):
    assert signup(client).status_code == 201
    response = signup(client, email="PERSON@example.com")
    assert response.status_code == 409


def test_invalid_email_or_password_has_same_401_message(client):
    signup(client)
    wrong_password = client.post(
        "/auth/login",
        json={"email": "person@example.com", "password": "wrong-password"},
    )
    missing_email = client.post(
        "/auth/login",
        json={"email": "unknown@example.com", "password": "wrong-password"},
    )
    assert wrong_password.status_code == missing_email.status_code == 401
    assert wrong_password.json() == missing_email.json() == {
        "detail": "Invalid email or password"
    }


def test_private_endpoints_require_login(client):
    assert client.get("/health").status_code == 200
    assert client.get("/analyses").status_code == 401
    assert client.post(
        "/analyses",
        files={"pdf": ("policy.pdf", b"%PDF-1.4 test", "application/pdf")},
    ).status_code == 401


def test_user_cannot_access_another_users_analysis(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "put_pdf", lambda key, data: None)
    monkeypatch.setattr(main, "get_pdf", lambda key: b"%PDF-1.4 private")
    user_a = signup(client, email="a@example.com").json()
    upload = client.post(
        "/analyses",
        files={"pdf": ("policy.pdf", b"%PDF-1.4 private", "application/pdf")},
    )
    analysis_id = upload.json()["analysis_id"]
    client.post("/auth/logout")
    signup(client, email="b@example.com")

    assert client.get(f"/analyses/{analysis_id}").status_code == 404
    assert client.get(f"/analyses/{analysis_id}/pdf").status_code == 404
    assert client.get("/analyses").json() == []
    assert user_a["id"]


def test_upload_runs_extractor_and_resolver_and_persists_result(client, monkeypatch):
    import app.main as main
    import app.pipeline as pipeline

    pdf = b"%PDF-1.7 example policy"
    stored = {}
    extraction = {
        "facts": {"insurer": "Example Insurance", "fuel": "Petrol"},
        "evidence": [
            {
                "field": "insurer",
                "page": 1,
                "text": "Example Insurance",
            }
        ],
        "flags": [],
    }
    expected_evidence = {
        "insurer": {"page": 1, "text": "Example Insurance"},
    }
    expected_result = {
        "status": "resolved",
        "reason": None,
        "missing_facts": [],
        "rates": {
            "od": {"applicability": "not_applicable"},
            "tp": {"applicability": "applicable", "percent": 12},
        },
        "citations": [],
        "confidence": {"level": "high", "reason": "Mocked test"},
        "warnings": [],
        "trace": [],
        "facts": extraction["facts"],
        "grid": {"file": "grid.xlsx", "sha256": "abc"},
    }
    monkeypatch.setattr(main, "put_pdf", lambda key, data: stored.update({key: data}))
    monkeypatch.setattr(main, "get_pdf", lambda key: stored[key])
    monkeypatch.setattr(pipeline, "get_pdf", lambda key: stored[key])
    monkeypatch.setattr(
        pipeline,
        "load_rater_components",
        lambda root: (
            lambda pdf_path: extraction,
            lambda facts, root: expected_result,
        ),
    )
    signup(client)

    upload = client.post(
        "/analyses",
        files={"pdf": ("policy.pdf", pdf, "application/pdf")},
    )

    assert upload.status_code == 202
    assert upload.json()["status"] == "processing"
    detail = client.get(f"/analyses/{upload.json()['analysis_id']}").json()
    assert detail["status"] == "resolved"
    assert detail["facts"] == extraction["facts"]
    assert detail["evidence"] == expected_evidence
    assert detail["result"] == expected_result
    assert detail["pdf_sha256"] == sha256(pdf).hexdigest()

    history = client.get("/analyses").json()
    assert len(history) == 1
    assert history[0]["insurer"] == "Example Insurance"
    assert history[0]["summary_rates"] == expected_result["rates"]
    assert client.get(f"/analyses/{upload.json()['analysis_id']}/pdf").content == pdf


def test_pipeline_exception_marks_analysis_failed(client, monkeypatch):
    import app.main as main
    import app.pipeline as pipeline

    pdf = b"%PDF-1.7 example policy"
    monkeypatch.setattr(main, "put_pdf", lambda key, data: None)
    monkeypatch.setattr(pipeline, "get_pdf", lambda key: pdf)

    def fail_extraction(root):
        def extract(pdf_path):
            raise RuntimeError("sample extraction failure")

        return extract, lambda facts, root: {}

    monkeypatch.setattr(pipeline, "load_rater_components", fail_extraction)
    signup(client)
    upload = client.post(
        "/analyses",
        files={"pdf": ("policy.pdf", pdf, "application/pdf")},
    )

    detail = client.get(f"/analyses/{upload.json()['analysis_id']}").json()
    assert detail["status"] == "failed"
    assert "sample extraction failure" in detail["error"]

    extraction = {
        "facts": {"insurer": "Example Insurance"},
        "evidence": {"insurer": {"page": 1, "text": "Example Insurance"}},
        "flags": [],
    }
    expected_result = {
        "status": "resolved",
        "rates": {
            "od": {"applicability": "not_applicable"},
            "tp": {"applicability": "applicable", "percent": 12},
        },
        "facts": extraction["facts"],
        "grid": {"file": "grid.xlsx", "sha256": "abc"},
    }
    monkeypatch.setattr(
        pipeline,
        "load_rater_components",
        lambda root: (
            lambda pdf_path: extraction,
            lambda facts, root: expected_result,
        ),
    )

    retry = client.post(f"/analyses/{upload.json()['analysis_id']}/retry")

    assert retry.status_code == 202
    assert retry.json() == {
        "analysis_id": upload.json()["analysis_id"],
        "status": "processing",
    }
    retried_detail = client.get(f"/analyses/{upload.json()['analysis_id']}").json()
    assert retried_detail["status"] == "resolved"
    assert retried_detail["facts"] == extraction["facts"]
    assert retried_detail["evidence"] == extraction["evidence"]
    assert retried_detail["result"] == expected_result
    assert retried_detail["error"] is None


def test_retry_requires_ownership_and_failed_status(client, monkeypatch):
    import app.main as main
    from app.database import get_session_factory

    monkeypatch.setattr(main, "put_pdf", lambda key, data: None)
    monkeypatch.setattr(main, "get_pdf", lambda key: b"%PDF-1.4 private")
    signup(client, email="retry-owner@example.com")
    upload = client.post(
        "/analyses",
        files={"pdf": ("policy.pdf", b"%PDF-1.4 private", "application/pdf")},
    )
    analysis_id = upload.json()["analysis_id"]

    with get_session_factory()() as db:
        analysis = db.get(Analysis, analysis_id)
        analysis.status = "processing"
        db.commit()

    assert client.post(f"/analyses/{analysis_id}/retry").status_code == 409

    client.post("/auth/logout")
    signup(client, email="other-owner@example.com")
    assert client.post(f"/analyses/{analysis_id}/retry").status_code == 404


def test_upload_rejects_wrong_content_type_and_oversize(client):
    signup(client)
    bad_type = client.post(
        "/analyses",
        files={"pdf": ("policy.txt", b"%PDF-1.4", "text/plain")},
    )
    too_large = client.post(
        "/analyses",
        files={
            "pdf": (
                "large.pdf",
                b"%PDF-1.4" + b"x" * MAX_PDF_BYTES,
                "application/pdf",
            )
        },
    )
    assert bad_type.status_code == 415
    assert too_large.status_code == 413


def test_password_is_only_stored_as_a_hash(client):
    signup(client)
    from app.database import get_session_factory

    with get_session_factory()() as db:
        user = db.scalar(select(User).where(User.email == "person@example.com"))
        assert user.password_hash != "correct-horse"
        assert user.password_hash.startswith("$argon2")
