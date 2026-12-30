from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from apps.backend.app.core.config import ALLOWED_ORIGINS


def _own_page(value: str) -> str:
    if value not in {f"{origin}/google" for origin in ALLOWED_ORIGINS}:
        raise ValueError("Dirección de regreso desconocida")
    return value


# La página de la web a la que Google devuelve a la persona.
RedirectUri = Annotated[str, AfterValidator(_own_page)]


class GoogleLinkRequest(BaseModel):
    redirect_uri: RedirectUri


class GoogleLinkResponse(BaseModel):
    url: str
    # La web comprueba que Google lo devuelva igual.
    state: str


class GoogleCode(BaseModel):
    code: str = Field(min_length=1, max_length=2000)
    redirect_uri: RedirectUri


class GoogleStatusResponse(BaseModel):
    linked: bool
    email: str | None = None
