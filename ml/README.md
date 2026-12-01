# Motor de IA

Responsable: Adrián. Tareas T09 a T12.

| Fichero | Contenido |
| --- | --- |
| `features.py` | Variables a partir de las tablas Parquet (T09) e historial de fatiga (T12) |
| `train.py` | Entrena los tres modelos; regresor de cambio de carga e inferencia de cargas (T10) |
| `day_models.py` | Clasificador del estado del día y regresor de fatiga, e inferencia del día (T11) |
| `estimators.py` | Candidatos (Random Forest y HistGradientBoosting), partición por usuarios y selección |
| `models.py` | Clases de los artefactos y su guardado/carga |
| `evaluate.py` | Evaluación de los tres modelos frente a líneas base en usuarios no vistos (T12) |

## Instalación y pruebas

```bash
pip install -r ml/requirements.txt
python -m pytest ml
```

## Entrenar

Desde la raíz del repositorio, con los datos generados por `train_datos/generar.py` (por defecto en `train_datos/datos/`):

```bash
python -m ml.train                                      # los tres modelos
python -m ml.train --datos train_datos/datos --modelos estado fatiga
python -m ml.train --datos train_datos/datos --max-usuarios 2000 --semilla 0   # muestra reproducible
```

Los artefactos se guardan en `ml/artifacts/` (no se suben al repositorio):
`load_regressor.joblib`, `status_classifier.joblib` y `fatigue_regressor.joblib`.

`python -m ml.features --datos train_datos/datos` guarda además los conjuntos de variables
(`load_features.parquet` y `day_features.parquet`) en `ml/artifacts/features/`.

## Evaluar (T12)

```bash
python -m ml.evaluate --datos train_datos/datos                       # 3 semillas: 0, 1, 2
python -m ml.evaluate --datos train_datos/datos --ablacion            # + comparación con T11
python -m ml.evaluate --datos train_datos/datos --modelos estado fatiga --semillas 0 --max-usuarios 2000
```

Para cada semilla vuelve a partir los usuarios, entrena como `ml.train` (sin reentrenar con
todo) y mide en los usuarios de prueba frente a las líneas base. También mide el tiempo de una
predicción. Escribe `evaluacion.md` y `evaluacion.json` en `ml/artifacts/evaluacion/`.
Los resultados con 1.000 usuarios están en [`docs/evaluacion_motor.md`](../docs/evaluacion_motor.md).

## Cómo se entrena y evalúa

- **Partición por usuarios** (`GroupShuffleSplit`): el 20 % de los usuarios se reserva
  como prueba y nunca se usa para entrenar ni para elegir modelo.
- **Selección del modelo:** para cada tarea se comparan un Random Forest y
  `HistGradientBoosting` (la referencia de `validar.py`) sobre usuarios de validación
  sacados de los de entrenamiento. El elegido se evalúa en los usuarios de prueba y el
  artefacto final se reentrena con todos los datos.
- **Tamaño:** cada árbol del Random Forest ve como mucho 200.000 filas y tiene hojas de
  al menos 50 ejemplos, para que el artefacto no crezca con el número de usuarios.
- **Cargas:** objetivo `cambio_kg` sobre la carga efectiva; la predicción se redondea al
  incremento del ejercicio y se limita con `simulador.formulas.tope_seguridad`. En
  dominadas con lastre, `recommend_load` devuelve también el lastre a registrar usando el
  peso corporal actual. Se compara con repetir la carga y con la fórmula e1RM.
- **Estado del día:** `entrenar` / `suave` / `descansar` con `class_weight="balanced"`.
  Se informa del F1 macro en todos los días y en los días con cuestionario, frente a la
  clase mayoritaria.
- **Fatiga:** regresión 0–100 (predicción recortada a ese rango), frente a predecir la media.
- **Historial de fatiga (T12):** la fatiga no se registra en la app, así que se estima con
  lo que sí se registra (`build_history_features` en `features.py`):
  - `fatiga_series_ewm`: series efectivas ponderadas por el esfuerzo (RPE) y por el
    `factor_fatiga` del ejercicio, con decaimiento exponencial (τ = 4,5 días), como una carga
    aguda con media móvil exponencial;
  - `fatiga_muscular_max_ewm`: lo mismo por músculo (τ = 1,8 días), el máximo de todos;
  - `deporte_ewm`: el otro deporte que declara el cuestionario, colocado el día anterior;
  - `fatiga_estimada`: las dos cargas sistémicas juntas en una escala 0–100;
  - `sueno_medio_previo`, `energia_media_previa`, `tasa_deporte_previa`: medias de las
    respuestas al cuestionario en días anteriores (hábitos del usuario).

  Con ellas el F1 macro del estado pasa de 0,61 a 0,72 y el MAE de fatiga de 5,4 a 3,2.
  Casi toda la mejora viene de `energia_media_previa` y `sueno_medio_previo` (sin ellas el F1
  baja a 0,63): resumen cómo se recupera cada usuario, algo que la carga registrada no
  muestra (recuperación individual, sueño habitual, deporte que no declara). Las constantes (τ, escala) siguen la
  estructura del simulador, así que en datos reales la mejora sería menor.
- Las variables del día describen el estado **al empezar** el día: se excluye
  `carga_sesion` del propio día. El cuestionario solo existe los días con sesión; en los
  datos simulados la proporción de clases es la misma con y sin cuestionario, así que su
  ausencia no delata la etiqueta.

Criterios del proyecto: cargas MAE ≤ 1 kg y ≥ 40 % mejor que repetir; estado F1 macro
≥ 0,65 y ≥ 0,70 con cuestionario; fatiga MAE ≤ 6. El informe de entrenamiento indica si
se cumplen. Son datos sintéticos: las métricas miden cuánto aprende el modelo las reglas
del simulador, no su eficacia con usuarios reales.

## Uso desde el backend

```python
from ml.train import load_load_regressor, recommend_load
from ml.day_models import load_status_classifier, load_fatigue_regressor, predict_day
```

Para el estado y la fatiga, el backend necesita además las variables de historial del día:

```python
from ml.features import build_history_features

history = build_history_features(
    days,  # usuario_id y fecha de hoy
    sessions,  # sesiones del usuario, con el cuestionario de hoy si ya lo ha respondido
    series,
    exercises,
    exercise_muscles,
)
```

Da los mismos valores pidiendo solo el día de hoy que calculando todo el historial.

Las clases de los artefactos están en `ml/models.py` para que se puedan cargar desde
cualquier proceso. Un artefacto debe cargarse con la misma versión de scikit-learn con
la que se entrenó (se guarda en `sklearn_version`).
