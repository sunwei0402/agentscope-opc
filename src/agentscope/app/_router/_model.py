# -*- coding: utf-8 -*-
"""The model router."""

from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from ._schema import ListModelsResponse, ListModelsRequest
from ..deps import get_current_user_id, get_storage
from ..storage import StorageBase
from ...credential import CredentialFactory, CustomCredential
from ...model import ModelCard, OpenAIChatModel

model_router = APIRouter(
    prefix="/model",
    tags=["model"],
    responses={404: {"description": "Not found"}},
)


def _generic_openai_parameter_schema() -> dict[str, Any]:
    schema = OpenAIChatModel.Parameters.model_json_schema()
    return {
        "type": "object",
        "properties": schema.get("properties", {}),
        "required": schema.get("required", []),
    }


def _model_card_from_id(model_id: str) -> ModelCard:
    return ModelCard(
        name=model_id,
        label=model_id,
        status="active",
        deprecated_at=None,
        input_types=["text/plain", "image/*"],
        output_types=["text/plain"],
        context_size=128000,
        output_size=8192,
        parameter_schema=_generic_openai_parameter_schema(),
        parameters_overrides={},
    )


async def _list_custom_models(credential: CustomCredential) -> list[ModelCard]:
    base_url = credential.base_url.rstrip("/")
    url = f"{base_url}/models"
    headers = {
        "Authorization": f"Bearer {credential.api_key.get_secret_value()}",
        "Accept": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch models from custom provider: {exc}",
        ) from exc

    raw_models = payload.get("data", payload)
    if not isinstance(raw_models, list):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Custom provider /models response must be a list or contain a data list.",
        )

    model_ids: list[str] = []
    for item in raw_models:
        if isinstance(item, str):
            model_id = item
        elif isinstance(item, dict):
            raw_id = item.get("id") or item.get("name") or item.get("model")
            model_id = str(raw_id) if raw_id else ""
        else:
            model_id = ""
        if model_id and model_id not in model_ids:
            model_ids.append(model_id)

    return [_model_card_from_id(model_id) for model_id in model_ids]


@model_router.get(
    "/",
    response_model=ListModelsResponse,
    summary="List all candidate models under the given credential type",
)
async def list_models(
    body: ListModelsRequest = Depends(),
    user_id: str = Depends(get_current_user_id),
    storage: StorageBase = Depends(get_storage),
) -> ListModelsResponse:
    """Return all candidate models under the given credential type."""
    credential_cls = CredentialFactory.get_credential_class(body.provider)
    if credential_cls is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Provider '{body.provider}' not found.",
        )

    if body.credential_id:
        record = await storage.get_credential(user_id, body.credential_id)
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Credential '{body.credential_id}' not found.",
            )
        credential = CredentialFactory.from_dict(record.data)
        if isinstance(credential, CustomCredential):
            models = await _list_custom_models(credential)
            return ListModelsResponse(models=models, total=len(models))

    models = credential_cls.get_chat_model_class().list_models()
    return ListModelsResponse(models=models, total=len(models))
