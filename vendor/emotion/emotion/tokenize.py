"""A minimal WordPiece tokenizer for DistilBERT-uncased - no transformers.

Implements exactly what the go_emotions model needs: NFC clean, lowercase,
punctuation split, greedy longest-match WordPiece with ``##`` continuations,
[CLS] ... [SEP], 128-token truncation. Deterministic and dependency-free.
"""
from __future__ import annotations

import unicodedata


def _load_vocab(vocab_path) -> dict[str, int]:
    vocab: dict[str, int] = {}
    with open(vocab_path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f):
            tok = line.rstrip("\n")
            if tok:
                vocab[tok] = i
    return vocab


def _is_whitespace(ch: str) -> bool:
    if ch in (" ", "\t", "\n", "\r"):
        return True
    return unicodedata.category(ch) == "Zs"


def _is_control(ch: str) -> bool:
    return unicodedata.category(ch) in ("Cc", "Cf")


def _is_punctuation(ch: str) -> bool:
    cp = ord(ch)
    if (33 <= cp <= 47) or (58 <= cp <= 64) or (91 <= cp <= 96) or (123 <= cp <= 126):
        return True
    return unicodedata.category(ch) == "P"


def _basic_tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text)
    out: list[str] = []
    buf: list[str] = []
    for ch in text:
        if ch == "\x00" or _is_control(ch):
            continue
        if _is_whitespace(ch):
            if buf:
                out.append("".join(buf))
                buf = []
            continue
        if _is_punctuation(ch):
            if buf:
                out.append("".join(buf))
                buf = []
            out.append(ch)
            continue
        buf.append(ch.lower())
    if buf:
        out.append("".join(buf))
    return out


def wordpiece(token: str, vocab: dict[str, int], max_chars: int = 100) -> list[str]:
    if len(token) > max_chars:
        return ["[UNK]"]
    pieces: list[str] = []
    start = 0
    while start < len(token):
        end = len(token)
        piece = None
        while start < end:
            sub = token[start:end]
            if start > 0:
                sub = "##" + sub
            if sub in vocab:
                piece = sub
                break
            end -= 1
        if piece is None:
            return ["[UNK]"]
        pieces.append(piece)
        start = end
    return pieces


class WordPieceTokenizer:
    """The exact DistilBERT-uncased text pipeline (BERT-style)."""

    def __init__(self, vocab_path, max_len: int = 128):
        self.vocab = _load_vocab(vocab_path)
        self.max_len = max_len
        self.cls_id = self.vocab.get("[CLS]", 101)
        self.sep_id = self.vocab.get("[SEP]", 102)
        self.pad_id = self.vocab.get("[PAD]", 0)
        self.unk_id = self.vocab.get("[UNK]", 100)

    def encode(self, text: str) -> tuple[list[int], list[int]]:
        ids: list[int] = [self.cls_id]
        for word in _basic_tokenize(text):
            for piece in wordpiece(word, self.vocab):
                if len(ids) >= self.max_len - 1:
                    break
                ids.append(self.vocab.get(piece, self.unk_id))
        ids.append(self.sep_id)
        ids = ids[: self.max_len]
        mask = [1] * len(ids)
        while len(ids) < self.max_len:
            ids.append(self.pad_id)
            mask.append(0)
        return ids, mask
