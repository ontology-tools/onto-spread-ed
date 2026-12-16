import abc
from typing import Optional

from pydantic import BaseModel


class LookupTerm(BaseModel):
    id: str
    label: str
    iri: Optional[str] = None
    ontology: Optional[str] = None
    type: Optional[str] = None
    description: Optional[str] = None


class LookupOntology(BaseModel):
    id: str
    prefix: str
    title: Optional[str] = None
    description: Optional[str] = None
    iri: Optional[str] = None
    version_iri: Optional[str] = None
    base_uri: Optional[str] = None


class LookupServiceError(Exception):
    pass


class TermLookupService(abc.ABC):
    """Looks up terms and ontologies of external sources. Methods raise `LookupServiceError` if it is unreachable."""

    name: str
    #: Link to the page of a term, `{id}` is replaced by the URL-encoded term ID
    term_url: str

    @abc.abstractmethod
    def search(self, query: str, ontology: Optional[str] = None) -> list[LookupTerm]:
        """Terms by label or, for a CURIE, by ID, optionally restricted to an ontology"""

    @abc.abstractmethod
    def ontology(self, ontology_id: str) -> Optional[LookupOntology]:
        ...

    @abc.abstractmethod
    def parents(self, term_id: str) -> list[LookupTerm]:
        ...
