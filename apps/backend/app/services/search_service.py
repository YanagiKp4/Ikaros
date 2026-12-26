from textwrap import shorten

from supabase import Client


KIND_NAMES = {"note": "Nota", "task": "Tarea", "file": "Archivo"}


def search_saved(
    client: Client, user_id: str, words: str, kind: str | None = None
) -> list[dict]:
    """Lo guardado que tiene alguna de las palabras, o lo más reciente sin ellas."""
    return client.rpc("search_saved", {
        "owner": user_id, "words": words, "only_kind": kind,
    }).execute().data


def name_result(row: dict) -> str:
    title = row["title"] or shorten(row["content"] or "", 60, placeholder="…")
    return f"{KIND_NAMES[row['kind']]} «{title}»"
