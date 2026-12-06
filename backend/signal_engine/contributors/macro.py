from typing import Any, Dict

from signal_engine.base import SignalContributor
from signaldesk_engine import (
    _compute_market_context,
)


class MacroContributor(SignalContributor):
    def compute(self, data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "macro_context": _compute_market_context(data.get("df"), data.get("price"))
            if "df" in data
            else {}
        }
