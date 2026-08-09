"""
Estado en memoria de tareas de envío batch.

Almacena el resumen de resultados por task_id. En producción debe reemplazarse
por Redis/DB (la docstring de batch_enviar lo indica).
"""
import threading

_lock = threading.Lock()
_tareas: dict[str, dict] = {}


def guardar_resultado(task_id: str, resultados: dict) -> None:
    with _lock:
        _tareas[task_id] = {
            "status": "completed",
            "resultados": resultados,
        }


def obtener_resultado(task_id: str) -> dict | None:
    with _lock:
        tarea = _tareas.get(task_id)
        if tarea is None:
            return None
        return dict(tarea)
