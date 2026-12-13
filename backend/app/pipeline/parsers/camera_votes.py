import json
import re
import unicodedata
from datetime import date, datetime
from typing import Any

from backend.app.pipeline.parsers.base import ParsedDocument, ParserError


class CameraVoteParser:
    """Normalize bounded Camera votazione SPARQL rows."""

    version = "camera_vote_parser_v1"

    def parse(self, content: bytes) -> ParsedDocument:
        payload = self._load_payload(content)
        bindings = self._bindings(payload)
        records: list[dict[str, Any]] = []
        seen: set[str] = set()

        for index, binding in enumerate(bindings):
            vote_uri = self._value(binding, "votazione", index)
            title = self._value(binding, "titolo", index)
            vote_day = self._value(binding, "data", index)
            if not vote_uri or not title or not vote_day:
                raise ParserError(
                    f"Camera vote record {index} is missing votazione/titolo/data"
                )
            if vote_uri in seen:
                continue
            seen.add(vote_uri)
            records.append(
                {
                    "vote_uri": vote_uri,
                    "title": title,
                    "description": self._value(binding, "descrizione", index),
                    "vote_date": self._date(vote_day, index).isoformat(),
                    "favorevoli": self._int(binding, "favorevoli", index),
                    "contrari": self._int(binding, "contrari", index),
                    "astenuti": self._int(binding, "astenuti", index),
                    "presenti": self._int(binding, "presenti", index),
                    "approved": self._bool_flag(binding, "approvato", index),
                    "final_vote": self._bool_flag(binding, "finale", index),
                    "act_uri": self._value(binding, "atto", index),
                    "official_url": self._value(binding, "scheda", index),
                }
            )

        records.sort(
            key=lambda record: (record["vote_date"], record["vote_uri"]),
            reverse=True,
        )
        canonical_json = json.dumps(
            records,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        normalized_text = "\n".join(
            f"{record['vote_uri']} | {record['title']} | {record['vote_date']}"
            for record in records
        )
        return ParsedDocument(
            structured_records=records,
            normalized_text=normalized_text,
            canonical_json=canonical_json,
            parser_version=self.version,
        )

    @staticmethod
    def _load_payload(content: bytes) -> dict[str, Any]:
        try:
            payload = json.loads(content.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ParserError(f"Invalid Camera vote SPARQL JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ParserError("Camera vote response must be a JSON object")
        return payload

    @staticmethod
    def _bindings(payload: dict[str, Any]) -> list[dict[str, Any]]:
        results = payload.get("results")
        bindings = results.get("bindings") if isinstance(results, dict) else None
        if not isinstance(bindings, list):
            raise ParserError("Camera vote response is missing results.bindings")
        if not all(isinstance(binding, dict) for binding in bindings):
            raise ParserError("Every Camera vote binding must be an object")
        return bindings

    @staticmethod
    def _value(binding: dict[str, Any], field: str, index: int) -> str | None:
        node = binding.get(field)
        if node is None:
            return None
        if not isinstance(node, dict) or not isinstance(node.get("value"), str):
            raise ParserError(
                f"Camera vote record {index} has an invalid {field!r} binding"
            )
        value = unicodedata.normalize("NFC", node["value"])
        value = re.sub(r"\s+", " ", value).strip()
        return value or None

    @classmethod
    def _date(cls, value: str, index: int) -> date:
        raw = value.strip()
        try:
            if re.fullmatch(r"\d{8}", raw):
                return datetime.strptime(raw, "%Y%m%d").date()
            if "T" in raw:
                return date.fromisoformat(raw.split("T", 1)[0])
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise ParserError(
                f"Camera vote record {index} has invalid data date {value!r}"
            ) from exc

    @classmethod
    def _int(cls, binding: dict[str, Any], field: str, index: int) -> int | None:
        value = cls._value(binding, field, index)
        if value is None:
            return None
        try:
            return int(value)
        except ValueError as exc:
            raise ParserError(
                f"Camera vote record {index} has invalid {field} {value!r}"
            ) from exc

    @classmethod
    def _bool_flag(cls, binding: dict[str, Any], field: str, index: int) -> bool | None:
        value = cls._value(binding, field, index)
        if value is None:
            return None
        if value in {"1", "true", "True"}:
            return True
        if value in {"0", "false", "False"}:
            return False
        raise ParserError(
            f"Camera vote record {index} has invalid {field} flag {value!r}"
        )
