"""Study endpoints: concept lessons, answers, questions, revision and saved answers."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request

from errors import NotFound, ValidationError
from models import study as study_model
from services import ai_service
from services import answer_generator, context_service, question_generator, revision_generator

bp = Blueprint("study", __name__, url_prefix="/api")

SAVE_MODES = {"explain", "2_mark", "8_mark", "16_mark", "questions", "revision", "chat"}
MARKS = {2, 8, 16}


def _body() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _field(body: dict[str, Any], key: str, label: str) -> str:
    value = str(body.get(key) or "").strip()
    if not value:
        raise ValidationError(f"Choose {label} first.")
    return value


def _regenerate(body: dict[str, Any]) -> bool:
    return bool(body.get("regenerate"))


@bp.post("/study/explain")
def study_explain():
    body = _body()
    subject_id = _field(body, "subjectId", "a subject")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    ctx = context_service.load_topic_context(
        subject_id,
        _field(body, "topicId", "a topic"),
    )
    return jsonify(answer_generator.generate_explanation(ctx, regenerate=_regenerate(body)))


@bp.post("/study/answer")
def study_answer():
    body = _body()
    subject_id = _field(body, "subjectId", "a subject")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    ctx = context_service.load_topic_context(
        subject_id,
        _field(body, "topicId", "a topic"),
    )
    try:
        marks = int(body.get("marks"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Choose 2, 8 or 16 marks before generating an answer.") from exc
    if marks not in MARKS:
        raise ValidationError("Answers are available for 2, 8 or 16 marks.")
    return jsonify(answer_generator.generate_answer(ctx, marks, regenerate=_regenerate(body)))


@bp.post("/study/questions")
def study_questions():
    body = _body()
    subject_id = _field(body, "subjectId", "a subject")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    unit_id = str(body.get("unitId") or "").strip() or None
    unit_number = body.get("unitNumber")
    if unit_number is not None and not unit_id:
        try:
            unit_number = int(unit_number)
        except (TypeError, ValueError) as exc:
            raise ValidationError("The unit number must be a number.") from exc
    else:
        unit_number = None
    ctx = context_service.load_unit_context(subject_id, unit_id=unit_id, unit_number=unit_number)
    return jsonify(question_generator.generate_questions(ctx, regenerate=_regenerate(body)))


@bp.post("/study/revision")
def study_revision():
    body = _body()
    subject_id = _field(body, "subjectId", "a subject")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    ctx = context_service.load_topic_context(
        subject_id,
        _field(body, "topicId", "a topic"),
    )
    return jsonify(revision_generator.generate_revision(ctx, regenerate=_regenerate(body)))


@bp.post("/study/saved")
def save_answer():
    client_id = g.current_user["id"]
    body = _body()
    subject_id = _field(body, "subjectId", "a subject")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    topic_id = _field(body, "topicId", "a topic")
    mode = str(body.get("mode") or "").strip()
    if mode not in SAVE_MODES:
        raise ValidationError("Only generated study answers can be saved.")
    ctx = context_service.load_topic_context(subject_id, topic_id)
    sections = ai_service.normalize_sections(body.get("sections"))
    if not sections:
        raise ValidationError("There is no readable answer to save. Generate it first.")
    title = ai_service._text(body.get("title"), 160) or ctx.topic_title
    source_type = ai_service._text(body.get("sourceType"), 60) or "general_ai_knowledge"
    warnings = ai_service.collect_warnings(body.get("warnings"))

    row = study_model.save_answer(
        client_id=client_id,
        subject_id=ctx.subject_id,
        topic_id=ctx.topic_id,
        unit_id=ctx.unit_id,
        mode=mode,
        title=title,
        payload={"title": title, "sections": sections},
        source_type=source_type,
        warnings=warnings,
    )
    return jsonify(study_model.saved_payload(row)), 201


@bp.get("/study/saved")
def list_saved_answers():
    client_id = g.current_user["id"]
    subject_id = (request.args.get("subjectId") or "").strip()
    if not subject_id:
        raise ValidationError("Choose a subject to list its saved answers.")
    from models import subject as subject_model
    if not subject_model.get_subject_for_user(subject_id, g.current_user["id"]):
        from errors import NotFound
        raise NotFound("That subject no longer exists.")
    rows = study_model.list_saved_answers(client_id, subject_id)
    return jsonify({"answers": [study_model.saved_payload(row) for row in rows]})


@bp.delete("/study/saved/<saved_id>")
def delete_saved_answer(saved_id: str):
    client_id = g.current_user["id"]
    if not study_model.delete_saved_answer(client_id, saved_id):
        raise NotFound("That saved answer is not available for this study client.")
    return jsonify({"ok": True, "savedId": saved_id})
