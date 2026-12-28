from .base import ERPTarget, TargetEntity, TargetField, get_target, list_targets, register_target, TARGETS
from . import targets as _builtin  # noqa: F401  (registers the built-in ERPs)

__all__ = ["ERPTarget", "TargetEntity", "TargetField", "get_target", "list_targets", "register_target", "TARGETS"]
