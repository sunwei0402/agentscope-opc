# -*- coding: utf-8 -*-
"""Custom OpenAI-compatible credential."""
from typing import Literal, Type, TYPE_CHECKING

from pydantic import ConfigDict, Field, SecretStr

from ._base import CredentialBase

if TYPE_CHECKING:
    from ..embedding import EmbeddingModelBase
    from ..model import ChatModelBase


class CustomCredential(CredentialBase):
    """Credential for user-defined OpenAI-compatible providers."""

    model_config = ConfigDict(
        title="Custom API",
    )

    type: Literal["custom_credential"] = "custom_credential"
    """The credential type."""

    platform: str = Field(
        description="Custom provider or platform name, e.g. OpenRouter or internal gateway.",
    )
    """The custom provider display name."""

    base_url: str = Field(
        description="The OpenAI-compatible API base URL.",
    )
    """The OpenAI-compatible API base URL."""

    api_key: SecretStr = Field(
        description="The API key for this custom provider.",
    )
    """The API key."""

    @property
    def organization(self) -> None:
        """OpenAI-compatible client hook; custom providers do not use org IDs."""
        return None

    @classmethod
    def get_chat_model_class(cls) -> Type["ChatModelBase"]:
        """Return the OpenAI-compatible chat model class."""
        from ..model import OpenAIChatModel

        return OpenAIChatModel

    @classmethod
    def get_embedding_model_class(cls) -> Type["EmbeddingModelBase"]:
        """Return the OpenAI-compatible embedding model class."""
        from ..embedding import OpenAIEmbeddingModel

        return OpenAIEmbeddingModel
