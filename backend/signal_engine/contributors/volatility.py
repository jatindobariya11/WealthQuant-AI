from typing import Any, Dict

from signal_engine.base import SignalContributor
from signaldesk_engine import (
    _compute_risk_metrics,
)


class VolatilityContributor(SignalContributor):
    def compute(self, data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        try:
            monday = _compute_risk_metrics(
                data.get("ts"),
                data.get("vix_data"),
                data.get("levels"),
                data.get("price"),
                data.get("atr_v"),
            )
            return {"volatility": monday}
        except Exception:
            return {}
