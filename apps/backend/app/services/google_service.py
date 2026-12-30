"""Lee el calendario y el correo de Google. No puede cambiar ni enviar nada."""
import base64
import html
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

import httpx
from supabase import Client

from apps.backend.app.core.config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET


SCOPES = (
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
)
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CALENDAR_URL = "https://www.googleapis.com/calendar/v3"
MAIL_URL = "https://gmail.googleapis.com/gmail/v1/users/me"

MAX_EVENTS = 40
MAX_MAILS = 8
# Lo que el modelo lee de los correos encontrados, entre todos.
MAX_MAIL_TEXT = 10000
MAX_TEXT_PER_MAIL = 4000


class GoogleError(Exception):
    """Google no respondió o respondió algo que no se puede leer."""


class GoogleNotConfigured(GoogleError):
    pass


class GoogleRefused(GoogleError):
    """El permiso no sirve: venció, se retiró o el código ya se usó."""


class GoogleScopeMissing(GoogleError):
    """La persona no marcó los dos permisos."""


class GoogleApiDisabled(GoogleError):
    """Falta activar Calendar o Gmail en el proyecto de Google."""


@dataclass(frozen=True)
class Event:
    title: str
    # Una fecha sin hora es un evento de todo el día; el final no se incluye.
    start: datetime | date
    end: datetime | date
    calendar: str
    place: str = ""
    details: str = ""

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)


@dataclass(frozen=True)
class Mail:
    id: str
    sender: str
    subject: str
    received_at: datetime
    unread: bool
    text: str


class GoogleApi:
    def __init__(
        self,
        client_id: str | None = GOOGLE_CLIENT_ID,
        client_secret: str | None = GOOGLE_CLIENT_SECRET,
        transport: httpx.BaseTransport | None = None,
    ):
        self.configured = bool(client_id and client_secret)
        self._credentials = {
            "client_id": client_id, "client_secret": client_secret,
        }
        self._http = httpx.Client(timeout=20, transport=transport)

    def authorization_url(self, redirect_uri: str, state: str) -> str:
        if not self.configured:
            raise GoogleNotConfigured
        return f"{AUTHORIZE_URL}?" + urlencode({
            "client_id": self._credentials["client_id"],
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            # Sin estos dos, Google solo da un permiso de una hora.
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        })

    def connect(self, code: str, redirect_uri: str) -> tuple[str, str]:
        """Cambia el código por un permiso. Devuelve el permiso y el correo."""
        answer = self._token({
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        })
        if not set(SCOPES) <= set(answer.get("scope", "").split()):
            raise GoogleScopeMissing
        try:
            access, refresh = answer["access_token"], answer["refresh_token"]
            # Comprueba también que las dos API estén activadas.
            self._get(f"{CALENDAR_URL}/users/me/calendarList", access, maxResults=1)
            return refresh, self._get(f"{MAIL_URL}/profile", access)["emailAddress"]
        except KeyError as error:
            raise GoogleError("Respuesta ilegible de Google") from error

    def access(self, refresh_token: str) -> str:
        answer = self._token({
            "grant_type": "refresh_token", "refresh_token": refresh_token,
        })
        try:
            return answer["access_token"]
        except KeyError as error:
            raise GoogleError("Respuesta ilegible de Google") from error

    def revoke(self, refresh_token: str):
        try:
            self._http.post(REVOKE_URL, data={"token": refresh_token})
        except httpx.TransportError as error:
            raise GoogleError("Google no respondió") from error

    def events(self, access: str, start: datetime, end: datetime) -> list[Event]:
        """Los eventos de los calendarios que la persona tiene visibles."""
        zone = start.tzinfo
        calendars = self._get(
            f"{CALENDAR_URL}/users/me/calendarList", access, maxResults=250,
        ).get("items", [])
        found = []
        for calendar in calendars:
            if not calendar.get("selected"):
                continue
            url = f"{CALENDAR_URL}/calendars/{quote(calendar['id'], safe='')}/events"
            try:
                items = self._get(
                    url, access,
                    timeMin=start.isoformat(), timeMax=end.isoformat(),
                    singleEvents="true", orderBy="startTime", maxResults=MAX_EVENTS,
                ).get("items", [])
            except _NotFound:
                # Un calendario ajeno que ya no existe sigue en la lista.
                continue
            found.extend(
                _read_event(item, calendar, zone) for item in items
                if not _declined(item)
            )
        found.sort(key=lambda event: (
            datetime(*event.start.timetuple()[:3], tzinfo=zone)
            if event.all_day else event.start
        ))
        return found[:MAX_EVENTS]

    def mails(
        self,
        access: str,
        zone: ZoneInfo,
        words: str = "",
        sender: str = "",
        unread: bool = False,
        days: int | None = None,
    ) -> list[Mail]:
        filters = []
        if sender := re.sub(r'[(){}"]', " ", sender).strip():
            filters.append(f"from:({sender})")
        if unread:
            filters.append("is:unread")
        if days:
            filters.append(f"newer_than:{days}d")
        words = re.sub(r'[(){}":]', " ", words).strip()
        if not words and not sender:
            filters.append("in:inbox -category:promotions -category:social")

        found = self._find_mails(access, [words, *filters])
        # Gmail pide que estén todas las palabras. Si no hay, basta con una.
        main_words = [word for word in words.split() if len(word) > 3]
        if not found and len(main_words) > 1:
            found = self._find_mails(access, [f"{{{' '.join(main_words)}}}", *filters])

        length = min(MAX_TEXT_PER_MAIL, MAX_MAIL_TEXT // max(len(found), 1))
        return [
            _read_mail(
                self._get(f"{MAIL_URL}/messages/{item['id']}", access, format="full"),
                zone, length,
            )
            for item in found
        ]

    def _find_mails(self, access: str, query: list[str]) -> list[dict]:
        return self._get(
            f"{MAIL_URL}/messages", access,
            q=" ".join(filter(None, query)), maxResults=MAX_MAILS,
        ).get("messages", [])

    def _token(self, data: dict) -> dict:
        if not self.configured:
            raise GoogleNotConfigured
        return self._read(lambda: self._http.post(
            TOKEN_URL, data={**self._credentials, **data}
        ))

    def _get(self, url: str, access: str, **params) -> dict:
        return self._read(lambda: self._http.get(
            url, params=params, headers={"Authorization": f"Bearer {access}"}
        ))

    def _read(self, ask) -> dict:
        try:
            response = ask()
        except httpx.TransportError as error:
            raise GoogleError("Google no respondió") from error
        if response.status_code == httpx.codes.NOT_FOUND:
            raise _NotFound("Google no lo encontró")
        if response.status_code != httpx.codes.OK:
            if "invalid_grant" in response.text:
                raise GoogleRefused
            if "accessNotConfigured" in response.text or (
                "SERVICE_DISABLED" in response.text
            ):
                raise GoogleApiDisabled
            raise GoogleError(f"Google respondió HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as error:
            raise GoogleError("Respuesta ilegible de Google") from error


class _NotFound(GoogleError):
    pass


def _declined(item: dict) -> bool:
    return any(
        person.get("self") and person.get("responseStatus") == "declined"
        for person in item.get("attendees", [])
    )


def _read_event(item: dict, calendar: dict, zone) -> Event:
    def moment(value: dict) -> datetime | date:
        if "dateTime" in value:
            return datetime.fromisoformat(value["dateTime"]).astimezone(zone)
        return date.fromisoformat(value["date"])

    return Event(
        title=item.get("summary") or "Sin título",
        start=moment(item["start"]),
        end=moment(item["end"]),
        calendar="" if calendar.get("primary") else calendar.get("summary", ""),
        place=_plain(item.get("location", ""))[:200],
        details=_plain(item.get("description", ""))[:300],
    )


def _read_mail(message: dict, zone: ZoneInfo, length: int) -> Mail:
    payload = message.get("payload", {})
    headers = {
        header["name"].lower(): header["value"]
        for header in payload.get("headers", [])
    }
    text = _part_text(payload, "text/plain") or _part_text(payload, "text/html")
    return Mail(
        id=message["id"],
        sender=headers.get("from", "remitente desconocido"),
        subject=headers.get("subject") or "Sin asunto",
        received_at=datetime.fromtimestamp(
            int(message["internalDate"]) / 1000, tz=zone
        ),
        unread="UNREAD" in message.get("labelIds", []),
        text=_plain(text or message.get("snippet", ""))[:length],
    )


def _part_text(part: dict, mime_type: str) -> str:
    # Un adjunto de texto también es text/plain, pero lleva nombre.
    if part.get("mimeType") == mime_type and not part.get("filename"):
        data = part.get("body", {}).get("data", "")
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
            errors="replace"
        )
    return "\n".join(filter(None, (
        _part_text(child, mime_type) for child in part.get("parts", [])
    )))


def _plain(text: str) -> str:
    """Texto sin HTML ni enlaces: un enlace ajeno no debe llegar a la respuesta."""
    text = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", text)
    text = html.unescape(re.sub(r"(?s)<[^<>]*>", " ", text))
    text = re.sub(r"(?i)\b(https?://|www\.)\S+", "[enlace]", text)
    # Los boletines rellenan con caracteres invisibles.
    text = re.sub(r"[\u00ad\u034f\u200b-\u200f\u2060\ufeff]", "", text)
    text = re.sub(r"[^\S\n]+", " ", text)
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def get_google_account(client: Client, user_id: str) -> dict | None:
    rows = (
        client.table("google_accounts")
        .select("email, refresh_token")
        .eq("user_id", user_id)
        .execute()
        .data
    )
    return rows[0] if rows else None


def save_google_account(client: Client, user_id: str, email: str, token: str):
    client.table("google_accounts").upsert({
        "user_id": user_id, "email": email, "refresh_token": token,
    }).execute()


def delete_google_account(client: Client, user_id: str):
    client.table("google_accounts").delete().eq("user_id", user_id).execute()
