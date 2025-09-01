"""Dynamic module/class loading utilities.

Responsible for discovering and instantiating broker & strategy classes
without hardcoding concrete imports in the orchestrator. This enables true
plug-and-play extensibility: adding a new strategy or broker should only
require dropping a file in the appropriate package and updating configuration.

Naming Conventions
------------------
Strategy classes: ``{Name}Strategy`` (case-insensitive) where ``Name`` is the
strategy identifier (e.g. ``macd`` -> ``MACDStrategy`` or ``MacdStrategy``).

Broker classes: ``{Name}Broker`` (case-insensitive) where ``Name`` is the
broker identifier (e.g. ``simulated`` -> ``SimulatedBroker``).

Fallback heuristics attempt a few reasonable variations (capitalization,
dropping the suffix, etc.). Errors are explicit and include the attempted
candidate class names.

Planned Tests (stubs to implement later in tests/):
 - test_loader_success_strategy_macd
 - test_loader_failure_invalid_strategy
 - test_loader_class_guessing_case_insensitive
 - test_loader_broker_not_found
"""
from __future__ import annotations

import importlib
from types import ModuleType
from typing import Iterable, List, Sequence, Type, Any

from .broker_interface import Broker
from .strategy_interface import Strategy


def _title_case(name: str) -> str:
    return "".join(part.capitalize() for part in name.replace("_", "-").split("-"))


def _generate_candidate_class_names(base: str, suffix: str) -> List[str]:
    """Generate class name guesses for a given base identifier.

    Examples
    --------
    >>> _generate_candidate_class_names('macd', 'Strategy')
    ['MacdStrategy', 'MACDStrategy', 'Macd', 'MACD']
    """
    title = _title_case(base)
    upper = base.upper()
    return [
        f"{title}{suffix}",
        f"{upper}{suffix}",
        title,
        upper,
    ]


def load_module_class(module_path: str, class_name_guess_list: Sequence[str]) -> Any:
    """Import ``module_path`` and return the first attribute matching guesses.

    Matching is case-insensitive. Raises ``ImportError`` if the module cannot
    be imported and ``AttributeError`` if none of the candidate class names
    exist within the imported module.
    """
    try:
        module: ModuleType = importlib.import_module(module_path)
    except ImportError as exc:  # pragma: no cover - simple propagation
        raise ImportError(f"Failed to import module '{module_path}': {exc}") from exc

    lower_map = {attr.lower(): attr for attr in dir(module)}
    for guess in class_name_guess_list:
        actual = lower_map.get(guess.lower())
        if actual:
            return getattr(module, actual)
    raise AttributeError(
        f"None of the candidate classes {list(class_name_guess_list)} found in module '{module_path}'."
    )


def load_strategy(strategy_name: str, params: dict | None = None) -> Strategy:
    """Instantiate and return a strategy by symbolic name.

    Parameters
    ----------
    strategy_name : str
        Identifier like 'macd' or 'rsi'. Case-insensitive.

    Returns
    -------
    Strategy
        Instantiated strategy object.
    """
    base = strategy_name.strip().lower()
    module_path = f"strategies.{base}"
    guesses = _generate_candidate_class_names(base, "Strategy")
    try:
        cls = load_module_class(module_path, guesses)
    except AttributeError:
        # Fallback: scan module for a single Strategy subclass if guesses failed.
        module = importlib.import_module(module_path)
        candidates = [
            getattr(module, attr)
            for attr in dir(module)
            if attr.lower().endswith("strategy")
        ]
        # Filter for subclass of Strategy
        strat_subs = [c for c in candidates if isinstance(c, type) and issubclass(c, Strategy)]
        # Heuristic: if exactly one subclass and base name is contained in lower name, accept it.
        lower_base = base.lower()
        filtered = [c for c in strat_subs if lower_base in c.__name__.lower() or lower_base.rstrip('0123456789') in c.__name__.lower()]
        use_list = filtered or strat_subs
        if len(use_list) == 1:
            cls = use_list[0]
        else:
            raise
    if not issubclass(cls, Strategy):  # type: ignore[arg-type]
        raise TypeError(
            f"Loaded class '{cls.__name__}' from '{module_path}' is not a Strategy subclass."
        )
    if params:
        return cls(**params)  # type: ignore[return-value]
    return cls()  # type: ignore[return-value]


def load_broker(broker_name: str) -> Broker:
    """Instantiate and return a broker by symbolic name.

    Parameters
    ----------
    broker_name : str
        Identifier like 'simulated' or 'angelone'. Case-insensitive.
    """
    base = broker_name.strip().lower()
    module_path = f"brokers.{base}"
    guesses = _generate_candidate_class_names(base, "Broker")
    cls = load_module_class(module_path, guesses)
    if not issubclass(cls, Broker):  # type: ignore[arg-type]
        raise TypeError(
            f"Loaded class '{cls.__name__}' from '{module_path}' is not a Broker subclass."
        )
    return cls()  # type: ignore[return-value]


__all__ = [
    "load_module_class",
    "load_broker",
    "load_strategy",
]
