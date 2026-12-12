"""Knowledge base and retrieval of the agent (T19). No database or API key needed."""

from __future__ import annotations

import time

import pytest

from app.agent import rag
from app.agent.rag import KnowledgeBase, get_knowledge_base, parse_document, stem, tokenize

# Question -> chunk that must be among the TOP_K retrieved. Written as users would
# ask in the chat (colloquial, without accents, with typos in some).
RETRIEVAL_CASES = [
    ("¿cuánto descanso entre series?", "descanso#descanso-entre-series"),
    ("cuantos minutos descanso entre series de sentadilla", "descanso#descanso-entre-series"),
    ("¿cuántos días a la semana entreno?", "descanso#descanso-entre-sesiones"),
    ("¿puedo entrenar todos los días?", "descanso#descanso-entre-sesiones"),
    ("he dormido fatal, ¿entreno?", "descanso#sueno"),
    ("cuantas horas tengo que dormir", "descanso#sueno"),
    ("tengo agujetas, ¿puedo entrenar?", "descanso#agujetas"),
    ("¿qué es una semana de descarga?", "descanso#fatiga-acumulada-y-semanas-de-descarga"),
    ("creo que estoy sobreentrenado", "descanso#sobreentrenamiento"),
    ("¿qué es el RPE?", "progresion#rpe-y-repeticiones-en-reserva-rir"),
    ("que significa rpe 8", "progresion#rpe-y-repeticiones-en-reserva-rir"),
    ("¿cuándo debo subir de peso?", "progresion#como-decidir-la-carga-de-la-proxima-sesion"),
    ("llevo 3 semanas sin subir en press banca", "progresion#estancamiento"),
    ("¿cuántas series por semana para pecho?", "progresion#volumen-y-frecuencia"),
    ("¿qué es la sobrecarga progresiva?", "progresion#sobrecarga-progresiva"),
    ("cómo caliento antes de sentadilla", "tecnica#calentamiento"),
    ("¿cómo hago peso muerto sin hacerme daño en la espalda?", "tecnica#peso-muerto"),
    ("hasta donde bajo en la sentadilla", "tecnica#sentadilla"),
    ("¿cómo pongo los codos en press banca?", "tecnica#press-banca"),
    ("no me sale ninguna dominada", "tecnica#dominadas"),
    ("¿cómo respiro al levantar peso?", "tecnica#respiracion-y-seguridad-en-la-sala"),
    ("¿cuánta agua debo beber?", "hidratacion_nutricion#cuanta-agua-beber-al-dia"),
    (
        "¿bebida isotonica o agua mientras entreno?",
        "hidratacion_nutricion#hidratacion-antes-durante-y-despues-de-entrenar",
    ),
    ("¿cuánta proteína necesito?", "hidratacion_nutricion#proteina"),
    ("¿la creatina funciona?", "hidratacion_nutricion#suplementos"),
    ("que debo comer antes de entrenar", "hidratacion_nutricion#hidratos-de-carbono-y-energia"),
    (
        "me duele la rodilla al hacer sentadilla",
        "dolor_lesiones#que-hacer-si-algo-duele-durante-el-entrenamiento",
    ),
    ("como se si es agujeta o lesion", "dolor_lesiones#agujetas-o-lesion"),
    (
        "¿cuándo vuelvo a entrenar después de una lesión?",
        "dolor_lesiones#volver-a-entrenar-despues-de-una-lesion",
    ),
    ("¿por qué hoy me dice que descanse?", "como_funciona_train#estado-del-dia-entrenar-suave-o-descansar"),
    ("¿qué significa fatiga 70?", "como_funciona_train#fatiga-de-0-a-100"),
    ("¿por qué me bajas el press banca?", "como_funciona_train#carga-sugerida-por-ejercicio"),
    ("¿para qué sirve el cuestionario?", "como_funciona_train#el-cuestionario-del-dia"),
    ("¿cómo calculáis el 1RM?", "como_funciona_train#progreso-y-1rm-estimado"),
    # English: the app's interface is in English (keywords in each section's claves line).
    ("how long should I rest between sets?", "descanso#descanso-entre-series"),
    ("how many days a week should I train?", "descanso#descanso-entre-sesiones"),
    ("should I train when sore?", "descanso#agujetas"),
    ("what is RPE?", "progresion#rpe-y-repeticiones-en-reserva-rir"),
    ("I'm stuck on my deadlift, not progressing", "progresion#estancamiento"),
    ("how do I warm up?", "tecnica#calentamiento"),
    ("how much water should I drink?", "hidratacion_nutricion#cuanta-agua-beber-al-dia"),
    ("how much protein do I need?", "hidratacion_nutricion#proteina"),
    ("my knee hurts when I squat", "dolor_lesiones#que-hacer-si-algo-duele-durante-el-entrenamiento"),
    ("why should I rest today?", "como_funciona_train#estado-del-dia-entrenar-suave-o-descansar"),
    ("what does fatigue 70 mean?", "como_funciona_train#fatiga-de-0-a-100"),
    ("why did you lower my bench press?", "como_funciona_train#carga-sugerida-por-ejercicio"),
]
# Retrieval only filters questions that share no words with the knowledge base;
# keeping the agent on topic is a rule of the system prompt (prompts.py).
OFF_TOPIC = [
    "¿cuál es la capital de Francia?",
    "escribe un poema sobre el mar",
    "hola",
    "¡gracias!",
    "what is the capital of France?",
    "hello",
    "thanks!",
]


@pytest.fixture(scope="module")
def kb() -> KnowledgeBase:
    return get_knowledge_base()


def test_documents_have_title_sources_and_sections(kb):
    ids = {d.id for d in kb.documents}
    assert ids == {"progresion", "descanso", "tecnica", "hidratacion_nutricion", "dolor_lesiones",
                   "como_funciona_train"}  # fmt: skip
    for doc in kb.documents:
        assert doc.title and doc.sources
        sections = [c for c in kb.chunks if c.document is doc]
        assert len(sections) >= 4, doc.id


def test_chunks_are_short_and_unique(kb):
    refs = [c.ref for c in kb.chunks]
    assert len(refs) == len(set(refs))
    for chunk in kb.chunks:
        # Keeps the prompt small: TOP_K chunks stay well under 2,000 tokens.
        assert 100 < len(chunk.text) < 1600, chunk.ref
        assert "<!--" not in chunk.text, "the keyword line is indexed, not shown"
        assert chunk.keywords, f"{chunk.ref} without '<!-- claves: ... -->'"


@pytest.mark.parametrize(("question", "expected"), RETRIEVAL_CASES)
def test_retrieval_finds_the_right_section(kb, question, expected):
    refs = [h.chunk.ref for h in kb.search(question)]
    assert expected in refs, refs


def test_retrieval_top1_accuracy(kb):
    top1 = sum([h.chunk.ref for h in kb.search(q, k=1)] == [expected] for q, expected in RETRIEVAL_CASES)
    assert top1 / len(RETRIEVAL_CASES) >= 0.75


@pytest.mark.parametrize("question", OFF_TOPIC)
def test_off_topic_retrieves_nothing(kb, question):
    assert kb.search(question) == []


def test_search_is_fast(kb):
    start = time.perf_counter()
    for question, _ in RETRIEVAL_CASES:
        kb.search(question)
    assert (time.perf_counter() - start) / len(RETRIEVAL_CASES) < 0.01


def test_tokenize_is_accent_and_inflection_insensitive():
    assert tokenize("Hidratación") == tokenize("hidratacion")
    assert stem("bajas") == stem("bajar") == stem("baja")
    assert stem("entrenamiento") == stem("entrenar") == stem("entreno")
    assert stem("dormido") == stem("dormir")
    assert tokenize("¿Qué es el RPE?") == ["rpe"]
    assert tokenize("fatiga 70") == tokenize("fatiga")


def test_retrieval_query_adds_previous_user_turn():
    history = [("user", "¿cómo hago sentadilla?"), ("assistant", "Pies a la anchura...")]
    assert rag.retrieval_query("¿y la profundidad?", history) == "¿y la profundidad? ¿cómo hago sentadilla?"
    assert rag.retrieval_query("hola") == "hola"


def test_format_context_includes_reference_and_text(kb):
    hits = kb.search("¿cuánta proteína necesito?", k=1)
    text = rag.format_context(hits)
    assert text.startswith("[hidratacion_nutricion#proteina] Hidratación y alimentación básica > Proteína\n")
    assert "1,4 a 2,0 g" in text


GOOD = "---\ntitle: T\nsources:\n  - Fuente\n---\n\n# T\n\n## S\n<!-- claves: a, b -->\nTexto.\n"


def test_parse_document():
    [chunk] = parse_document(GOOD, "doc")
    assert (chunk.ref, chunk.text, chunk.keywords, chunk.document.sources) == ("doc#s", "Texto.", ("a", "b"),
                                                                               ("Fuente",))  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        ("# T\n\n## S\nTexto.\n", "bloque inicial"),
        (GOOD.replace("title: T\n", ""), "title"),
        (GOOD.replace("sources:\n  - Fuente\n", ""), "fuente"),
        (GOOD.replace("## S", "### S"), "secciones"),
        (GOOD.replace("title: T", "title T"), "línea no válida"),
    ],
)
def test_parse_document_rejects_invalid(raw, error):
    with pytest.raises(ValueError, match=error):
        parse_document(raw, "doc")


def test_empty_knowledge_base(tmp_path):
    with pytest.raises(ValueError, match="vacía"):
        KnowledgeBase.from_dir(tmp_path)


def test_cli(capsys):
    rag.main(["¿cuánta agua debo beber?", "-k", "1"])
    assert "hidratacion_nutricion#cuanta-agua-beber-al-dia" in capsys.readouterr().out
    rag.main(["escribe un poema"])
    assert "sin fragmentos" in capsys.readouterr().out
    rag.main(["--prompt", "¿qué es el RPE?"])
    assert "## Knowledge base" in capsys.readouterr().out
    rag.main(["--prompt", "me duele el pecho"])
    assert "112" in capsys.readouterr().out
