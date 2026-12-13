import json
import re
import unicodedata
from datetime import date, datetime
from typing import Any

from backend.app.pipeline.parsers.base import ParsedDocument, ParserError


class CameraProposalParser:
    """Normalize bounded Camera atto SPARQL rows into deterministic records."""

    version = "camera_proposal_parser_v1"
    required_fields = (
        "atto",
        "numero",
        "titolo",
        "fase",
        "presentazione",
        "dataIter",
        "iniziativa",
    )

    def parse(self, content: bytes) -> ParsedDocument:
        payload = self._load_payload(content)
        bindings = self._bindings(payload)
        grouped: dict[str, dict[str, Any]] = {}

        for index, binding in enumerate(bindings):
            values = {
                field: self._value(binding, field, index)
                for field in self.required_fields
            }
            missing = [field for field in self.required_fields if values[field] is None]
            if missing:
                raise ParserError(
                    f"Camera proposal record {index} is missing required fields: "
                    + ", ".join(missing)
                )
            introduced_at = self._date(values["presentazione"], index, "presentazione")
            status_at = self._date(values["dataIter"], index, "dataIter")
            if status_at < introduced_at:
                raise ParserError(
                    f"Camera proposal record {index} has dataIter before presentazione"
                )
            proposal_uri = values["atto"]
            core = {
                "proposal_uri": proposal_uri,
                "official_id": values["numero"],
                "title": values["titolo"],
                "introduced_at": introduced_at.isoformat(),
                "source_status_label": values["fase"],
                "status_at": status_at.isoformat(),
                "initiative": values["iniziativa"],
                "actors": [],
            }
            existing = grouped.get(proposal_uri)
            if existing is None:
                grouped[proposal_uri] = core
            elif {key: value for key, value in existing.items() if key != "actors"} != {
                key: value for key, value in core.items() if key != "actors"
            }:
                # Keep the latest iter phase by status_at when SPARQL returns multiple fasi.
                if status_at.isoformat() >= existing["status_at"]:
                    grouped[proposal_uri] = core

            initiative = values["iniziativa"].casefold()
            if "governo" in initiative or initiative in {"governativa", "del governo"}:
                actor = {
                    "initiative_type": "governativa",
                    "presenter": "Governo Italiano",
                    "senator_uri": None,
                    "first_signer": None,
                    "initiative_uri": None,
                }
                if actor not in grouped[proposal_uri]["actors"]:
                    grouped[proposal_uri]["actors"].append(actor)

        records = list(grouped.values())
        records.sort(
            key=lambda record: (record["introduced_at"], record["proposal_uri"]),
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
            f"{record['official_id']} | {record['title']} | "
            f"{record['source_status_label']}"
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
            raise ParserError(f"Invalid Camera proposal SPARQL JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise ParserError("Camera proposal response must be a JSON object")
        return payload

    @staticmethod
    def _bindings(payload: dict[str, Any]) -> list[dict[str, Any]]:
        results = payload.get("results")
        bindings = results.get("bindings") if isinstance(results, dict) else None
        if not isinstance(bindings, list):
            raise ParserError("Camera proposal response is missing results.bindings")
        if not all(isinstance(binding, dict) for binding in bindings):
            raise ParserError("Every Camera proposal binding must be an object")
        return bindings

    @staticmethod
    def _value(binding: dict[str, Any], field: str, index: int) -> str | None:
        node = binding.get(field)
        if node is None:
            return None
        if not isinstance(node, dict) or not isinstance(node.get("value"), str):
            raise ParserError(
                f"Camera proposal record {index} has an invalid {field!r} binding"
            )
        value = unicodedata.normalize("NFC", node["value"])
        value = re.sub(r"\s+", " ", value).strip()
        return value or None

    @staticmethod
    def _date(value: str | None, index: int, field: str) -> date:
        raw = (value or "").strip()
        try:
            if re.fullmatch(r"\d{8}", raw):
                return datetime.strptime(raw, "%Y%m%d").date()
            if "T" in raw:
                return date.fromisoformat(raw.split("T", 1)[0])
            return date.fromisoformat(raw)
        except ValueError as exc:
            raise ParserError(
                f"Camera proposal record {index} has invalid {field} date {value!r}"
            ) from exc
