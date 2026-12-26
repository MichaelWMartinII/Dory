"""Dory is now called Captain Cuttle. This keeps `import dory` and everything under it working."""

import importlib
import importlib.abc
import importlib.util
import sys
import warnings

import captaincuttle
from captaincuttle import *  # noqa: F401,F403
from captaincuttle import Memory, __version__  # noqa: F401

DoryMemory = Memory
_OLD_NAMES = {
    "captaincuttle.memory": {"DoryMemory": "Memory"},
    "captaincuttle.adapters.langchain": {"DoryMemoryAdapter": "MemoryAdapter"},
    "captaincuttle.adapters.langgraph": {"DoryMemoryNode": "MemoryNode"},
}


class _Bridge(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Makes `dory.x` the very same module as `captaincuttle.x`, so classes from either are equal."""

    def find_spec(self, name, path=None, target=None):
        if not name.startswith("dory.") or name == "dory._commands":
            return None
        try:
            found = importlib.util.find_spec("captaincuttle" + name[4:])
        except ModuleNotFoundError:
            return None
        return found and importlib.util.spec_from_loader(name, self)

    def create_module(self, spec):
        module = importlib.import_module("captaincuttle" + spec.name[4:])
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
    sys.modules[f"dory.{_name}"] = getattr(captaincuttle, _name)

warnings.warn("Dory is now called Captain Cuttle: use `from captaincuttle import Memory`.", DeprecationWarning, stacklevel=2)
