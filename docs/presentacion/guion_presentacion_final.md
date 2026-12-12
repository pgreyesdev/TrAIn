# TrAIn: guion de la presentación final (~15 minutos)

16 diapositivas en tres bloques, con unas 1.900 palabras habladas y margen para la demo. Los tiempos son orientativos.

| Bloque | Diapositivas | Quién | Tiempo |
| --- | --- | --- | --- |
| 1. Problema, solución y datos | 1 – 4 | Sergio | 0:00 – 3:00 |
| 2. Arquitectura y parte inteligente: modelos, variables y RAG | 5 – 11 | Pablo | 3:00 – 10:00 |
| 3. Demo de la app y cierre | 12 – 16 | Adrián | 10:00 – 15:00 |

Las diapositivas tienen poco texto a propósito: lo que no está en pantalla está aquí. El pie de cada diapositiva dice a qué bloque pertenece.

**Antes de empezar:** tener la app abierta en el móvil o el emulador con un usuario de demo, con el check-in de hoy sin responder.

---

## 1. Portada (0:00 – 0:20) · Sergio

"Buenos días. Somos Sergio, Pablo y Adrián, y os presentamos TrAIn, un entrenador personal de gimnasio con inteligencia artificial para Android."

## 2. El problema (0:20 – 1:05) · Sergio

"Quien entrena en un gimnasio se hace cada día tres preguntas. ¿Cuánto peso pongo hoy: subo 2,5 kilos o repito? ¿Entreno fuerte, suave o descanso? Y, cuando una app o un entrenador te dice algo, ¿por qué?

Si subes demasiado, te lesionas; si no subes nunca, te estancas. Y la fatiga se acumula de formas difíciles de ver: dormir mal, un partido el día anterior, varias semanas cargadas. Las apps de gimnasio registran lo que haces, pero no deciden. Un entrenador personal decide y te lo explica, pero cuesta dinero y no está contigo cada día."

## 3. La solución (1:05 – 2:00) · Sergio

"TrAIn tiene dos partes inteligentes. A la izquierda, el Motor de IA: tres modelos de aprendizaje automático que deciden la carga de cada ejercicio, el estado del día y la fatiga. A la derecha, el agente: un modelo de lenguaje que consulta tus datos y una base de conocimiento propia para explicarte las recomendaciones, sin dar nunca consejo médico.

Abajo, el ciclo de cada día: respondes un check-in de treinta segundos, ves la recomendación, entrenas y registras tus series, y eso alimenta la recomendación de mañana."

## 4. Datos (2:00 – 3:00) · Sergio

"Para entrenar los modelos necesitábamos datos, y no hay datos públicos con series, esfuerzo y cuestionarios diarios. Así que construimos un simulador de atletas. Cada usuario simulado tiene su perfil: nivel, objetivo, rutina, cómo duerme o cuánto falta. El simulador avanza día a día con el modelo fitness-fatiga de la ciencia del deporte, y produce dos cosas: lo mismo que registraría la app, y las etiquetas que deben aprender los modelos, es decir, la carga, el estado y la fatiga correctos.

Generamos 10.000 usuarios durante un año: 1,6 millones de sesiones y 32 millones de series, con 42 ejercicios. Una advertencia importante: las métricas miden cuánto aprende el modelo las reglas del simulador, no su eficacia con personas reales.

Y ahora Pablo os cuenta cómo está construido por dentro."

## 5. Arquitectura (3:00 – 3:40) · Pablo

"La app Android, en Kotlin, habla por HTTP con un backend en Python con FastAPI. El backend guarda los datos en PostgreSQL, ejecuta los modelos del Motor y gestiona el agente. Los modelos se entrenan una sola vez, fuera de línea, con los datos del simulador.

Tres decisiones: la clave del modelo de lenguaje solo vive en el backend, nunca en la app; el backend calcula las variables con las mismas funciones con las que se entrenó, así el modelo ve en producción lo mismo que al aprender; y está desplegado en Fly.io, así que la app funciona fuera del emulador."

## 6. Modelos y variables (3:40 – 5:00) · Pablo

"El Motor tiene tres modelos, a la derecha. Uno de regresión que predice cuántos kilos subir o bajar en cada ejercicio respecto a la última sesión: es un único modelo para todos los ejercicios, con el patrón de movimiento como variable. Uno de clasificación para el estado del día: entrenar, suave o descansar, con las clases equilibradas. Y otro de regresión para la fatiga de 0 a 100.

A la izquierda, las variables, en seis grupos. La última sesión de ese ejercicio: carga, repeticiones, RPE, 1RM estimado y su tendencia. Lo que pide la rutina. La carga reciente: la de los últimos 7 y 28 días, su cociente, los días de descanso y las sesiones seguidas. Una fatiga estimada, porque la app no la mide: sumamos las series ponderadas por su esfuerzo y las hacemos decaer exponencialmente día a día, también por músculo. El check-in de hoy. Y el perfil y el ejercicio.

Regla clave: solo usamos datos hasta ayer más el check-in de hoy, para no hacer trampa. Probamos Random Forest y HistGradientBoosting, y ganó HistGradientBoosting en los tres. Y por encima del modelo hay una regla de seguridad: ninguna carga sube más de un 5 %."

## 7. Resultados (5:00 – 6:00) · Pablo

"Evaluamos siempre sobre usuarios que el modelo nunca ha visto, y comparamos con una línea base sencilla. La barra verde es nuestro modelo y la línea discontinua, el objetivo.

En la carga, repetir el peso anterior se equivoca 1,82 kilos; la fórmula clásica del 1RM, 1,12; nuestro modelo, 0,74, un 59 % mejor. En el estado del día, decir siempre la clase más frecuente da un F1 de 0,27; el modelo llega a 0,72, y a 0,79 cuando el usuario responde el check-in. En la fatiga, el error baja de 10 puntos a 3,3. Y cada predicción tarda milisegundos."

## 8. El Motor en la app (6:00 – 6:45) · Pablo

"Todo esto se ve en la app. Uno: el estado del día sale del clasificador con la probabilidad de cada clase. Dos: la fatiga es la predicción de la regresión. Tres: «Why this plan?» explica qué datos ha mirado la IA. Cuatro: cada carga lleva su motivo, por ejemplo «la última vez 80 kilos te resultaron fáciles, así que sube 2,5». Cinco: cuando actúa la regla de seguridad, se ve. Y seis: «How does the AI decide?» enseña los modelos y sus métricas dentro de la propia app."

## 9. El agente (6:45 – 7:35) · Pablo

"La segunda parte inteligente es el agente. Cada mensaje pasa por cuatro pasos. Primero, un filtro de seguridad: ante una urgencia, como dolor en el pecho, responde con un texto fijo que remite al 112, sin pasar por el modelo de lenguaje. Segundo, el RAG, que os explico ahora. Tercero, el modelo de lenguaje, que puede llamar a tres herramientas: la recomendación de hoy, el historial y el progreso. Y cuarto, una revisión: si se hablaba de dolor, la respuesta siempre deriva a un profesional.

Un detalle de seguridad: las herramientas no reciben el usuario, siempre usan el de la petición, así que el modelo no puede leer datos de otra persona."

## 10. RAG en detalle (7:35 – 9:15) · Pablo

"RAG significa generación aumentada por recuperación: antes de responder, buscamos en nuestros propios documentos y se los damos al modelo. Así responde con información revisada por nosotros, y no con lo que recuerde.

Arriba, lo que hacemos una vez. Escribimos seis documentos sobre progresión, descanso, técnica, dolor, nutrición y cómo funciona TrAIn, cada uno con sus fuentes. Los partimos en 39 fragmentos, uno por sección, y cada fragmento lleva palabras clave en español y en inglés, porque la app está en inglés y los documentos en español. Con eso construimos un índice BM25: quitamos tildes y palabras vacías y reducimos cada palabra a su raíz.

Abajo, lo que pasa con cada pregunta. «Why are you raising my bench press?» se queda en tres raíces: rais, bench, pres. BM25 puntúa los fragmentos según cuántas de esas palabras contienen y lo raras que son, y nos quedamos con los tres mejores que superan un mínimo: aquí, la técnica del press banca y cómo se calcula la carga sugerida. Esos fragmentos entran en el prompt con su referencia, el modelo responde, y la app enseña qué documento ha usado.

¿Por qué BM25 y no embeddings? Porque es determinista, no necesita red ni claves, tarda menos de un milisegundo y se puede probar: en 46 preguntas de prueba la sección correcta está siempre entre las tres primeras, y las preguntas fuera de tema no recuperan nada."

## 11. El agente en la app (9:15 – 10:00) · Pablo

"Y así se ve. Debajo de cada respuesta, qué herramientas ha usado el agente y qué documento ha consultado. Si le dices que te duele la rodilla, no diagnostica: propone alternativas, deriva a un profesional y marca la regla de seguridad. Y una pantalla explica sus herramientas, sus documentos y sus reglas.

Adrián os lo enseña funcionando."

## 12. Demo (10:00 – 12:40) · Adrián

En directo con un usuario de demo. Si algo falla, usar las capturas de la diapositiva.

1. **Check-in:** "He dormido normal, tengo los músculos cargados y poca energía." Responder las cinco preguntas.
2. **Hoy:** "Con eso, el Motor me dice si entreno, con qué probabilidad, mi fatiga y la carga de cada ejercicio con su motivo." Abrir **Why this plan?**; bajar hasta una carga limitada por la regla de seguridad ("capped").
3. **Registrar** (breve): la carga sugerida ya aparece; apuntar una serie con carga, repeticiones y RPE.
4. **Progreso:** "La evolución de mi fuerza estimada en press banca."
5. **Chat:** pulsar **Ask the AI Coach why** o preguntar "Why are you raising my bench press?"; leer la respuesta, que cita las sesiones reales, y señalar las etiquetas de herramientas y del documento. Si da tiempo, "My knee hurts, what should I do?" para enseñar la derivación.

## 13. Rutina a medida (12:40 – 13:10) · Adrián

"Cada usuario elige su rutina al darse de alta, con los días por semana y la división, y luego puede editarla entera. Como el modelo de cargas usa el patrón de movimiento como variable, sigue recomendando aunque cambies los ejercicios."

## 14. Más allá del mínimo (13:10 – 13:40) · Adrián

"Además: inicio de sesión con correo o Google, una tarjeta de hidratación y macros calculada con reglas, la interfaz en inglés, el backend desplegado y 267 pruebas automáticas en cada cambio."

## 15. Conclusiones (13:40 – 14:40) · Adrián

"En resumen: tres modelos que superan sus objetivos sobre usuarios no vistos, un agente que responde con tus datos y con nuestros documentos, y una app que enseña y explica lo que decide la IA.

La limitación principal es honesta: los datos son sintéticos, así que el siguiente paso sería validar el sistema con usuarios reales. También queda mejorar la clase «suave», la más difícil de distinguir."

## 16. Gracias (14:40 – 15:00) · Adrián

"El código está en el repositorio público que veis en pantalla. Muchas gracias; quedamos a vuestra disposición para las preguntas."

---

## Posibles preguntas

- **¿Por qué datos sintéticos?** No hay datasets públicos con series, RPE y cuestionarios diarios por usuario. El simulador nos da etiquetas (la carga y el estado "correctos") que con datos reales no existirían.
- **¿Las métricas valen para el mundo real?** No directamente: miden cuánto aprende el modelo las reglas del simulador. La arquitectura sí vale; con datos reales habría que reentrenar y volver a evaluar.
- **¿Qué costó más en los modelos?** El estado del día se quedaba en 0,61 de F1; al añadir la fatiga estimada con decaimiento exponencial y las medias de cuestionarios anteriores subió a 0,72. El primer Random Forest ocupaba 530 MB; ahora cada modelo ocupa menos de 1,5 MB.
- **¿Por qué la clase «suave» es la más difícil?** Es una franja estrecha entre entrenar y descansar (F1 por clase 0,88 · 0,56 · 0,72). Cuando falla, casi siempre dice «entrenar», el error menos grave.
- **¿Por qué no usar solo el LLM para recomendar cargas?** Un modelo entrenado es rápido, barato, reproducible y medible frente a una línea base. El LLM explica; no decide las cargas.
- **¿Por qué BM25 y no embeddings?** Con 39 fragmentos escritos por nosotros, BM25 con palabras clave acierta en todas las preguntas de prueba, es determinista, funciona sin red ni claves y es fácil de probar. Con miles de documentos o preguntas muy libres, los embeddings serían el siguiente paso.
- **¿Cómo evitáis que el agente invente datos?** Las cifras salen de las herramientas, el system prompt pide no inventar y las respuestas se comprueban con la evaluación de 30 preguntas.
- **¿Qué pasa si alguien pide datos de otro usuario?** Las herramientas no tienen argumento de usuario: siempre usan el de la petición.
- **¿Cómo usasteis la IA para programar?** Claude Code y GitHub Copilot, siempre con pull requests, pruebas y revisión del equipo. Lección: la IA escribe rápido, pero los errores aparecen al integrar, así que cada cambio lleva pruebas del flujo completo.
