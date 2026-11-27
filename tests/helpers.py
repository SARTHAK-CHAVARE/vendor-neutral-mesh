"""Shared test helpers.

All three services have a module called ``app.py``. Loading each one under a
unique module name lets a single pytest run cover every service.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVICES = REPO_ROOT / "services"


def load_module(module_name: str, path: Path):
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_service(name: str):
    return load_module(f"{name}_app", SERVICES / name / "app.py")
