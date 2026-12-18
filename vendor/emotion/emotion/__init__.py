"""The 28-emotion go_emotions classifier - ONNX int8, keyless, CPU only.

Vendored host package (v9.5): everything lives in the renderkit monorepo,
model weights ship on the repo's own GitHub release (HF fallback), so no
suspended third-party repo can break an install. The API is the contract
the render engine imports:

    from emotion import ensure_model, EmotionModel
    from emotion.labels import mood

    ensure_model(dir, quiet=True)
    model = EmotionModel(dir, quiet=True)
    rows = model.raw_scores(["good news", "so angry"])  # [{label: p, ...}, ...]
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .labels import LABELS, mood  # re-exported for the engine
from .remote import ensure_model  # noqa: F401 - public API
from .tokenize import WordPieceTokenizer


class EmotionModel:
    """ONNX session + tokenizer; scores raw softmax probabilities per label."""

    def __init__(self, model_dir: Path | str, quiet: bool = True):
        import onnxruntime as rt

        self.model_dir = Path(model_dir)
        ensure_model(self.model_dir, quiet=quiet)
        rt.set_default_logger_severity(3)
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = max(1, min(8, (rt.get_available_providers() and 4) or 2))
        self.session = rt.InferenceSession(
            str(self.model_dir / "model_quantized.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.tokenizer = WordPieceTokenizer(self.model_dir / "vocab.txt", max_len=128)
        cfg = json.loads((self.model_dir / "config.json").read_text(encoding="utf-8"))
        self.id2label: dict[int, str] = {int(k): str(v) for k, v in cfg.get("id2label", {}).items()}
        if not self.id2label:
            self.id2label = {i: lab for i, lab in enumerate(LABELS)}
        self._input_names = [i.name for i in self.session.get_inputs()]

    def raw_scores(self, texts: list[str]) -> list[dict[str, float]]:
        """One {label: probability} dict per text (28 labels, softmaxed)."""
        if not texts:
            return []
        out: list[dict[str, float]] = []
        for text in texts:
            ids, mask = self.tokenizer.encode(str(text))
            feed = {}
            for name in self._input_names:
                arr = np.asarray([ids], dtype=np.int64) if "id" in name.lower() else np.asarray([mask], dtype=np.int64)
                feed[name] = arr
            logits = self.session.run(None, feed)[0][0]
            # numerically stable softmax
            e = np.exp(logits - logits.max())
            probs = e / e.sum()
            out.append({self.id2label.get(i, f"label_{i}"): float(p) for i, p in enumerate(probs)})
        return out

    def classify(self, text: str) -> dict[str, object]:
        """The dominant label + its mood record + all scores (agent helper)."""
        rows = self.raw_scores([text])
        if not rows:
            from .labels import NEUTRAL

            return {"label": "neutral", "mood": NEUTRAL, "scores": {}}
        scores = rows[0]
        label = max(scores.items(), key=lambda kv: kv[1])[0]
        return {"label": label, "mood": mood(label), "scores": scores}


__all__ = ["EmotionModel", "ensure_model", "mood", "LABELS"]
