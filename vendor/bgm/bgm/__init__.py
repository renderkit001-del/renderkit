"""The keyless AI BGM host: SkyTNT midi-model (tv2o-medium ONNX) pipeline.

Vendored into the renderkit monorepo (v9.5) - no third-party git installs.
Weights ship on the renderkit repo's own GitHub release (HF fallback).
"""
from .remote import ensure_model  # noqa: F401

__all__ = ["ensure_model"]
