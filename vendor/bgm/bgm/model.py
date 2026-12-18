# Vendored/adapted from SkyTNT/midi-model (https://github.com/SkyTNT/midi-model)
# app_onnx.py generation loop - Apache License 2.0, (c) SkyTNT.
# Adapted for the renderkit keyless BGM host: no gradio/tqdm/io_binding,
# plain numpy run() calls (CPU), deterministic RandomState seeds.
"""Deterministic two-stage token generation with the midi-model ONNX pair."""
from __future__ import annotations

import numpy as np


def softmax(x, axis=-1):
    x_max = np.amax(x, axis=axis, keepdims=True)
    exp_x_shifted = np.exp(x - x_max)
    return exp_x_shifted / np.sum(exp_x_shifted, axis=axis, keepdims=True)


def sample_top_p_k(probs, p, k, generator=None):
    if generator is None:
        generator = np.random
    probs_idx = np.argsort(-probs, axis=-1)
    probs_sort = np.take_along_axis(probs, probs_idx, -1)
    probs_sum = np.cumsum(probs_sort, axis=-1)
    mask = probs_sum - probs_sort > p
    probs_sort[mask] = 0.0
    topk_mask = np.zeros(probs_sort.shape[-1])
    kk = int(k) if k and int(k) > 0 else probs_sort.shape[-1]
    topk_mask[: min(kk, probs_sort.shape[-1])] = 1
    probs_sort = probs_sort * topk_mask
    probs_sort /= np.sum(probs_sort, axis=-1, keepdims=True)
    shape = probs_sort.shape
    probs_sort_flat = probs_sort.reshape(-1, shape[-1])
    probs_idx_flat = probs_idx.reshape(-1, shape[-1])
    next_token = np.stack(
        [generator.choice(idxs, p=pvals) for pvals, idxs in zip(probs_sort_flat, probs_idx_flat)]
    )
    return next_token.reshape(*shape[:-1])


def _empty_kv(names, prefix, batch, heads, dim, seq, dtype=np.float32):
    return {n: np.zeros((batch, heads, seq, dim), dtype=dtype) for n in names}


class MidiModelPair:
    """model_base + model_token sessions sharing the tokenizer."""

    def __init__(self, model_base, model_token, tokenizer):
        self.base = model_base
        self.token = model_token
        self.tokenizer = tokenizer
        self.base_kv_names = [
            i.name for i in self.base.get_inputs() if i.name.startswith("past_key_values")
        ]
        self.token_kv_names = [
            i.name for i in self.token.get_inputs() if i.name.startswith("past_key_values")
        ]
        self.present_base = [o.name for o in self.base.get_outputs() if o.name.startswith("present")]
        self.present_token = [o.name for o in self.token.get_outputs() if o.name.startswith("present")]

    @staticmethod
    def _zero_kv(session, names, batch):
        """Zero-length KV cache tensors with the right head/dim shapes (the
        models require the inputs to EXIST even when the cache is empty)."""
        out = {}
        for i in session.get_inputs():
            if i.name in names:
                shape = i.shape  # ['batch', heads, 'past_seq', dim]
                heads = int(shape[1]) if isinstance(shape[1], int) else 16
                dim = int(shape[3]) if isinstance(shape[3], int) else 64
                out[i.name] = np.zeros((batch, heads, 0, dim), dtype=np.float32)
        return out

    def generate(
        self,
        prompt=None,
        batch_size=1,
        max_len=512,
        temp=1.0,
        top_p=0.98,
        top_k=20,
        disable_patch_change=False,
        disable_control_change=False,
        disable_channels=None,
        generator=None,
    ):
        """Yield token sequences (midi events) until max_len or EOS."""
        tokenizer = self.tokenizer
        if generator is None:
            generator = np.random.RandomState(0)
        if disable_channels is not None:
            disable_channels = [tokenizer.parameter_ids["channel"][c] for c in disable_channels]
        else:
            disable_channels = []
        max_token_seq = tokenizer.max_token_seq
        if prompt is None:
            input_tensor = np.full((1, max_token_seq), tokenizer.pad_id, dtype=np.int64)
            input_tensor[0, 0] = tokenizer.bos_id
            input_tensor = input_tensor[None, :, :]
            input_tensor = np.repeat(input_tensor, repeats=batch_size, axis=0)
        else:
            if len(prompt.shape) == 2:
                prompt = prompt[None, :]
                prompt = np.repeat(prompt, repeats=batch_size, axis=0)
            elif prompt.shape[0] == 1:
                prompt = np.repeat(prompt, repeats=batch_size, axis=0)
            elif len(prompt.shape) != 3 or prompt.shape[0] != batch_size:
                raise ValueError(f"invalid shape for prompt, {prompt.shape}")
            prompt = prompt[..., :max_token_seq]
            if prompt.shape[-1] < max_token_seq:
                prompt = np.pad(
                    prompt,
                    ((0, 0), (0, 0), (0, max_token_seq - prompt.shape[-1])),
                    mode="constant",
                    constant_values=tokenizer.pad_id,
                )
            input_tensor = prompt
        input_tensor = input_tensor[:, -4096:]
        cur_len = input_tensor.shape[1]
        kv_base = {}
        emb_size = 1024
        for output in self.base.get_outputs():
            if output.name == "hidden":
                emb_size = output.shape[2]
        past_len = 0
        end = [False] * batch_size
        while cur_len < max_len:
            feed = {"x": input_tensor[:, past_len:]}
            for n in self.base_kv_names:
                feed[n] = kv_base.get(n)
            if not kv_base:
                feed.update(self._zero_kv(self.base, self.base_kv_names, batch_size))
            outs = self.base.run(None, feed)
            out_map = {o.name: v for o, v in zip(self.base.get_outputs(), outs)}
            # cache keyed by the INPUT names of the next call
            kv_base = {
                n.replace("present", "past_key_values"): out_map[n]
                for n in self.present_base
            }
            hidden = out_map["hidden"].numpy()[:, -1:] if hasattr(out_map["hidden"], "numpy") else out_map["hidden"][:, -1:]
            next_token_seq = np.zeros((batch_size, 0), dtype=np.int64)
            event_names = [""] * batch_size
            kv_token: dict = {}
            for i in range(max_token_seq):
                mask = np.zeros((batch_size, tokenizer.vocab_size), dtype=np.int64)
                for b in range(batch_size):
                    if end[b]:
                        mask[b, tokenizer.pad_id] = 1
                        continue
                    if i == 0:
                        mask_ids = list(tokenizer.event_ids.values()) + [tokenizer.eos_id]
                        if disable_patch_change:
                            mask_ids.remove(tokenizer.event_ids["patch_change"])
                        if disable_control_change:
                            mask_ids.remove(tokenizer.event_ids["control_change"])
                        mask[b, mask_ids] = 1
                    else:
                        param_names = tokenizer.events[event_names[b]]
                        if i > len(param_names):
                            mask[b, tokenizer.pad_id] = 1
                            continue
                        param_name = param_names[i - 1]
                        mask_ids = tokenizer.parameter_ids[param_name]
                        if param_name == "channel":
                            mask_ids = [x for x in mask_ids if x not in disable_channels]
                        mask[b, mask_ids] = 1
                mask = mask[:, None, :]
                x = next_token_seq
                if i != 0:
                    if i == 1:
                        hidden = np.zeros((batch_size, 0, emb_size), dtype=np.float32)
                    x = x[:, -1:]
                feed1 = {"hidden": hidden, "x": x}
                for n in self.token_kv_names:
                    feed1[n] = kv_token.get(n)
                if not kv_token:
                    feed1.update(self._zero_kv(self.token, self.token_kv_names, batch_size))
                outs1 = self.token.run(None, feed1)
                out_map1 = {o.name: v for o, v in zip(self.token.get_outputs(), outs1)}
                kv_token = {
                    n.replace("present", "past_key_values"): out_map1[n]
                    for n in self.present_token
                }
                logits = out_map1["y"]
                scores = softmax(logits / temp, -1) * mask
                samples = sample_top_p_k(scores, top_p, top_k, generator)
                if i == 0:
                    next_token_seq = samples
                    for b in range(batch_size):
                        if end[b]:
                            continue
                        eid = int(samples[b].item())
                        if eid == tokenizer.eos_id:
                            end[b] = True
                        else:
                            event_names[b] = tokenizer.id_events[eid]
                else:
                    next_token_seq = np.concatenate([next_token_seq, samples], axis=1)
                    if all(
                        len(tokenizer.events[event_names[b]]) == i
                        for b in range(batch_size)
                        if not end[b]
                    ):
                        break
            if next_token_seq.shape[1] < max_token_seq:
                next_token_seq = np.pad(
                    next_token_seq,
                    ((0, 0), (0, max_token_seq - next_token_seq.shape[-1])),
                    mode="constant",
                    constant_values=tokenizer.pad_id,
                )
            next_token_seq = next_token_seq[:, None, :]
            input_tensor = np.concatenate([input_tensor, next_token_seq], axis=1)
            past_len = cur_len
            cur_len += 1
            yield next_token_seq[:, 0]
            if all(end):
                break
