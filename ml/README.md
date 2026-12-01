# Motor de IA

Responsable: Adrián. Tareas T09 a T12.

| Fichero | Contenido |
| --- | --- |
| `features.py` | Variables a partir de las tablas Parquet (T09) |
| `train.py` | Entrena los tres modelos; regresor de cambio de carga e inferencia de cargas (T10) |
| `day_models.py` | Clasificador del estado del día y regresor de fatiga, e inferencia del día (T11) |
| `estimators.py` | Candidatos (Random Forest y HistGradientBoosting), partición por usuarios y selección |
| `models.py` | Clases de los artefactos y su guardado/carga |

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

Las clases de los artefactos están en `ml/models.py` para que se puedan cargar desde
cualquier proceso. Un artefacto debe cargarse con la misma versión de scikit-learn con
la que se entrenó (se guarda en `sklearn_version`).
