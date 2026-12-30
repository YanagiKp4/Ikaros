import logging
import secrets
from functools import cache

from fastapi import APIRouter, Depends, HTTPException, Response, status
from postgrest import APIError

from apps.backend.app.core.security import get_current_user
from apps.backend.app.schemas.google import (
    GoogleCode,
    GoogleLinkRequest,
    GoogleLinkResponse,
    GoogleStatusResponse,
)
from apps.backend.app.services.google_service import (
    GoogleApi,
    GoogleApiDisabled,
    GoogleError,
    GoogleNotConfigured,
    GoogleRefused,
    GoogleScopeMissing,
    delete_google_account,
    get_google_account,
    save_google_account,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/google", tags=["Google"])


@cache
def get_google() -> GoogleApi:
    return GoogleApi()


def _database_error(error: APIError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="Error al acceder a la conexión con Google",
    )


def _google_error(error: GoogleError) -> HTTPException:
    # La web distingue cada caso por su código.
    code, detail = {
        GoogleNotConfigured: (503, "Google no está configurado en el servidor"),
        GoogleRefused: (400, "Google no aceptó el permiso"),
        GoogleScopeMissing: (409, "Faltó aceptar los dos permisos"),
        GoogleApiDisabled: (424, "Falta activar Calendar o Gmail en Google"),
    }.get(type(error), (504, "Google no respondió"))
    return HTTPException(status_code=code, detail=detail)


@router.get("", response_model=GoogleStatusResponse)
def read_status(current_user=Depends(get_current_user)):
    try:
        account = get_google_account(current_user["client"], current_user["id"])
    except APIError as error:
        raise _database_error(error) from error
    return {"linked": bool(account), "email": account and account["email"]}


@router.post("/link", response_model=GoogleLinkResponse)
def start_link(
    request: GoogleLinkRequest,
    current_user=Depends(get_current_user),
    google: GoogleApi = Depends(get_google),
):
    state = secrets.token_urlsafe(24)
    try:
        return {
            "url": google.authorization_url(request.redirect_uri, state),
            "state": state,
        }
    except GoogleError as error:
        raise _google_error(error) from error


@router.post("", response_model=GoogleStatusResponse)
def finish_link(
    request: GoogleCode,
    current_user=Depends(get_current_user),
    google: GoogleApi = Depends(get_google),
):
    try:
        token, email = google.connect(request.code, request.redirect_uri)
        save_google_account(
            current_user["client"], current_user["id"], email, token
        )
    except GoogleError as error:
        logger.warning("Google link failed: %s", type(error).__name__)
        raise _google_error(error) from error
    except APIError as error:
        raise _database_error(error) from error
    return {"linked": True, "email": email}


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def unlink(
    current_user=Depends(get_current_user),
    google: GoogleApi = Depends(get_google),
):
    client, user_id = current_user["client"], current_user["id"]
    try:
        account = get_google_account(client, user_id)
        if account:
            delete_google_account(client, user_id)
    except APIError as error:
        raise _database_error(error) from error
    if account:
        try:
            google.revoke(account["refresh_token"])
        except GoogleError:
            # Aquí ya no queda guardado. En Google se puede retirar a mano.
            logger.warning("Google did not confirm the revocation")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
