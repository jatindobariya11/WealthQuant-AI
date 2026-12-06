from typing import Any, Dict

from signal_engine.base import SignalContributor
from signaldesk_engine import (
    _compute_options_sentiment,
)


class OptionsContributor(SignalContributor):
    def compute(self, data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        return {"options_sentiment": _compute_options_sentiment(data.get("opts_data"))}
