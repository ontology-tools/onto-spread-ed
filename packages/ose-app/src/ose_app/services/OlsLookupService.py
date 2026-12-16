import re
from typing import Any, Optional
from urllib.parse import quote

import requests

from ose_app.services.TermLookupService import LookupOntology, LookupServiceError, LookupTerm, TermLookupService

_CURIE = re.compile(r"^[A-Za-z][\w.-]*:\w+$")
_FIELDS = "iri,label,obo_id,short_form,ontology_name,type,description,is_defining_ontology"


class OlsLookupService(TermLookupService):
    name = "Ontology Lookup Service"

    def __init__(self, url: str, timeout: float):
        self._api = f"{url.rstrip('/')}/api"
        self._timeout = timeout
        self.term_url = f"{url.rstrip('/')}/search?q={{id}}"

    def _get(self, path: str, **params: Any) -> Optional[Any]:
        """The JSON response, `None` for 404"""
        try:
            response = requests.get(f"{self._api}/{path}", params=params, timeout=self._timeout)
            if response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except (requests.RequestException, ValueError) as e:
            raise LookupServiceError(f"The {self.name} could not be reached: {e}") from e

    @staticmethod
    def _terms(docs: list[dict]) -> list[LookupTerm]:
        """OLS lists a term once per ontology using it: keep the order, but prefer the entry of its defining ontology"""
        terms: dict[str, LookupTerm] = {}
        defined: set[str] = set()
        for d in docs:
            term_id = d.get("obo_id") or d.get("short_form")
            defining = bool(d.get("is_defining_ontology"))
            if not term_id or not d.get("label") or term_id in defined or (term_id in terms and not defining):
                continue
            if defining:
                defined.add(term_id)
            terms[term_id] = LookupTerm(id=term_id, label=d["label"], iri=d.get("iri"), ontology=d.get("ontology_name"),
                                        type=d.get("type"), description=next(iter(d.get("description") or []), None))
        return list(terms.values())

    def search(self, query: str, ontology: Optional[str] = None) -> list[LookupTerm]:
        params: dict[str, Any] = {"q": query, "rows": 25, "fieldList": _FIELDS}
        if _CURIE.match(query):
            params.update(queryFields="obo_id", exact="true")
        elif ontology:
            params["ontology"] = ontology.lower()
        data = self._get("search", **params)
        return self._terms(data["response"]["docs"] if data else [])

    def ontology(self, ontology_id: str) -> Optional[LookupOntology]:
        data = self._get(f"ontologies/{quote(ontology_id.lower(), safe='')}")
        if data is None:
            return None
        config = data.get("config") or {}
        return LookupOntology(
            id=data.get("ontologyId") or ontology_id.lower(),
            prefix=config.get("preferredPrefix") or ontology_id.upper(),
            title=config.get("title"),
            description=config.get("description"),
            iri=config.get("fileLocation") or config.get("id"),
            version_iri=config.get("versionIri"),
            base_uri=next(iter(config.get("baseUris") or []), None),
        )

    def parents(self, term_id: str) -> list[LookupTerm]:
        ontology = term_id.split(":")[0].lower()
        data = self._get(f"ontologies/{quote(ontology, safe='')}/parents", id=term_id)
        return self._terms(data["_embedded"]["terms"] if data and "_embedded" in data else [])
