from typing import Any, Dict

from signal_engine.base import SignalContributor
from signaldesk_engine import (
    _compute_breadth_metrics,
)


class BreadthContributor(SignalContributor):
    def compute(self, data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        return {"breadth_metrics": _compute_breadth_metrics(data.get("news_data"))}
