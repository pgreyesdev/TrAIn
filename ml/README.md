# Motor de IA

Responsable: Adrián. Tareas T09 a T12.

`features.py` prepara los datos y `train.py` entrena el regresor de cambio
de carga. El entrenamiento evalúa una partición por usuarios no vistos, compara
contra repetir la carga y la fórmula e1RM, y después ajusta el artefacto final
con todos los datos disponibles. El artefacto se guarda en `ml/artifacts/`, que
no se sube al repositorio.

`features.py` prepara los conjuntos de entrenamiento a partir de las tablas de
`datos/` y guarda `load_features.parquet` y `day_features.parquet`
en `ml/artifacts/features/`:

```bash
python -m ml.features --datos datos
```

Entrenar el regresor con todos los datos:

```bash
python -m ml.train --datos datos
```

Para una muestra reproducible, añade `--max-usuarios 2000 --semilla 0`. El
modelo predice `cambio_kg` sobre la carga efectiva, redondea al incremento y
aplica `simulador.formulas.tope_seguridad`. En dominadas con lastre, la inferencia
devuelve también la carga sugerida para registrar (lastre en kg), usando el peso
corporal actual. `meets_load_target` informa si se alcanza el objetivo de MAE
≤ 1 kg y mejora ≥ 40 % frente a repetir la carga; no implica que las reglas del
simulador representen el rendimiento real.

Al entrenar, el informe explica el MAE frente a repetir la carga y la fórmula
e1RM, muestra cuántos usuarios se reservaron para evaluación e indica si se
cumple el criterio del proyecto. Advierte cuando hay pocos usuarios y recuerda
que los datos son sintéticos.

El conjunto conserva `usuario_id` para separar entrenamiento y prueba por
usuarios, no por filas. Las variables de carga usan el historial desplazado
para excluir el rendimiento de la sesión objetivo. La clasificación de estado
y la regresión de fatiga quedan pendientes.
