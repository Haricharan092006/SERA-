"""SERA market module: Indian stocks, indices and forex analysis.

Informational and educational only. SERA is not a SEBI-registered investment adviser or research analyst.
Predictions are probabilities from models tested on past data. They are never guarantees.
"""
DISCLAIMER = ("For information and education only. SERA is not a SEBI-registered investment adviser or research analyst. "
              "Predictions are probabilities from past data and can be wrong.")


class _Later:
    """A module that is imported only when it is first used, so SERA starts even if pandas is slow or broken."""
    def __init__(self, name):
        self._name = name

    def __getattr__(self, attr):
        import importlib
        return getattr(importlib.import_module(__name__ + "." + self._name), attr)


def later(name):
    return _Later(name)
