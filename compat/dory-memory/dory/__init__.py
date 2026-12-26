"""Dory is now called Recordamur. This keeps `import dory` and everything under it working."""

import importlib
import importlib.abc
import importlib.util
import sys
import warnings

import recordamur
from recordamur import *  # noqa: F401,F403
from recordamur import Memory, __version__  # noqa: F401

DoryMemory = Memory
_OLD_NAMES = {
    "recordamur.memory": {"DoryMemory": "Memory"},
    "recordamur.adapters.langchain": {"DoryMemoryAdapter": "MemoryAdapter"},
    "recordamur.adapters.langgraph": {"DoryMemoryNode": "MemoryNode"},
}


class _Bridge(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Makes `dory.x` the very same module as `recordamur.x`, so classes from either are equal."""

    def find_spec(self, name, path=None, target=None):
        if not name.startswith("dory.") or name == "dory._commands":
            return None
        try:
            found = importlib.util.find_spec("recordamur" + name[4:])
        except ModuleNotFoundError:
            return None
        return found and importlib.util.spec_from_loader(name, self)

    def create_module(self, spec):
        module = importlib.import_module("recordamur" + spec.name[4:])
        spec.loader_state = module.__spec__
        for old, new in _OLD_NAMES.get(module.__name__, {}).items():
            setattr(module, old, getattr(module, new))
            if new != "Memory":
                getattr(module, new).dory = property(lambda self: self._memory)
        return module

    def exec_module(self, module):
        # The import system has just relabelled the real module; put its own label back.
        module.__spec__ = module.__spec__.loader_state


sys.meta_path.insert(0, _Bridge())
for _name in ("session", "activation", "consolidation", "erasure"):
    sys.modules[f"dory.{_name}"] = getattr(recordamur, _name)

warnings.warn("Dory is now called Recordamur: use `from recordamur import Memory`.", DeprecationWarning, stacklevel=2)
