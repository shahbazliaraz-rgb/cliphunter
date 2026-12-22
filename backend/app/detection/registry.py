"""Detector registry: add a new signal by appending an instance here."""
from __future__ import annotations

from .audio import AudioDetector
from .base import SignalDetector
from .chat import ChatDetector
from .transcript import TranscriptDetector
from .visual import VisualDetector

DETECTORS: list[SignalDetector] = [AudioDetector(), ChatDetector(), TranscriptDetector(), VisualDetector()]


def get_detectors() -> list[SignalDetector]:
    return DETECTORS


def detector_info() -> list[dict]:
    return [{"name": d.name, "label": d.label, "version": d.version, "default_weight": d.default_weight,
             "description": d.description} for d in DETECTORS]
