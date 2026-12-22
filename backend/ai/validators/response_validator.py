import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ai.errors import AIInvalidResponseError

ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


def validate_response(
    response_text: str,
    response_model: type[ResponseModel],
) -> ResponseModel:
    try:
        parsed = json.loads(response_text)
        return response_model.model_validate(parsed)
    except (json.JSONDecodeError, TypeError, ValidationError) as exc:
        raise AIInvalidResponseError() from exc
