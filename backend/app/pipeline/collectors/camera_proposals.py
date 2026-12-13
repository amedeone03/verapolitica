from datetime import datetime, timezone

import httpx

from backend.app.pipeline.collectors.base import CollectedDocument, CollectorError


class CameraProposalCollector:
    """Collect a bounded window of official Camera atti (DDL/PDL) via SPARQL."""

    version = "camera_proposal_collector_v1"
    response_media_type = "application/sparql-results+json"

    def __init__(
        self,
        endpoint: str,
        legislature: int,
        *,
        record_limit: int = 100,
        timeout_seconds: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        if record_limit < 1 or record_limit > 1000:
            raise ValueError("record_limit must be between 1 and 1000")
        self.endpoint = endpoint
        self.legislature = legislature
        self.record_limit = record_limit
        self.timeout_seconds = timeout_seconds
        self.client = client

    @property
    def query(self) -> str:
        legislature_uri = (
            "http://dati.camera.it/ocd/legislatura.rdf/"
            f"repubblica_{self.legislature}"
        )
        return f"""
PREFIX ocd: <http://dati.camera.it/ocd/>
PREFIX dc: <http://purl.org/dc/elements/1.1/>

SELECT DISTINCT
    ?atto ?numero ?titolo ?fase ?presentazione ?dataIter ?iniziativa
WHERE {{
    {{
        SELECT ?atto ?presentazione
        WHERE {{
            ?atto a ocd:atto ;
                ocd:rif_leg <{legislature_uri}> ;
                dc:date ?presentazione .
        }}
        ORDER BY DESC(?presentazione) ?atto
        LIMIT {self.record_limit}
    }}

    ?atto dc:identifier ?numero ;
        dc:title ?titolo ;
        ocd:iniziativa ?iniziativa ;
        ocd:rif_statoIter ?statoIter .
    ?statoIter dc:title ?fase ;
        dc:date ?dataIter .
}}
ORDER BY DESC(?presentazione) ?atto
""".strip()

    def collect(self) -> CollectedDocument:
        headers = {
            "Accept": self.response_media_type,
            "User-Agent": "VeraPolitica/0.1 (+official-data-ingestion)",
        }
        params = {"query": self.query, "format": self.response_media_type}
        try:
            if self.client is not None:
                response = self.client.get(
                    self.endpoint, params=params, headers=headers
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.get(
                        self.endpoint, params=params, headers=headers
                    )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise CollectorError(f"Camera proposal collection failed: {exc}") from exc

        content_type = response.headers.get("content-type", self.response_media_type)
        if "html" in content_type.casefold() or response.content[:1] == b"<":
            raise CollectorError(
                "Camera proposal collection failed: endpoint returned non-SPARQL content"
            )

        return CollectedDocument(
            content=response.content,
            source_url=self.endpoint,
            content_type=self.response_media_type,
            retrieved_at=datetime.now(timezone.utc),
            collector_version=self.version,
        )
