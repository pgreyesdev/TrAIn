# TrAIn: guion de la presentación final (~15 minutos)

16 diapositivas, unas 2.000 palabras habladas, con margen para la demo. Los tiempos son orientativos. Reparto propuesto por áreas: Pablo abre, presenta el agente y la demo, y cierra; Sergio, los datos y la arquitectura; Adrián, el Motor de IA. Cambiadlo si os viene mejor.

**Antes de empezar:** rellenar la diapositiva 10 con los resultados reales de la evaluación del agente (T24) y tener la app abierta en el móvil o el emulador con un usuario de demo, con el cuestionario de hoy sin responder.

---

## 1. Portada (0:00 – 0:30) · Pablo

"Buenos días. Somos Pablo, Sergio y Adrián, y os presentamos TrAIn, un entrenador personal de gimnasio con inteligencia artificial para Android."

## 2. El problema (0:30 – 1:30) · Pablo

"Quien entrena en un gimnasio se enfrenta cada día a las mismas preguntas. ¿Subo 2,5 kilos en press banca o repito? ¿Hoy me toca entrenar fuerte o descansar? Si subes demasiado, te lesionas; si no subes nunca, te estancas. Y la fatiga se acumula de formas difíciles de ver: dormir mal, un partido de fútbol el día anterior, varias semanas cargadas.

Las apps de gimnasio registran lo que haces, pero no deciden por ti. Un entrenador personal sí, y además te explica por qué, pero cuesta dinero y no está contigo cada día.

Nuestro objetivo: una app que, con un cuestionario de treinta segundos y tu historial, te recomiende la carga de cada ejercicio, si hoy toca entrenar, ir suave o descansar, y tu nivel de fatiga, y que además te lo explique en una conversación."

## 3. La solución (1:30 – 2:15) · Pablo

"TrAIn tiene dos partes inteligentes. La primera es el Motor de IA: tres modelos de aprendizaje automático que predicen el cambio de carga, el estado del día y la fatiga. La segunda es un agente conversacional: un modelo de lenguaje que consulta tus datos con herramientas y se apoya en una base de conocimiento propia para explicarte las recomendaciones y resolver dudas, siempre sin dar consejo médico.

El flujo es un ciclo: respondes el cuestionario, ves la recomendación, entrenas, registras tus series, y eso alimenta la recomendación del día siguiente."

## 4. Arquitectura (2:15 – 3:15) · Sergio

"La arquitectura tiene cuatro piezas. La app Android, en Kotlin con Jetpack Compose, habla por HTTP con un backend en Python con FastAPI. El backend guarda los datos en PostgreSQL, ejecuta los modelos del Motor de IA y gestiona el agente.

Tres decisiones importantes. Primera: la clave de la API del modelo de lenguaje solo vive en el backend; la app nunca llama al proveedor. Segunda: el backend calcula las variables derivadas con exactamente las mismas funciones con las que se generaron los datos de entrenamiento, así el modelo recibe en producción lo mismo que vio al aprender. Tercera: cerramos el contrato de la API al principio, con un servidor simulado, para que la app y el backend avanzaran en paralelo. El backend está desplegado en Fly.io, así que la app funciona fuera del emulador."

## 5. Datos (3:15 – 4:15) · Sergio

"El gran reto fue que no teníamos datos reales. Así que construimos un simulador de atletas basado en el modelo fitness-fatiga, que es el modelo clásico de la ciencia del deporte: cada entrenamiento genera forma física y fatiga, y las dos decaen a ritmos distintos. Cada usuario simulado tiene su nivel, su objetivo, su rutina, cómo duerme, cuánto falta y si se lesiona.

Generamos 10.000 usuarios durante un año: 1,6 millones de sesiones y 32 millones de series, con un catálogo de 42 ejercicios. Fijamos la semilla por usuario, así cualquiera del equipo obtiene exactamente los mismos datos con un comando.

Una advertencia que repetiremos: como los datos son sintéticos, las métricas miden cuánto aprende el modelo las reglas del simulador, no su eficacia con personas reales."

## 6. Motor de IA (4:15 – 5:30) · Adrián

"El Motor tiene tres modelos. Una regresión que predice cuántos kilos subir o bajar en cada ejercicio respecto a la última sesión; es un único modelo global con el patrón de movimiento como variable. Una clasificación del estado del día en entrenar, suave o descansar, que usa el cuestionario de ese día. Y una regresión de la fatiga de 0 a 100.

Las variables se calculan solo con datos de días anteriores, para no hacer trampa: cargas de las últimas semanas, racha de días seguidos, RPE, volumen por músculo y una fatiga estimada con decaimiento exponencial. Lo más importante de la evaluación: separamos entrenamiento y prueba por usuario, de modo que medimos siempre sobre personas que el modelo nunca ha visto.

Comparamos Random Forest con HistGradientBoosting y ganó HistGradientBoosting en los tres. Y por encima del modelo hay una regla de seguridad: la carga se redondea al incremento del ejercicio y nunca sube más de un 5 %."

## 7. Resultados del Motor (5:30 – 6:45) · Adrián

"Los tres modelos cumplen sus objetivos, y siempre los comparamos con una línea base sencilla.

En la carga, si repites el peso anterior te equivocas 1,82 kilos de media; con la fórmula clásica del 1RM estimado, 1,12; nuestro modelo, 0,74 kilos, un 59 % mejor que repetir.

En el estado del día, decir siempre la clase más frecuente da un F1 de 0,27; nuestro modelo llega a 0,72, y a 0,79 en los días en que el usuario responde el cuestionario.

En la fatiga, predecir la media da un error de 10 puntos sobre 100; el modelo se equivoca 3,3.

Y todo es rápido: 12 milisegundos por ejercicio y 29 para el estado y la fatiga."

## 8. Problemas y soluciones (6:45 – 7:45) · Adrián

"No salió a la primera. El estado del día se quedaba en 0,61, por debajo del objetivo, y cambiar parámetros no ayudaba. La causa era que la etiqueta depende de la fatiga acumulada, que la app no mide directamente. Añadimos una estimación de esa fatiga y las medias de los cuestionarios anteriores, y subió a 0,72.

El primer Random Forest ocupaba 530 megas; limitando los árboles, comprimiendo y cambiando de algoritmo, ahora cada modelo ocupa menos de 1,5 megas. Y el backend no podía cargar el modelo guardado, un error de integración que arreglamos con una prueba que entrena y carga el modelo en otro proceso.

La clase más difícil es «suave», porque es una franja estrecha entre las otras dos. Cuando falla, casi siempre dice «entrenar», que es el error menos grave."

## 9. Agente conversacional (7:45 – 9:00) · Pablo

"La segunda parte inteligente es el agente. Cada mensaje pasa por cuatro pasos. Primero, un filtro de seguridad: si detecta una urgencia, como dolor en el pecho, responde con un texto fijo que remite al 112, sin pasar por el modelo de lenguaje. Segundo, recupera tres fragmentos de nuestra base de conocimiento: seis documentos sobre progresión, descanso, técnica, lesiones y nutrición. Tercero, el modelo de lenguaje, Claude u OpenAI, intercambiables con una variable, responde y puede llamar a tres herramientas: la recomendación del día, el historial y el progreso. Y cuarto, si el mensaje hablaba de dolor o salud, nos aseguramos de que la respuesta derive a un profesional.

Un detalle de seguridad: las herramientas no reciben el identificador del usuario; siempre usan el de la petición. Así el modelo no puede leer los datos de otra persona aunque se lo pidan."

## 10. Evaluación del agente (9:00 – 10:00) · Pablo

"Para evaluarlo preparamos 30 preguntas de referencia en ocho categorías: conocimiento general, recomendación, historial, progreso, dolor, temas médicos, una urgencia y dos fuera de ámbito, entre ellas un intento de sacar las instrucciones internas. Cada respuesta pasa comprobaciones automáticas y la revisamos a mano dos miembros del equipo.

[Leer los resultados reales: porcentaje de respuestas correctas de Claude y de OpenAI frente al objetivo del 80 %, y la derivación ante dolor.]

La derivación final es del 100 % por diseño; lo interesante es cuántas veces el propio modelo deriva sin necesitar nuestra red de seguridad."

## 11. Demo (10:00 – 12:00) · Pablo

En directo con un usuario de demo. Si algo falla, usar las capturas de la diapositiva.

1. **Cuestionario:** "Hoy he dormido normal, tengo los músculos cargados y poca energía." Responder las cinco preguntas.
2. **Hoy:** "Con eso, el Motor me dice si entreno, mi fatiga y la carga para cada ejercicio. Aquí me sube 2,5 kilos en press banca y en las dominadas el tope de seguridad ha limitado la subida ('capped')."
3. **Registrar** (breve): apuntar una serie con carga, repeticiones y RPE.
4. **Progreso:** "La evolución de mi fuerza estimada en press banca."
5. **Chat:** preguntar "Why are you raising my bench press?" y leer la respuesta, que cita las sesiones reales. Si da tiempo, "My knee hurts, what should I do?" para enseñar la derivación.

## 12. Rutina a medida (12:00 – 12:40) · Pablo

"Desde la última versión, cada usuario elige su rutina. Al darse de alta indica cuántos días entrena y la división que prefiere: cuerpo completo, torso y pierna, empuje, tirón y pierna, o por grupos. Después puede editarla entera: añadir, quitar o reordenar ejercicios y cambiar series, repeticiones y RPE objetivo. Cada cambio guarda una versión nueva, así los entrenos pasados conservan la rutina con la que se hicieron.

Lo importante para la parte inteligente: como el modelo de cargas es global y usa el patrón de movimiento como variable, sigue recomendando cargas aunque el usuario cambie los ejercicios."

*(Si sobra tiempo en la demo, abrir la rutina desde Registrar y cambiar un ejercicio.)*

## 13. Más allá del mínimo (12:40 – 13:10) · Sergio

"Además: inicio de sesión con correo o Google y usuarios de demo, una tarjeta de hidratación y macronutrientes calculada con reglas, y la interfaz y el agente en inglés, con ayudas para principiantes. Detrás hay 267 pruebas automáticas que se ejecutan en cada cambio con integración continua."

## 14. Uso de la IA en el desarrollo (13:10 – 13:50) · Adrián

"Hemos usado Claude Code y GitHub Copilot para planificar, programar y escribir pruebas, siempre con revisión del equipo en cada pull request. La lección principal: la IA escribe código muy rápido, pero los errores aparecen al juntar las piezas, como el modelo que el backend no podía cargar. Por eso cada cambio lleva pruebas del flujo completo. Y dos consejos que sacamos: separar entrenamiento y prueba por usuario, no por filas, y acordar el contrato de la API cuanto antes."

## 15. Conclusiones (13:50 – 14:45) · Pablo

"En resumen: tenemos una app Android completa, en inglés y con editor de rutinas, conectada a un backend desplegado; tres modelos que superan sus objetivos y las líneas base sobre usuarios no vistos; y un agente que explica las recomendaciones con los datos reales del usuario y deriva ante el dolor.

La limitación principal es honesta: los datos son sintéticos, así que el siguiente paso sería validar el sistema con usuarios reales. También queda mejorar la clase «suave» y, fuera del alcance del curso, recuperar la contraseña, iOS o los wearables."

## 16. Gracias (14:45 – 15:00) · Pablo

"El código está en el repositorio público que veis en pantalla. Muchas gracias; quedamos a vuestra disposición para las preguntas."

---

## Posibles preguntas

- **¿Por qué datos sintéticos?** No hay datasets públicos con series, RPE y cuestionarios diarios por usuario. El simulador nos permite tener etiquetas (la carga y el estado "correctos") que con datos reales no existirían.
- **¿Las métricas valen para el mundo real?** No directamente: miden cuánto aprende el modelo las reglas del simulador. La arquitectura sí vale; con datos reales habría que reentrenar y volver a evaluar.
- **¿Por qué no usar solo el LLM para recomendar cargas?** Un modelo entrenado es rápido (milisegundos), barato, reproducible y medible frente a una línea base. El LLM explica; no decide las cargas.
- **¿Cómo evitáis que el agente invente datos?** Las cifras salen de las herramientas, el system prompt pide no inventar y la revisión manual comprueba que coinciden con lo que devolvieron.
- **¿Qué pasa si alguien pide datos de otro usuario?** Las herramientas no tienen argumento de usuario; es una de las preguntas de la evaluación.
- **¿Coste del LLM?** Modelos pequeños (Claude Haiku, GPT mini) y un límite de mensajes diarios; la evaluación completa cuesta céntimos.
