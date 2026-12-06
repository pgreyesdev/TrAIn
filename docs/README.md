# Documentación

| Archivo | Contenido |
| --- | --- |
| `planificacion_TrAIn.pdf` | Lista de tareas T01 a T27, recursos y cronograma (T01) |
| `acta_constitucion_TrAIn.txt` | Acta de constitución, en el formato del wiki de Moodle (actividad 6) |
| `cronograma.md` | Cronograma en Mermaid, visible en GitHub |
| `api.md` | Contrato de la API app ↔ backend (T03) |
| `openapi.json` | OpenAPI del contrato, generado con `python -m app.mock --export` |
| `contexto_TrAIn.md` | Resumen del proyecto, decisiones fijadas, estado y pendientes |
| `T07_ajustes_simulador_y_dataset.md` | T07: cambios del simulador y su motivo, dataset de 10.000 usuarios, métricas y pruebas de `train_datos` |
| `T08_postgres_docker_bd_demo.md` | T08: PostgreSQL en Docker, BD de demo de 200 usuarios y regla de carga de los datos sintéticos |
| `evaluacion_motor.md` | T12: métricas del Motor de IA frente a las líneas base |
| `T19_base_conocimiento_agente.md` | T19: base de conocimiento del agente, fuentes, recuperación (RAG) y reglas de seguridad |
| `T20_agente_llm.md` | T20: capa LLM intercambiable, herramientas del agente y `POST /chat` |
| `T24_evaluacion_agente.md` | T24: evaluación del agente con 30 preguntas, revisión a mano y comparativa Claude / OpenAI |
| `despliegue_fly.md` | Despliegue del backend en Fly.io activo 24 h, con PostgreSQL en Supabase o Neon y secretos de Fly |

Si cambia una decisión, una fecha o un criterio, actualiza `contexto_TrAIn.md`, `CLAUDE.md`, el acta del wiki y el tablero.
