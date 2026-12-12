"""Retrieval over the agent's knowledge base (T19).

The knowledge base is the set of Markdown documents in ``knowledge/`` (Spanish,
with their title and sources in a front matter block). Each ``## section`` is a
chunk; an optional ``<!-- claves: ... -->`` line under its heading lists words a
user may write for it (synonyms, colloquial phrasings, and English words, since the
app's interface is in English), indexed but not shown. A question is matched
against the chunks with BM25 over accent-free, stemmed words: no embeddings, no
external service and no API key, so it runs offline, is deterministic and is fast (well under 1 ms per query).

Try it::

    python -m app.agent.rag "¿cuánto descanso entre series?"
    python -m app.agent.rag --prompt "me duele la rodilla al hacer sentadilla"
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

# Defaults tuned with tests/test_agent_knowledge.py.
TOP_K = 3
MIN_SCORE = 2.0
STEM_LENGTH = 5
K1, B = 1.5, 0.75

# Spanish function words, accent-free (normalize() strips accents first).
STOPWORDS = frozenset(
    """
    a al algo algun alguna algunas alguno algunos ante antes aqui asi aun cada como con contra cual cuales
    cuando de del desde donde durante e el ella ellas ello ellos en entre era eres es esa esas ese eso esos
    esta estas este esto estos estoy fue fueron ha han has hay he hoy la las le les lo los mas me mi mis
    mucho muy nada ni no nos o os otra otro para pero poco por porque que quien se ser si sin sobre son
    soy su sus tambien te tengo tiene tienes tu tus u un una unas uno unos usted ya yo
    puedo puede debo deberia hacer hago hace mejor bien vale cuanto cuanta cuantos cuantas
    """.split()
)
# English function words: the app is in English, so most questions are too. The
# documents are in Spanish; each section's ``claves`` line also lists English words.
STOPWORDS_EN = frozenset(
    """
    about after again all also am an and any are as at be been before being but by can could did do does
    doing don dont for from get got had has have having her here hers him his how if in into is it its just
    me more most my no not now of off on once only or other our out over own same she should so some such
    than that the their them then there these they this those through to too under until up very was we
    were what when where which while who why will with would you your yours im ive id ll re ve
    much many lot lots should shall may might must need want like feel feeling know tell please
    """.split()
)
STOPWORDS = STOPWORDS | STOPWORDS_EN


def normalize(text: str) -> str:
    """Lowercase without accents (``ñ`` becomes ``n``)."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


# Inflectional endings, longest first (bajas/bajar -> baj, dormido/dormir -> dorm).
SUFFIXES = sorted(
    """
    amientos imientos amiento imiento aciones acion adoras adores ador mente ando iendo ing
    ados idos adas idas ado ido ada ida ar er ir as es os a e o s
    """.split(),
    key=len,
    reverse=True,
)


def stem(word: str) -> str:
    """Light Spanish stemmer: drop one ending, then keep a prefix (entrenamiento/entrenar -> entre)."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:STEM_LENGTH]


def tokenize(text: str) -> list[str]:
    """Stemmed content words; numbers are dropped (they matched "70 kg" with "fatiga 70")."""
    words = re.findall(r"[a-z0-9]+", normalize(text))
    return [stem(w) for w in words if len(w) > 1 and w not in STOPWORDS and not w.isdigit()]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", normalize(text)).strip("-")


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    sources: tuple[str, ...]


@dataclass(frozen=True)
class Chunk:
    document: Document
    section: str
    text: str
    keywords: tuple[str, ...] = ()

    @property
    def ref(self) -> str:
        """Stable id of the chunk, e.g. ``descanso#sueno``."""
        return f"{self.document.id}#{slugify(self.section)}"


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


def _parse_front_matter(raw: str, name: str) -> tuple[dict[str, str | list[str]], str]:
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---" or "---" not in [line.strip() for line in lines[1:]]:
        raise ValueError(f"{name}: falta el bloque inicial '---' con title y sources")
    end = [line.strip() for line in lines[1:]].index("---") + 1
    meta: dict[str, str | list[str]] = {}
    key = None
    for line in lines[1:end]:
        if not line.strip():
            continue
        item = re.match(r"\s+-\s+(.*)", line)
        if item and key is not None:
            value = meta.setdefault(key, [])
            if not isinstance(value, list):
                raise ValueError(f"{name}: '{key}' mezcla texto y lista")
            value.append(item.group(1).strip())
            continue
        field = re.match(r"(\w+):\s*(.*)", line)
        if not field:
            raise ValueError(f"{name}: línea no válida en el bloque inicial: {line!r}")
        key, value = field.group(1), field.group(2).strip()
        if value:
            meta[key] = value
    return meta, "\n".join(lines[end + 1 :])


KEYWORDS_LINE = re.compile(r"^<!--\s*claves:(.*?)-->\s*$\n?", re.MULTILINE)


def parse_document(raw: str, doc_id: str) -> list[Chunk]:
    """Split one knowledge document into ``## section`` chunks."""
    meta, body = _parse_front_matter(raw, doc_id)
    title, sources = meta.get("title"), meta.get("sources")
    if not isinstance(title, str):
        raise ValueError(f"{doc_id}: falta 'title'")
    if not isinstance(sources, list) or not sources:
        raise ValueError(f"{doc_id}: hace falta al menos una fuente en 'sources'")
    document = Document(id=doc_id, title=title, sources=tuple(sources))
    chunks = []
    for part in re.split(r"^## ", body, flags=re.MULTILINE)[1:]:
        section, _, text = part.partition("\n")
        keywords: tuple[str, ...] = ()
        if found := KEYWORDS_LINE.search(text):
            keywords = tuple(k.strip() for k in found.group(1).split(",") if k.strip())
            text = KEYWORDS_LINE.sub("", text, count=1)
        if text.strip():
            chunks.append(Chunk(document, section.strip(), text.strip(), keywords))
    if not chunks:
        raise ValueError(f"{doc_id}: no tiene secciones '## '")
    return chunks


class KnowledgeBase:
    """BM25 index over the chunks of the knowledge documents."""

    def __init__(self, chunks: Sequence[Chunk]):
        if not chunks:
            raise ValueError("La base de conocimiento está vacía")
        self.chunks = list(chunks)
        # Indexed text: section heading + body + the section keywords.
        self._terms = [
            Counter(tokenize(f"{c.section} {c.text} {', '.join(c.keywords)}")) for c in self.chunks
        ]
        self._lengths = [sum(t.values()) for t in self._terms]
        self._avg_length = sum(self._lengths) / len(self._lengths)
        df = Counter(term for terms in self._terms for term in terms)
        n = len(self.chunks)
        self._idf = {term: math.log(1 + (n - f + 0.5) / (f + 0.5)) for term, f in df.items()}

    @classmethod
    def from_dir(cls, directory: Path = KNOWLEDGE_DIR) -> KnowledgeBase:
        chunks = []
        for path in sorted(directory.glob("*.md")):
            chunks.extend(parse_document(path.read_text(encoding="utf-8"), path.stem))
        return cls(chunks)

    @property
    def documents(self) -> list[Document]:
        return list(dict.fromkeys(c.document for c in self.chunks))

    def score(self, query: str) -> list[float]:
        query_terms = set(tokenize(query))
        scores = []
        for terms, length in zip(self._terms, self._lengths, strict=True):
            s = 0.0
            for term in query_terms:
                tf = terms.get(term, 0)
                if tf:
                    norm = K1 * (1 - B + B * length / self._avg_length)
                    s += self._idf[term] * tf * (K1 + 1) / (tf + norm)
            scores.append(s)
        return scores

    def search(self, query: str, k: int = TOP_K, min_score: float = MIN_SCORE) -> list[Hit]:
        """Best ``k`` chunks with a score of at least ``min_score`` (may be empty)."""
        ranked = sorted(zip(self.chunks, self.score(query), strict=True), key=lambda cs: -cs[1])
        return [Hit(c, round(s, 3)) for c, s in ranked[:k] if s >= min_score]


@lru_cache
def get_knowledge_base() -> KnowledgeBase:
    return KnowledgeBase.from_dir()


def retrieval_query(message: str, history: Sequence[tuple[str, str]] = ()) -> str:
    """The message plus the previous user turn, for follow-ups ("¿y en peso muerto?")."""
    previous = [content for role, content in history if role == "user"]
    return f"{message} {previous[-1]}" if previous else message


def format_context(hits: Sequence[Hit]) -> str:
    """Retrieved chunks as text for the system prompt, each with its reference."""
    return "\n\n".join(
        f"[{h.chunk.ref}] {h.chunk.document.title} > {h.chunk.section}\n{h.chunk.text}" for h in hits
    )


def main(argv: Sequence[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Busca en la base de conocimiento del agente.")
    parser.add_argument("question")
    parser.add_argument("-k", type=int, default=TOP_K)
    parser.add_argument("--prompt", action="store_true", help="enseña el system prompt completo")
    args = parser.parse_args(argv)
    if args.prompt:
        from app.agent.context import prepare_turn

        turn = prepare_turn(args.question, k=args.k)
        print(turn.fixed_reply or turn.system_prompt)
        return
    hits = get_knowledge_base().search(args.question, k=args.k)
    for hit in hits:
        print(f"{hit.score:6.2f}  {hit.chunk.ref}")
    if not hits:
        print("(sin fragmentos relevantes)")


if __name__ == "__main__":
    main()
