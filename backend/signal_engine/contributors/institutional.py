from typing import Any, Dict

from signal_engine.base import SignalContributor


class InstitutionalContributor(SignalContributor):
    def compute(self, data: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        return {"fii_dii": data.get("fii_data")}
