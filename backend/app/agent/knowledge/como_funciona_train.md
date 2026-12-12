---
title: Cómo funciona TrAIn
sources:
  - Documentación del proyecto TrAIn (CLAUDE.md, docs/api.md, docs/evaluacion_motor.md y backend/README.md del repositorio).
  - Haff GG, Triplett NT (eds.). Essentials of Strength Training and Conditioning. 4.ª ed. NSCA. Human Kinetics; 2016.
  - Foster C et al. A new approach to monitoring exercise training. J Strength Cond Res. 2001;15(1):109-115.
---

# Cómo funciona TrAIn

## Qué es TrAIn
<!-- claves: app, aplicación, inteligencia artificial, motor, modelo, datos sintéticos, orientativo, fiable, cómo funciona, app, application, artificial intelligence, ai, engine, model, synthetic data, guidance, reliable, how does it work -->

TrAIn es una app de entrenamiento de gimnasio con un Motor de IA que, cada día, recomienda si entrenar con normalidad, hacer una sesión suave o descansar, estima tu fatiga de 0 a 100 y sugiere la carga de cada ejercicio del día de tu rutina. Las recomendaciones son orientativas: tú decides, y si algo no te encaja o notas dolor, haz caso a tu cuerpo.

Los modelos se han entrenado con datos sintéticos (usuarios simulados), no con datos reales de personas. Aprenden reglas de entrenamiento razonables, pero no conocen tu situación mejor que tú.

## El cuestionario del día
<!-- claves: cuestionario, preguntas, respuestas, sueño, cuerpo cargado, energía, otro deporte, dolor, por qué preguntas, questionnaire, questions, answers, sleep, sore body, energy, other sport, pain, why do you ask -->

Antes de recomendar, la app pregunta cinco cosas, con respuestas sencillas:

- Sueño: 1 mal, 2 normal, 3 bien.
- Cuerpo: 1 fresco, 2 algo cargado, 3 muy cargado.
- Energía: 1 baja, 2 normal, 3 alta.
- Otro deporte desde la última sesión: 0 no, 1 suave, 2 intenso.
- Dolor: sí o no y, si hay, en qué zona.

Las respuestas son una entrada de los modelos. Dormir mal, notar el cuerpo muy cargado, tener poca energía, haber hecho otro deporte intenso o tener dolor hacen más probable que la recomendación sea suave o descansar. Sin cuestionario la app también recomienda, pero con menos información y menos acierto.

## Estado del día: entrenar, suave o descansar
<!-- claves: por qué, hoy, me recomiendas, descansar, sesión suave, entrenar, estado, recomendación del día, me dice que descanse, why, today, recommend, rest, easy session, light, train, status, recommendation of the day, tells me to rest -->

- Entrenar: puedes hacer la sesión prevista con normalidad.
- Suave: conviene bajar algo la carga, quitar alguna serie o no llegar cerca del fallo.
- Descansar: mejor no entrenar con cargas ese día; caminar o hacer movilidad está bien.

El modelo tiene en cuenta el cuestionario, los días seguidos que llevas entrenando, la carga de trabajo de los últimos 7 y 28 días y la fatiga acumulada según tus series y su RPE.

## Fatiga de 0 a 100
<!-- claves: fatiga, cansancio, nivel, número, puntuación, alta, baja, moderada, fatigue, tiredness, level, number, score, high, low, moderate -->

La fatiga es una estimación de cuánto cansancio acumulas, a partir de tus sesiones recientes (series, cargas, RPE y dureza de la sesión), los días de descanso y el cuestionario. La app la describe como baja (menos de 35), moderada (de 35 a 64) o alta (65 o más). No es una medida médica.

## Carga sugerida por ejercicio
<!-- claves: por qué, me bajas, me subes, ejercicio, press banca, sentadilla, peso muerto, bajar, subir, mantener, carga sugerida, peso recomendado, kilos, regla de seguridad, tope, límite, recorta, why, lower, lowering, raise, raising, increase, decrease, exercise, bench press, squat, deadlift, keep, suggested load, recommended weight, kilos, safety rule, cap, capped, limit -->

Para cada ejercicio del día con historial, el modelo predice cuánto cambiar la carga respecto a la última vez (subir, mantener o bajar), según cómo fueron tus últimas series (repeticiones, RPE), tu tendencia y tu estado del día. La sugerencia se redondea al incremento del ejercicio (por ejemplo, 2,5 kg en barra).

Después se aplica una regla de seguridad: la subida respecto a la última carga no puede superar el 5 %, con un máximo de 2,5 kg en tren superior y 5 kg en tren inferior (siempre se permite al menos un incremento). Si la regla recorta una subida, la recomendación lo indica.

En ejercicios sin historial no hay sugerencia: empieza con una carga cómoda y ajusta con el RPE objetivo. En dominadas con lastre se sugiere el lastre a partir de tu último peso registrado.

## Registro de las sesiones
<!-- claves: registrar, apuntar, anotar, series, rpe, dureza, sesión, log, logging, record, write down, sets, rpe, effort, hardness, session -->

En cada serie se apunta la carga, las repeticiones y el RPE (de 6 a 10, en pasos de 0,5). Al terminar, la dureza de la sesión: 1 fácil, 2 moderada, 3 dura, 4 al límite. Cuanto más completo y honesto sea el registro, mejores serán las recomendaciones.

## Progreso y 1RM estimado
<!-- claves: progreso, gráfica, 1rm, e1rm, máximo, repetición máxima, fórmula, epley, evolución, mejorar, progress, chart, graph, 1rm, e1rm, max, one rep max, formula, epley, evolution, improve -->

La pantalla de progreso muestra, por ejercicio, el 1RM estimado (e1RM) o la carga más alta de cada sesión. El e1RM es la carga máxima que podrías levantar una vez, estimada a partir de una serie con la fórmula de Epley corregida con las repeticiones en reserva: e1RM = carga × (1 + (repeticiones + (10 − RPE)) / 30). Es una estimación útil para ver la tendencia, no un valor exacto: no hace falta probar el máximo real.
