# Evaluación del Motor de IA (T12)

Datos: 1.000 usuarios sintéticos. Semillas de partición: 0, 1, 2 (20 % de usuarios no vistos en cada una).
Valores: media ± desviación típica entre semillas.

Generado con:

```bash
python train_datos/generar.py --usuarios 1000
python -m ml.evaluate --datos train_datos/datos --ablacion
```

## Ajuste realizado

El clasificador del estado del día se quedaba en F1 0,61 (objetivo 0,65). La causa: la
etiqueta depende de la fatiga acumulada, que la app no registra, y las variables de T11
(cargas a 7 y 28 días, volumen por músculo) la aproximaban mal. Se añadieron en
`ml/features.py` variables de historial calculadas solo con datos de días anteriores:
fatiga sistémica y muscular con decaimiento exponencial a partir de las series y el RPE,
el otro deporte declarado y las medias de sueño y energía de cuestionarios anteriores.
Las medias del cuestionario aportan casi toda la mejora: sin ellas el F1 baja a 0,63.

La clase más difícil es `suave` (F1 0,56): es una franja estrecha entre las otras dos y
se confunde sobre todo con `entrenar`.

## Cambio de carga (MAE, kg)

Modelo elegido: HistGradientBoosting. Usuarios de prueba por semilla: 200.

| Método | MAE (kg) |
| --- | --- |
| Repetir la carga (línea base) | 1,82 ± 0,03 |
| Fórmula e1RM | 1,12 ± 0,00 |
| Modelo | 0,74 ± 0,01 |

Mejora frente a repetir: 0,593 ± 0,004. Objetivo (≤ 1 kg y ≥ 40 % mejor): **cumplido**.

## Estado del día (F1 macro)

Modelo elegido: HistGradientBoosting. Días de prueba por semilla: 73.000, de ellos 21.627 con cuestionario.

| Método | Todos los días | Días con cuestionario |
| --- | --- | --- |
| Clase mayoritaria (línea base) | 0,27 ± 0,00 | — |
| Modelo T11 (sin historial de fatiga) | 0,61 ± 0,00 | 0,70 ± 0,00 |
| Modelo T12 | 0,72 ± 0,00 | 0,79 ± 0,00 |

F1 por clase (todos los días): entrenar 0,88 ± 0,01, suave 0,56 ± 0,01, descansar 0,72 ± 0,01.

Objetivo (≥ 0,65 y ≥ 0,70 con cuestionario): **cumplido**.

Matriz de confusión (semilla 0; filas = real, columnas = predicho):

| | entrenar | suave | descansar |
| --- | --- | --- | --- |
| entrenar | 40.443 | 9.105 | 268 |
| suave | 1.867 | 9.906 | 2.339 |
| descansar | 536 | 1.983 | 6.553 |

## Fatiga 0-100 (MAE, puntos)

Modelo elegido: HistGradientBoosting.

| Método | MAE |
| --- | --- |
| Predecir la media (línea base) | 10,1 ± 0,2 |
| Fórmula `fatiga_estimada` sola | 5,2 ± 0,2 |
| Modelo T11 (sin historial de fatiga) | 5,4 ± 0,1 |
| Modelo T12 | 3,3 ± 0,0 |

Objetivo (MAE ≤ 6): **cumplido**.

## Tiempo de predicción

| Consulta | Mediana |
| --- | --- |
| Carga (un ejercicio) | 12 ms |
| Estado y fatiga | 29 ms |

Objetivo (< 1 s por consulta): **cumplido**.

## Advertencia

Son datos sintéticos: las métricas miden cuánto aprende el modelo las reglas del simulador, no su eficacia con usuarios reales. Las variables de historial de fatiga (`ml/features.py`) siguen la misma estructura que el simulador (fatiga sistémica y muscular con decaimiento exponencial), así que en datos reales la mejora sería menor.
