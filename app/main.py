import hashlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import (
    SESSION_COOKIE,
    current_user,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.database import get_db
from app.models import Analysis, User, utc_now
from app.pipeline import load_rater_components, process_analysis
from app.settings import get_settings
from app.storage import delete_pdf, ensure_bucket_exists, get_pdf, put_pdf

logger = logging.getLogger(__name__)
MAX_PDF_BYTES = 10 * 1024 * 1024


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return value.strip()


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        name = value.strip()
        if not name:
            raise ValueError("Name must not be blank.")
        return name.lower() if isinstance(value, str) else value


class RerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overrides: dict[str, object] = Field(default_factory=dict)


def create_app(*, check_storage: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if check_storage:
            settings = get_settings()
            if len(settings.auth_secret) < 32:
                raise RuntimeError("AUTH_SECRET must contain at least 32 characters.")
            if not settings.database_url:
                raise RuntimeError("DATABASE_URL must be set.")
            ensure_bucket_exists()
        yield

    application = FastAPI(title="rater-agent", lifespan=lifespan)
    origin = get_settings().frontend_origin
    if origin:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=[origin],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @application.get("/health")
    def health():
        return {"status": "ok"}

    @application.post("/auth/signup", status_code=status.HTTP_201_CREATED)
    def signup(
        payload: SignupRequest,
        response: Response,
        db: Session = Depends(get_db),
    ):
        email = str(payload.email).lower()
        user = User(
            name=payload.name,
            email=email,
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(status_code=409, detail="Email already registered") from error
        db.refresh(user)
        set_session_cookie(response, user)
        return {"id": user.id, "name": user.name, "email": user.email}

    @application.post("/auth/login")
    def login(
        payload: LoginRequest,
        response: Response,
        db: Session = Depends(get_db),
    ):
        user = db.scalar(select(User).where(User.email == str(payload.email).lower()))
        if user is None or not verify_password(user.password_hash, payload.password):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        set_session_cookie(response, user)
        return {"id": user.id, "name": user.name, "email": user.email}

    @application.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(response: Response):
        response.delete_cookie(
            key=SESSION_COOKIE,
            path="/",
            httponly=True,
            secure=get_settings().secure_cookies,
            samesite="lax",
        )
        return response

    @application.get("/auth/me")
    def me(user: User = Depends(current_user)):
        return {"id": user.id, "name": user.name, "email": user.email}

    @application.post("/analyses", status_code=status.HTTP_202_ACCEPTED)
    def upload_analysis(
        background_tasks: BackgroundTasks,
        pdf: UploadFile = File(...),
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        if (pdf.content_type or "").split(";", 1)[0].strip().lower() != "application/pdf":
            raise HTTPException(status_code=415, detail="Upload must use application/pdf.")
        data = pdf.file.read(MAX_PDF_BYTES + 1)
        if len(data) > MAX_PDF_BYTES:
            raise HTTPException(status_code=413, detail="PDF must be 10 MB or smaller.")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF.")

        analysis_id = str(uuid4())
        key = f"users/{user.id}/{analysis_id}.pdf"
        uploaded_filename = (pdf.filename or "policy.pdf").replace("\\", "/")
        safe_filename = Path(uploaded_filename).name
        safe_filename = "".join(
            character
            for character in safe_filename
            if ord(character) >= 32 and ord(character) != 127
        )[:255] or "policy.pdf"
        try:
            put_pdf(key, data)
        except Exception as error:
            logger.exception("Could not store uploaded policy PDF")
            raise HTTPException(status_code=502, detail="Could not store uploaded PDF.") from error

        analysis = Analysis(
            id=analysis_id,
            user_id=user.id,
            filename=safe_filename,
            pdf_key=key,
            pdf_sha256=hashlib.sha256(data).hexdigest(),
            status="processing",
        )
        db.add(analysis)
        try:
            db.commit()
        except Exception:
            db.rollback()
            try:
                delete_pdf(key)
            except Exception:
                logger.exception("Could not remove PDF after failed database insert")
            raise

        background_tasks.add_task(process_analysis, analysis_id)
        return {"analysis_id": analysis_id, "status": "processing"}

    @application.get("/analyses")
    def list_analyses(
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        items = db.scalars(
            select(Analysis)
            .where(Analysis.user_id == user.id)
            .order_by(Analysis.created_at.desc())
        ).all()
        return [
            {
                "id": item.id,
                "filename": item.filename,
                "created_at": item.created_at,
                "status": item.status,
                "insurer": (item.facts or {}).get("insurer")
                or ((item.result or {}).get("facts") or {}).get("insurer"),
                "summary_rates": (item.result or {}).get("rates"),
            }
            for item in items
        ]

    def owned_analysis(analysis_id: str, user: User, db: Session) -> Analysis:
        analysis = db.scalar(
            select(Analysis).where(
                Analysis.id == analysis_id,
                Analysis.user_id == user.id,
            )
        )
        if analysis is None:
            raise HTTPException(status_code=404, detail="Analysis not found")
        return analysis

    @application.get("/analyses/{analysis_id}")
    def get_analysis(
        analysis_id: str,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        analysis = owned_analysis(analysis_id, user, db)
        return {
            "id": analysis.id,
            "filename": analysis.filename,
            "pdf_sha256": analysis.pdf_sha256,
            "status": analysis.status,
            "facts": analysis.facts,
            "evidence": analysis.evidence,
            "flags": analysis.flags,
            "result": analysis.result,
            "error": analysis.error,
            "created_at": analysis.created_at,
            "updated_at": analysis.updated_at,
        }

    @application.post("/analyses/{analysis_id}/retry", status_code=status.HTTP_202_ACCEPTED)
    def retry_analysis(
        analysis_id: str,
        background_tasks: BackgroundTasks,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        analysis = owned_analysis(analysis_id, user, db)
        if analysis.status != "failed":
            raise HTTPException(
                status_code=409,
                detail="Only failed analyses can be retried.",
            )

        updated = db.execute(
            update(Analysis)
            .where(
                Analysis.id == analysis_id,
                Analysis.user_id == user.id,
                Analysis.status == "failed",
            )
            .values(
                status="processing",
                facts=None,
                evidence=None,
                flags=None,
                result=None,
                error=None,
                updated_at=utc_now(),
            )
        )
        if updated.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Analysis is no longer available for retry.",
            )
        db.commit()
        background_tasks.add_task(process_analysis, analysis_id)
        return {"analysis_id": analysis_id, "status": "processing"}

    @application.get("/analyses/{analysis_id}/pdf")
    def download_analysis_pdf(
        analysis_id: str,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        analysis = owned_analysis(analysis_id, user, db)
        try:
            data = get_pdf(analysis.pdf_key)
        except Exception as error:
            logger.exception("Could not retrieve stored policy PDF")
            raise HTTPException(status_code=502, detail="Could not retrieve stored PDF.") from error
        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f"inline; filename*=UTF-8''{quote(analysis.filename, safe='')}"
                )
            },
        )

    @application.post("/analyses/{analysis_id}/rerun")
    def rerun_analysis(
        analysis_id: str,
        payload: RerunRequest,
        db: Session = Depends(get_db),
        user: User = Depends(current_user),
    ):
        analysis = owned_analysis(analysis_id, user, db)
        if analysis.facts is None:
            raise HTTPException(status_code=409, detail="Analysis has no extracted facts to rerun.")
        facts = {**analysis.facts, **payload.overrides}
        try:
            _, resolve = load_rater_components(get_settings().raters_root)
            result = resolve(facts, str(get_settings().raters_root))
        except Exception as error:
            logger.exception("Could not rerun analysis resolution")
            raise HTTPException(status_code=500, detail="Could not rerun analysis.") from error
        analysis.facts = facts
        analysis.result = result
        analysis.status = result["status"]
        analysis.error = None
        analysis.updated_at = utc_now()
        db.commit()
        return {
            "id": analysis.id,
            "status": analysis.status,
            "facts": analysis.facts,
            "result": analysis.result,
        }

    return application


app = create_app()
