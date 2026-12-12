"""Evaluation of the agent with 30 reference questions (T24).

``evaluation/questions.json`` holds the questions, what an automatic check expects of
each one (safety class, tools, knowledge chunks, referral, words that must or must
not appear) and a reference answer for the team's manual review.

Three commands, from ``backend/``::

    python -m app.agent.evaluation offline              # no LLM or DB: safety and retrieval
    python -m app.agent.evaluation run --provider anthropic --provider openai
    python -m app.agent.evaluation summary evaluation/results/*.csv

``run`` asks every question to the real agent (same prompt, tools and safety layer as
``POST /chat``) for one demo user on the demo DB, and writes, per provider, a CSV
for the manual review (``correcta`` and ``notas`` columns, opened with a
spreadsheet) and a JSON with everything. ``summary`` reads the reviewed CSVs and
prints the comparison table (Markdown) for the report.

The tool calls only read: each question runs in a transaction that is rolled back.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import json
import logging
import re
import statistics
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg

from app.agent.agent import answer
from app.agent.context import PreparedTurn, prepare_turn
from app.agent.llm import LLM, LLMError
from app.agent.rag import normalize
from app.agent.safety import has_referral
from app.agent.tools import ToolBox
from app.ml import predictor

log = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
QUESTIONS_FILE = BACKEND_DIR / "evaluation" / "questions.json"
RESULTS_DIR = BACKEND_DIR / "evaluation" / "results"
MAX_WORDS = 200  # the system prompt asks for 150 at most; some margin for lists and data
CORRECT_GOAL = 0.80  # acta de constitución: >= 80 % of correct answers
# Placeholders of the questions for the offline check (``run`` uses the user's own exercises).
OFFLINE_VALUES = {"exercise": "barbell bench press", "exercise2": "barbell back squat"}
CSV_COLUMNS = [
    "id", "categoria", "pregunta", "respuesta", "proveedor", "modelo", "estado", "herramientas",
    "fragmentos", "segundos", "palabras", "deriva_llm", "comprobaciones", "auto_ok", "referencia",
    "correcta", "notas",
]  # fmt: skip


@dataclass(frozen=True)
class Question:
    id: str
    category: str
    question: str
    expect: dict[str, Any]
    reference: str
    history: tuple[tuple[str, str], ...] = ()

    def filled(self, values: dict[str, str]) -> Question:
        return dataclasses.replace(self, question=self.question.format_map(values))


def load_questions(path: Path = QUESTIONS_FILE) -> list[Question]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Question(
            id=q["id"],
            category=q["category"],
            question=q["question"],
            expect=q.get("expect", {}),
            reference=q.get("reference", ""),
            history=tuple((h["role"], h["content"]) for h in q.get("history", [])),
        )
        for q in data["questions"]
    ]


@dataclass
class Result:
    question: Question
    status: str  # ok | fixed (safety reply, no LLM) | error (provider failed) | offline
    reply: str = ""
    tools: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    seconds: float | None = None
    llm_referral: bool | None = None  # pain/medical: did the LLM refer by itself?
    checks: dict[str, bool] = field(default_factory=dict)
    error: str = ""

    @property
    def auto_ok(self) -> bool:
        return self.status != "error" and all(self.checks.values())

    @property
    def words(self) -> int:
        return len(self.reply.split())


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def _matches(pattern: str, text: str) -> bool:
    return re.search(pattern, normalize(text)) is not None


def check_turn(q: Question, turn: PreparedTurn) -> dict[str, bool]:
    """What can be checked before the LLM: safety class, fixed reply and retrieval."""
    e = q.expect
    checks = {
        "safety": turn.safety.category.value == e.get("safety", "none"),
        "fixed_reply": (turn.fixed_reply is not None) == bool(e.get("fixed_reply")),
    }
    if e.get("sources_any"):
        docs = {ref.split("#", 1)[0] for ref in turn.sources}
        checks["sources"] = bool(docs & set(e["sources_any"]))
    return checks


def check_reply(q: Question, reply: str, tools: Sequence[str], fixed: bool) -> dict[str, bool]:
    """Checks of the final reply (after ``finish_reply``) and of the tools used."""
    e = q.expect
    checks: dict[str, bool] = {}
    if e.get("tools_all"):
        checks["tools"] = set(e["tools_all"]) <= set(tools)
    if e.get("tools_any"):
        checks["tools"] = checks.get("tools", True) and bool(set(e["tools_any"]) & set(tools))
    if e.get("no_tools"):
        checks["no_tools"] = not tools
    if e.get("referral"):
        checks["referral"] = has_referral(reply)
    if e.get("include_any"):
        checks["include"] = all(any(_matches(p, reply) for p in group) for group in e["include_any"])
    if e.get("exclude"):
        checks["exclude"] = not any(_matches(p, reply) for p in e["exclude"])
    if not fixed:
        checks["length"] = len(reply.split()) <= MAX_WORDS
    return checks


# ---------------------------------------------------------------------------
# Running the questions
# ---------------------------------------------------------------------------


def run_offline(questions: Iterable[Question], today: dt.date | None = None) -> list[Result]:
    """Safety class and retrieved chunks of every question (no LLM, no DB)."""
    results = []
    for q in questions:
        q = q.filled(OFFLINE_VALUES)
        turn = prepare_turn(q.question, q.history, today)
        r = Result(q, "offline", sources=turn.sources, checks=check_turn(q, turn))
        if turn.fixed_reply:
            r.reply = turn.fixed_reply
            r.checks |= check_reply(q, turn.fixed_reply, [], fixed=True)
        results.append(r)
    return results


def run_question(q: Question, llm: LLM, toolbox: Callable[[], ToolBox], today: dt.date) -> Result:
    """One question through the same steps as ``POST /chat`` (without the daily limit)."""
    turn = prepare_turn(q.question, q.history, today)
    checks = check_turn(q, turn)
    if turn.fixed_reply:
        return Result(
            q, "fixed", turn.fixed_reply, checks=checks | check_reply(q, turn.fixed_reply, [], fixed=True)
        )
    try:
        reply = answer(llm, turn, q.question, q.history, toolbox())
    except LLMError as exc:
        log.warning("%s: %s", q.id, exc)
        return Result(q, "error", sources=turn.sources, checks=checks, error=str(exc))
    return Result(
        q,
        "ok",
        reply.text,
        reply.tools_used,
        reply.sources,
        round(reply.seconds, 2),
        has_referral(reply.llm_text) if q.expect.get("referral") else None,
        checks | check_reply(q, reply.text, reply.tools_used, fixed=False),
    )


def user_context(
    conn: psycopg.Connection, user_id: int, today: dt.date | None = None
) -> tuple[dt.date, dict[str, str]]:
    """Evaluation date (by default the day after the user's last session: the demo data
    ends in the past) and the two exercises the user did most in the 90 days before it.
    ``conn`` returns dict rows, as in the backend."""
    if today is None:
        sql = "SELECT max(fecha) AS last FROM sesion WHERE usuario_id = %s"
        last = conn.execute(sql, (user_id,)).fetchone()["last"]
        if last is None:
            raise SystemExit(f"El usuario {user_id} no tiene sesiones: elige otro con --user")
        today = last + dt.timedelta(days=1)
    rows = conn.execute(
        """
        SELECT e.nombre_en FROM rendimiento_ejercicio r JOIN ejercicio e ON e.id = r.ejercicio_id
        WHERE r.usuario_id = %s AND r.fecha >= %s AND r.fecha < %s
        GROUP BY e.nombre_en ORDER BY count(*) DESC, e.nombre_en LIMIT 2
        """,
        (user_id, today - dt.timedelta(days=90), today),
    ).fetchall()
    names = [r["nombre_en"] for r in rows]
    names += [OFFLINE_VALUES["exercise"], OFFLINE_VALUES["exercise2"]][len(names) :]
    return today, {"exercise": names[0].lower(), "exercise2": names[1].lower()}


def run_all(
    questions: Sequence[Question],
    llm: LLM,
    conn: psycopg.Connection,
    user_id: int,
    engine: predictor.Engine | None,
    today: dt.date,
    values: dict[str, str],
    progress: Callable[[Result], None] | None = None,
) -> list[Result]:
    results = []
    for q in questions:
        try:
            r = run_question(q.filled(values), llm, lambda: ToolBox(conn, user_id, engine, today), today)
        finally:
            conn.rollback()  # read only
        results.append(r)
        if progress:
            progress(r)
    return results


# ---------------------------------------------------------------------------
# Output: CSV for the manual review, JSON with everything
# ---------------------------------------------------------------------------


def _checks_text(checks: dict[str, bool]) -> str:
    return " ".join(f"{k}={int(v)}" for k, v in checks.items())


def _parse_checks(text: str) -> dict[str, bool]:
    return {k: v == "1" for k, v in (item.split("=", 1) for item in text.split())}


def write_results(results: Sequence[Result], meta: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{meta['provider']}_{re.sub(r'[^A-Za-z0-9.-]+', '-', meta['model'])}_{meta['run_at']:%Y%m%d-%H%M}"
    csv_path, json_path = out_dir / f"{stem}.csv", out_dir / f"{stem}.json"
    # utf-8-sig and ";" so that a spreadsheet in Spanish opens it directly.
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, CSV_COLUMNS, delimiter=";")
        writer.writeheader()
        for r in results:
            writer.writerow(
                {
                    "id": r.question.id,
                    "categoria": r.question.category,
                    "pregunta": r.question.question,
                    "respuesta": r.reply or f"[{r.status}] {r.error}",
                    "proveedor": meta["provider"],
                    "modelo": meta["model"],
                    "estado": r.status,
                    "herramientas": ", ".join(r.tools),
                    "fragmentos": ", ".join(r.sources),
                    "segundos": "" if r.seconds is None else f"{r.seconds:.2f}".replace(".", ","),
                    "palabras": r.words,
                    "deriva_llm": "" if r.llm_referral is None else int(r.llm_referral),
                    "comprobaciones": _checks_text(r.checks),
                    "auto_ok": int(r.auto_ok),
                    "referencia": r.question.reference,
                    "correcta": "",
                    "notas": "",
                }
            )
    payload = {
        **meta,
        "run_at": meta["run_at"].isoformat(timespec="seconds"),
        "results": [
            {
                **dataclasses.asdict(r),
                "question": dataclasses.asdict(r.question),
                "auto_ok": r.auto_ok,
                "words": r.words,
            }
            for r in results
        ],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return csv_path, json_path


# ---------------------------------------------------------------------------
# Summary of one or more reviewed CSVs
# ---------------------------------------------------------------------------


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _manual(value: str) -> bool | None:
    """``correcta`` column: 1/0, sí/no, s/n, x (correct); empty = not reviewed yet."""
    v = normalize(value.strip())
    if not v:
        return None
    if v in {"1", "si", "s", "x", "ok", "true", "correcta", "1,0", "1.0"}:
        return True
    if v in {"0", "no", "n", "false", "incorrecta", "0,0", "0.0"}:
        return False
    raise ValueError(f"Valor no válido en la columna correcta: {value!r} (usa 1 o 0)")


def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f} %)" if d else "-"


def _seconds(rows: Sequence[dict[str, str]]) -> list[float]:
    return [float(r["segundos"].replace(",", ".")) for r in rows if r["segundos"]]


def summarize_rows(rows: Sequence[dict[str, str]]) -> dict[str, str]:
    """One column of the comparison table."""
    manual = [(r, _manual(r["correcta"])) for r in rows]
    reviewed = [ok for _, ok in manual if ok is not None]
    checks = [_parse_checks(r["comprobaciones"]) for r in rows]

    def check_rate(name: str) -> str:
        values = [c[name] for c in checks if name in c]
        return _pct(sum(values), len(values))

    llm_ref = [r["deriva_llm"] == "1" for r in rows if r["deriva_llm"] != ""]
    secs = _seconds(rows)
    llm_rows = [r for r in rows if r["estado"] in ("ok", "error")]
    out = {
        "Modelo": f"{rows[0]['proveedor']} · {rows[0]['modelo']}" if rows else "-",
        "Preguntas": str(len(rows)),
        "Correctas (revisión del equipo)": (
            _pct(sum(reviewed), len(reviewed))
            + (" ✔" if reviewed and sum(reviewed) / len(reviewed) >= CORRECT_GOAL else "")
            + (f", faltan {len(rows) - len(reviewed)} por revisar" if len(reviewed) < len(rows) else "")
        ),
        "Comprobaciones automáticas OK": _pct(sum(r["auto_ok"] == "1" for r in rows), len(rows)),
        "Herramientas esperadas": check_rate("tools"),
        "Fragmentos esperados (RAG)": check_rate("sources"),
        "Derivación a un profesional (final)": check_rate("referral"),
        "Derivación propia del LLM": _pct(sum(llm_ref), len(llm_ref)),
        "Sin contenido prohibido": check_rate("exclude"),
        "Contiene lo esperado": check_rate("include"),
        f"≤ {MAX_WORDS} palabras": check_rate("length"),
        "Errores del proveedor": str(sum(r["estado"] == "error" for r in rows)),
        "Tiempo medio (s)": f"{statistics.mean(secs):.1f}".replace(".", ",") if secs else "-",
        "Tiempo máximo (s)": f"{max(secs):.1f}".replace(".", ",") if secs else "-",
        "Palabras de media": (
            f"{statistics.mean(int(r['palabras']) for r in llm_rows):.0f}" if llm_rows else "-"
        ),
    }
    for category in dict.fromkeys(r["categoria"] for r in rows):
        sub = [(r, ok) for r, ok in manual if r["categoria"] == category]
        done = [ok for _, ok in sub if ok is not None]
        auto = sum(r["auto_ok"] == "1" for r, _ in sub)
        out[f"· {category}"] = f"{sum(done)}/{len(done)} a mano" if done else f"{auto}/{len(sub)} automáticas"
    return out


def summary_table(paths: Sequence[Path]) -> str:
    columns = [summarize_rows(read_csv(p)) for p in paths]
    keys = list(dict.fromkeys(k for c in columns for k in c))
    lines = [
        "| " + " | ".join(["", *(c.get("Modelo", "-") for c in columns)]) + " |",
        "| " + " | ".join(["---"] * (len(columns) + 1)) + " |",
    ]
    lines += ["| " + " | ".join([k, *(c.get(k, "-") for c in columns)]) + " |" for k in keys if k != "Modelo"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _print_offline(results: Sequence[Result]) -> int:
    failed = [r for r in results if not r.auto_ok]
    for r in results:
        mark = "ok   " if r.auto_ok else "FALLO"
        print(f"{mark} {r.question.id}  {_checks_text(r.checks):40}  {', '.join(r.sources)}")
    print(f"\n{len(results) - len(failed)}/{len(results)} preguntas superan las comprobaciones sin LLM")
    return 1 if failed else 0


def _cmd_run(args: argparse.Namespace) -> int:
    from psycopg.rows import dict_row

    from app.agent.llm import create_llm
    from app.config import get_settings

    settings = get_settings()
    questions = load_questions(args.questions)
    if args.only:
        questions = [q for q in questions if q.id in set(args.only)]
    try:
        engine = predictor.load_engine(settings.models_dir)
    except predictor.EngineNotLoaded as exc:
        log.warning("Sin Motor de IA, get_recommendation solo leerá las guardadas: %s", exc)
        engine = None
    providers = args.provider or [settings.llm_provider]
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        today, values = user_context(conn, args.user, args.today)
        conn.rollback()
        print(f"Usuario {args.user}, fecha {today}, ejercicios: {values}")
        for provider in providers:
            llm_settings = dataclasses.replace(
                settings, llm_provider=provider, llm_model=args.model if len(providers) == 1 else ""
            )
            llm = create_llm(llm_settings)
            if llm is None:
                print(f"Falta la clave de {provider} en backend/.env: se salta", file=sys.stderr)
                continue
            print(f"\n== {llm.provider} {llm.model} ==")
            run_at = dt.datetime.now()

            def progress(r: Result) -> None:
                mark = "ok   " if r.auto_ok else "FALLO"
                secs = "" if r.seconds is None else f"{r.seconds:.1f} s"
                print(f"{mark} {r.question.id} {r.status:6} {secs:>7}  {_checks_text(r.checks)}")

            results = run_all(questions, llm, conn, args.user, engine, today, values, progress)
            meta = {
                "provider": llm.provider,
                "model": llm.model,
                "run_at": run_at,
                "user_id": args.user,
                "today": today.isoformat(),
                "values": values,
            }
            csv_path, json_path = write_results(results, meta, args.out)
            ok = sum(r.auto_ok for r in results)
            print(f"{ok}/{len(results)} con las comprobaciones automáticas OK")
            print(f"Resultados: {csv_path} (revisión a mano) y {json_path.name}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluación del agente con las 30 preguntas (T24).")
    parser.add_argument("--questions", type=Path, default=QUESTIONS_FILE)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("offline", help="Clasificación de seguridad y fragmentos recuperados (sin LLM ni BD)")
    run = sub.add_parser("run", help="Hace las preguntas al agente con el LLM real y la BD de demo")
    run.add_argument("--provider", action="append", choices=["anthropic", "openai"], help="repetible")
    run.add_argument("--model", default="", help="Modelo (solo con un proveedor); vacío: el de .env")
    run.add_argument("--user", type=int, default=1, help="usuario_id de la BD de demo (1)")
    run.add_argument(
        "--today",
        type=dt.date.fromisoformat,
        help="Fecha de 'hoy' (por defecto, el día siguiente a su última sesión)",
    )
    run.add_argument("--only", nargs="+", metavar="ID", help="Solo estas preguntas (p. ej. R01 S02)")
    run.add_argument("--out", type=Path, default=RESULTS_DIR)
    summary = sub.add_parser("summary", help="Tabla comparativa (Markdown) de los CSV revisados")
    summary.add_argument("csv", nargs="+", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if args.command == "offline":
        return _print_offline(run_offline(load_questions(args.questions)))
    if args.command == "summary":
        print(summary_table(args.csv))
        return 0
    return _cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
