"""Typed errors mapped to a stable JSON error payload for the frontend."""

from __future__ import annotations

from typing import Any


class ServiceError(Exception):
    code = "service_error"
    status = 400
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
        retryable: bool | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status is not None:
            self.status = status
        if retryable is not None:
            self.retryable = retryable
        self.details = details or {}

    def payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "retryable": self.retryable,
                "details": self.details,
            }
        }


class ConfigurationError(ServiceError, ValueError, RuntimeError):
    """Raised when required runtime configuration is missing or invalid."""

    code = "configuration_error"
    status = 500
    retryable = False


class ValidationError(ServiceError):
    code = "validation_error"
    status = 400


class PayloadTooLarge(ServiceError):
    code = "file_too_large"
    status = 413
    retryable = False


class NotFound(ServiceError):
    code = "not_found"
    status = 404


class InvalidPdf(ServiceError):
    code = "invalid_pdf"
    status = 422


class EmptyPdf(ServiceError):
    code = "empty_pdf"
    status = 422


class EncryptedPdf(ServiceError):
    code = "encrypted_pdf"
    status = 422


class UnsupportedDocument(ServiceError):
    code = "unsupported_document"
    status = 422


class NoUnitsFound(ServiceError):
    code = "no_units_found"
    status = 422
    retryable = True


class DuplicateUpload(ServiceError):
    code = "duplicate_upload"
    status = 409


class OcrUnavailable(ServiceError):
    code = "ocr_unavailable"
    status = 422


class AiTimeout(ServiceError):
    code = "ai_timeout"
    status = 504
    retryable = True


class AiUnavailable(ServiceError):
    code = "ai_unavailable"
    status = 502
    retryable = True


class AiParseFailure(ServiceError):
    code = "ai_parse_failed"
    status = 502
    retryable = True


class AiNotConfigured(ServiceError):
    code = "ai_not_configured"
    status = 503
    retryable = False


class AiRateLimited(ServiceError):
    code = "ai_rate_limited"
    status = 429
    retryable = True


class AiMalformedResponse(ServiceError):
    code = "ai_malformed_response"
    status = 502
    retryable = True


class DuplicateQuestion(ServiceError):
    code = "duplicate_question"
    status = 409


class NotSubmitted(ServiceError):
    code = "practice_not_submitted"
    status = 409


class UnsupportedMaterial(ServiceError):
    code = "unsupported_document_format"
    status = 422


class MaterialTooLarge(ServiceError):
    code = "file_too_large"
    status = 413


class MaterialExtractionFailed(ServiceError):
    code = "extraction_failed"
    status = 422


class ScannedPaper(ServiceError):
    code = "scanned_pdf_requires_ocr"
    status = 422
