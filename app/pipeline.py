import importlib
from io import BytesIO
import re
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import get_session_factory
from app.models import Analysis, utc_now
from app.settings import get_settings
from app.storage import get_pdf

_SECRET_PATTERN = re.compile(
    r"(?i)(api[_ -]?key|authorization|secret|password)(\s*[:=]\s*|\s+)([^\s,;]+)"
)


def _safe_error(error: Exception) -> str:
    message = _SECRET_PATTERN.sub(r"\1\2[REDACTED]", str(error))
    return f"{type(error).__name__}: {message}"[:2000]


def load_rater_components(root: Path):
    root_string = str(root.resolve())
    if root_string not in sys.path:
        sys.path.insert(0, root_string)
    extractor_module = importlib.import_module("extractor")
    raterkit_module = importlib.import_module("raterkit")
    return extractor_module.extract, raterkit_module.resolve


def process_analysis(analysis_id: str) -> None:
    settings = get_settings()
    factory = get_session_factory()
    with factory() as db:
        analysis = db.get(Analysis, analysis_id)
        if analysis is None:
            return
        try:
            pdf_data = get_pdf(analysis.pdf_key)
            extract, resolve = load_rater_components(settings.raters_root)
            extraction = extract(BytesIO(pdf_data))
            facts = extraction["facts"]
            evidence = {
                item["field"]: {
                    "page": item["page"],
                    "text": item["text"],
                }
                for item in extraction["evidence"]
            }
            result = resolve(facts, str(settings.raters_root))
            analysis.facts = facts
            analysis.evidence = evidence
            analysis.flags = extraction["flags"]
            analysis.result = result
            analysis.status = result["status"]
            analysis.error = None
        except Exception as error:
            analysis.status = "failed"
            analysis.error = _safe_error(error)
        analysis.updated_at = utc_now()
        db.commit()
