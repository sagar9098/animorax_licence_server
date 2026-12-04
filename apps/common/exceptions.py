from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler


def api_exception_handler(exception, context):
    if isinstance(exception, ModelValidationError):
        exception = ValidationError(
            exception.message_dict
            if hasattr(exception, "message_dict")
            else exception.messages
        )
    elif isinstance(exception, IntegrityError):
        exception = ValidationError("The record conflicts with an existing constraint.")
    response = exception_handler(exception, context)
    if response is not None:
        response.data = {
            "status": "error",
            "error": {"code": "licence_error", "details": response.data},
        }
        response["Cache-Control"] = "private, no-store"
    return response
