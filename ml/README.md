# Motor de IA

Responsable: Adrián. Tareas T09 a T12.

`features.py` prepara los conjuntos de entrenamiento a partir de las tablas de
`datos/` y guarda `load_features.parquet` y `day_features.parquet`
en `ml/artifacts/features/`:

```bash
python -m ml.features --datos datos
```

El conjunto conserva `usuario_id` para separar entrenamiento y prueba por
usuarios, no por filas. Las variables de carga usan el historial desplazado
para excluir el rendimiento de la sesión objetivo. El conjunto diario excluye
la carga registrada ese mismo día y conserva el cuestionario y el estado previo.
