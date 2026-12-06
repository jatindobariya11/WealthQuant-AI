import math
from typing import Any

import numpy as np
from fastapi.responses import JSONResponse as BaseJSONResponse


def sanitize_json_values(obj: Any) -> Any:
    """Recursively convert NaN and Infinity to None (JSON null), and numpy types to Python primitives."""
    if isinstance(obj, dict):
        return {k: sanitize_json_values(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [sanitize_json_values(v) for v in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    elif isinstance(obj, (np.floating, np.float32, np.float64, np.float16)):
        v = float(obj)
        if math.isnan(v) or math.isinf(v):
            return None
        return v
    elif isinstance(obj, (np.integer, np.int32, np.int64, np.int16, np.int8)):
        return int(obj)
    elif isinstance(obj, np.bool_):
        return bool(obj)
    elif isinstance(obj, np.ndarray):
        return sanitize_json_values(obj.tolist())
    return obj


class SafeJSONResponse(BaseJSONResponse):
    """Drop-in JSONResponse replacement that ensures no out-of-range float values crash serialization."""

    def render(self, content: Any) -> bytes:
        return super().render(sanitize_json_values(content))


JSONResponse = SafeJSONResponse
