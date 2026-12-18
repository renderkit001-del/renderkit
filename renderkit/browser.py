"""Chromium frame renderer with a deterministic virtual clock.

Every animation in a scene must be a function of time. RenderKit freezes real
time: requestAnimationFrame, setTimeout/setInterval, performance.now and
Date.now run on a virtual clock, CSS animations are paused and seeked, and each
frame is captured at exactly t = frame / fps. Two renders of the same project
are therefore byte-identical, and 60fps is exact.

v6 adds three creative layers with zero creative blockage:

- **Beat sync** - the scene runtime knows exactly which caption cue and word
  is being spoken at any frame (``rk.cues``, ``rk.beat`` and the
  ``--rk-cue/--rk-beat/--rk-word`` CSS variables), so visuals can change with
  every sentence without the agent computing any timing.
- **Audio reactivity** - the mixed narration/SFX track is analysed in prepare
  into a small band envelope; ``rk.audio.level(t)`` / ``rk.audio.bands(t)``
  and the ``--rk-a-*`` CSS variables make visuals react to sound.
- **RKFX** - a built-in creative library injected into every scene:
  easing curves, keyframe tracks, springs, deterministic noise/rng, colours,
  vec3/mat4 3D math and 2D/3D bone rigs. No framework download required.

Scene JS may freely use any framework that animates through rAF or timers
(GSAP, Three.js, canvas, WebGL, plain CSS keyframes).
"""
from __future__ import annotations

import base64
import functools
import html
import http.server
import json
import re
import shutil
import socketserver
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .assets import read_asset_manifest, read_manifest, resolve_asset_tokens, resolve_image_tokens
from .captions import render_caption_html
from .config import LOG
from .encode import VideoEncoder
from .spec import Project, Scene, load_project
from .transitions import normalize_transition, resolve_scene_transitions

CLOCK_JS = r"""
(() => {
  const INIT = window.__RK_INIT || {};
  // Publish the payload for the layers that load AFTER the clock (RKMotion
  // reads window.__RK_INIT for the scene's motion plan). When the engine
  // inlines the payload through the replace() the const above IS the data -
  // without this line window.__RK_INIT stays undefined and the motion layer
  // would only ever see the life floor. (v8.1 bug caught by the real-stage
  // debug: smoke tests must never be the only caller that sets it.)
  try { window.__RK_INIT = INIT; } catch (e) {}
  const RK = window.__RK = {
    t: 0, frame: 0, fps: INIT.fps || 60, duration: INIT.duration || 0,
    scene: INIT.scene || '', data: INIT.data || {}, project: INIT.project || {},
    images: INIT.images || {}, error: null
  };
  let nowSec = 0, rafQueue = [], timers = [], nextId = 1;
  const EPOCH = 1735689600000;
  const stamp = () => nowSec * 1000;
  try { performance.now = stamp; } catch (e) {}
  try { Date.now = () => EPOCH + stamp(); } catch (e) {}
  const define = (name, fn) => {
    try { Object.defineProperty(window, name, { value: fn, configurable: true, writable: true }); }
    catch (e) { try { window[name] = fn; } catch (e2) {} }
  };
  define('requestAnimationFrame', (cb) => { rafQueue.push(cb); return nextId++; });
  define('cancelAnimationFrame', (id) => { rafQueue = rafQueue.filter((_, i) => i !== id - 1); return; });
  define('setTimeout', (cb, ms = 0, ...args) => {
    const id = nextId++;
    timers.push({ id, due: nowSec + Math.max(0, ms) / 1000, cb, args, interval: null });
    return id;
  });
  define('setInterval', (cb, ms = 0, ...args) => {
    const id = nextId++;
    timers.push({ id, due: nowSec + Math.max(0, ms) / 1000, cb, args, interval: Math.max(0, ms) / 1000 });
    return id;
  });
  define('clearTimeout', (id) => { timers = timers.filter(x => x.id !== id); });
  define('clearInterval', (id) => { timers = timers.filter(x => x.id !== id); });

  function fireRaf() {
    const queue = rafQueue; rafQueue = [];
    for (const cb of queue) { try { cb(stamp()); } catch (e) { console.error(e); } }
  }
  function fireTimers(target) {
    for (let n = 0; n < 10000; n++) {
      timers.sort((a, b) => a.due - b.due);
      const hit = timers.find(x => x.due <= target + 1e-9);
      if (!hit) break;
      if (hit.interval) hit.due += hit.interval; else timers = timers.filter(x => x !== hit);
      try { hit.cb.apply(null, hit.args); } catch (e) { console.error(e); }
    }
  }
  function pauseCssAnimations(t) {
    try {
      document.getAnimations().forEach(a => {
        try { a.pause(); a.currentTime = t * 1000; } catch (e) {}
      });
    } catch (e) {}
  }
  window.__rkSeek = (t) => {
    RK.duration = RK.duration || t;
    const dt = 1 / RK.fps;
    let guard = 0;
    while (nowSec + 1e-9 < t && guard++ < 100000) {
      const step = Math.min(dt, t - nowSec);
      nowSec += step;
      fireRaf();
      fireTimers(nowSec);
    }
    nowSec = t;
    RK.t = t; RK.frame = Math.round(t * RK.fps);
    window.rk = window.rk || {};
    window.rk.t = RK.t; window.rk.frame = RK.frame; window.rk.fps = RK.fps;
    fireRaf();
    fireTimers(t);
    pauseCssAnimations(t);
    return RK.t;
  };
  window.__rkCaptionMarkup = '';
  window.__rkSetCaption = (markup) => {
    window.__rkCaptionMarkup = markup || '';
    const el = document.getElementById('rk-caption-layer');
    if (el) el.innerHTML = window.__rkCaptionMarkup;
  };
  window.__rkSetActiveWord = (idx) => {
    const el = document.getElementById('rk-caption-layer');
    if (el) el.querySelectorAll('.rk-w').forEach((w, i) => w.classList.toggle('rk-active', i === idx));
    if (typeof window.__rkCaptionHook === 'function') {
      try { window.__rkCaptionHook(window.__rkCaptionMarkup, idx); } catch (e) { console.error(e); }
    }
  };
  window.__rkSetFade = (alpha) => {
    const el = document.getElementById('rk-transition');
    if (el) el.style.opacity = String(alpha);
  };

  // ---- v7 transition library: 40 cinematic built-ins --------------------
  // cfg (resolved by the engine in Python): {type, duration, color, color2,
  // dir, ease, easeOut, soft, amount}. pin/pout are the raw linear entrance/
  // exit progress; the per-type easing is applied here. The ACTIVE phase cfg
  // decides everything (entrance uses cfgIn, exit uses cfgOut - they may be
  // different per-scene transitions). Every branch writes the FULL style set
  // through trStyles() so no stale styles survive a type change mid-scene.
  const EASE = {
    linear: (t) => t,
    inQuad: (t) => t * t, outQuad: (t) => 1 - (1 - t) * (1 - t),
    inOutQuad: (t) => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t)),
    inCubic: (t) => t * t * t, outCubic: (t) => 1 - Math.pow(1 - t, 3),
    inOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    inQuart: (t) => t * t * t * t, outQuart: (t) => 1 - Math.pow(1 - t, 4),
    inExpo: (t) => (t <= 0 ? 0 : Math.pow(2, 10 * t - 10)),
    outExpo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
    inSine: (t) => 1 - Math.cos((t * Math.PI) / 2), outSine: (t) => Math.sin((t * Math.PI) / 2),
    inOutSine: (t) => -(Math.cos(Math.PI * t) - 1) / 2,
    inBack: (t) => 2.70158 * t * t * t - 1.70158 * t * t,
    outBack: (t) => 1 + 2.70158 * Math.pow(t - 1, 3) + 1.70158 * Math.pow(t - 1, 2),
    outElastic: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1),
    outBounce: (t) => {
      const n = 7.5625, d = 2.75;
      if (t < 1 / d) return n * t * t;
      if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75;
      if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375;
      return n * (t -= 2.625 / d) * t + 0.984375;
    },
  };
  const _ez = (name, t) => (EASE[name] || EASE.linear)(Math.max(0, Math.min(1, t || 0)));
  // Full-style reset helper: writes the complete style set so nothing from
  // one phase (or one authored transition) leaks into the next. Longhands
  // only for the overlay background - see the v7 note about shorthand
  // resets destroying geometry.
  function trStyles(el, ov, o) {
    o = o || {};
    el.style.opacity = o.opacity === undefined ? '1' : String(o.opacity);
    el.style.transform = o.transform || 'none';
    el.style.transformOrigin = o.origin || 'center center';
    el.style.clipPath = o.clip || 'none';
    el.style.filter = o.filter || 'none';
    if (ov) {
      ov.style.opacity = o.ovOpacity === undefined ? '0' : String(o.ovOpacity);
      ov.style.backgroundImage = o.ovImg || 'none';
      ov.style.backgroundColor = o.ovColor || 'transparent';
      ov.style.backgroundSize = o.ovBgSize || '';
      ov.style.backgroundPosition = o.ovBgPos || '';
      ov.style.backgroundRepeat = o.ovBgRepeat || '';
      ov.style.clipPath = o.ovClip || 'none';
    }
  }

  // ---- v8: transitions are code the agent authors ----------------------
  // cfg: {duration, html, css, js?, data} resolved by the engine in Python.
  // The engine imposes zero looks: it publishes exact phase progress
  // (--rk-pin/--rk-pout + the ctx argument) and calls the agent's
  // __rkTransitionCustom hook every boundary frame. Without a hook the
  // agent's own overlay HTML/CSS simply fades through (a safety net, not a
  // style). When no boundary is active the stage is reset to a strict
  // identity so nothing from a transition leaks into the scene.
  let trActive = false;
  const trCtx = (cfg, pinNow, poutNow, entering) => ({
    pin: pinNow, pout: poutNow, entering: entering,
    scene: RK.scene, duration: cfg ? cfg.duration : 0,
    data: (cfg && cfg.data) || {},
    // live emotion mood at this moment (rk.emotion below)
    emotion: { label: emotion.label, hue: emotion.hue,
               energy: emotion.energy, valence: emotion.valence },
    ease: _ez, EASE: EASE, sentence: sentence, t: RK.t,
  });
  window.__rkTransition = (cfgIn, cfgOut, pinNow, poutNow) => {
    const el = document.getElementById('rk-scene');
    const overlayEl = document.getElementById('rk-transition');
    if (!el) return;
    const entering = !(poutNow > 0);
    const cfg = entering ? cfgIn : cfgOut;
    try {
      document.documentElement.style.setProperty('--rk-pin', String(pinNow));
      document.documentElement.style.setProperty('--rk-pout', String(poutNow));
    } catch (e) {}
    const active = !!cfg && (pinNow < 1 - 1e-9 || poutNow > 1e-9);
    if (!active) {
      if (trActive) {
        trActive = false;
        if (typeof window.__rkTransitionCustom === 'function') {
          try { window.__rkTransitionCustom(1, 0, el, overlayEl, trCtx(cfg, 1, 0, true)); } catch (e) { console.error(e); }
        }
        trStyles(el, overlayEl, {});
        if (overlayEl) overlayEl.style.opacity = '0';
        window.__rkSetFade(0);
      }
      return;
    }
    trActive = true;
    if (typeof window.__rkTransitionCustom === 'function') {
      if (overlayEl) overlayEl.style.opacity = '1';
      try { window.__rkTransitionCustom(pinNow, poutNow, el, overlayEl, trCtx(cfg, pinNow, poutNow, entering)); } catch (e) { console.error(e); }
      return;
    }
    // No hook: fade the agent's overlay in/out so authored HTML/CSS alone
    // still reads as an entrance/exit (safety net, not a style).
    window.__rkSetFade(Math.max(1 - pinNow, poutNow));
  };

  // ---- v6: beat sync (scene-local caption cues) + audio reactivity ------
  // CUES: [{s, e, m (markup), text, sentence, sentences, w: [[s,e], ...]}]
  // in scene-local seconds. v7 adds the sentence layer on top: cues never
  // cross a sentence boundary, so sentences are first-class events the
  // visuals can follow (rk.sentence, --rk-sentence, __rkSentenceHook).
  const CUES = INIT.cues || [];
  const TR = INIT.tr || null;
  const TRO = INIT.tro || null;
  let lastCue = -2, lastWord = -2, lastBeatCue = -2;

  function cueIndexAt(t) {
    let lo = 0, hi = CUES.length - 1, found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (CUES[mid].e <= t) lo = mid + 1;
      else if (CUES[mid].s > t) hi = mid - 1;
      else { found = mid; break; }
    }
    return found;
  }
  function wordIndexAt(cue, t) {
    const ws = cue.w || [];
    for (let i = 0; i < ws.length; i++) if (ws[i][0] <= t && t < ws[i][1]) return i;
    return -1;
  }

  // Audio band envelope written by prepare as bundle/audio-bands.js.
  const AUD = (window.__RK_AUDIO && window.__RK_AUDIO.b) ? window.__RK_AUDIO : null;
  const audioData = AUD ? Uint8Array.from(atob(AUD.d), (c) => c.charCodeAt(0)) : null;
  const audioStride = AUD ? AUD.b + 1 : 0;
  const audioRate = AUD ? AUD.f : 0;

  function audioRow(t) {
    if (!audioData) return null;
    const rows = audioData.length / audioStride;
    const x = Math.max(0, Math.min(rows - 1e-6, t * audioRate));
    const i = Math.floor(x), frac = x - i;
    const a = i, b = Math.min(rows - 1, i + 1);
    const out = new Float64Array(audioStride);
    for (let k = 0; k < audioStride; k++) {
      out[k] = (audioData[a * audioStride + k] * (1 - frac) + audioData[b * audioStride + k] * frac) / 255;
    }
    return out;
  }

  // Live audio-reactivity API on window.__RK; t is scene-local seconds and
  // defaults to the current frame time. bands() returns `count` values 0..1.
  RK.audio = {
    count: AUD ? AUD.b : 0,
    rate: AUD ? AUD.f : 0,
    level: (t) => {
      const r = audioRow((INIT.start || 0) + (t === undefined ? RK.t : t));
      return r ? r[0] : 0;
    },
    bands: (t) => {
      if (!AUD) return [];
      const r = audioRow((INIT.start || 0) + (t === undefined ? RK.t : t));
      if (!r) return [];
      const out = [];
      for (let k = 1; k <= AUD.b; k++) out.push(r[k]);
      return out;
    },
  };

  const varCache = {};
  function setVar(name, value) {
    const v = String(value);
    if (varCache[name] === v) return;
    varCache[name] = v;
    try { document.documentElement.style.setProperty(name, v); } catch (e) {}
  }

  const beat = { index: -1, count: CUES.length, text: '', word: '', wordIndex: -1, progress: 0, wordProgress: 0 };
  RK.beat = beat;

  function syncBeat(t, ci) {
    const cue = ci >= 0 ? CUES[ci] : null;
    beat.index = ci;
    if (cue) {
      const span = Math.max(1e-6, cue.e - cue.s);
      beat.progress = Math.max(0, Math.min(1, (t - cue.s) / span));
      beat.text = cue.text || '';
      const wi = wordIndexAt(cue, t);
      beat.wordIndex = wi;
      if (wi >= 0) {
        const w = cue.w[wi];
        beat.word = (cue.wordsText && cue.wordsText[wi]) || '';
        beat.wordProgress = Math.max(0, Math.min(1, (t - w[0]) / Math.max(1e-6, w[1] - w[0])));
      } else {
        beat.word = '';
        beat.wordProgress = 0;
      }
    } else {
      beat.progress = 0; beat.text = ''; beat.wordIndex = -1; beat.word = ''; beat.wordProgress = 0;
    }
    if (ci !== lastBeatCue) {
      lastBeatCue = ci;
      if (typeof window.__rkBeatHook === 'function') {
        try { window.__rkBeatHook(ci, beat); } catch (e) { console.error(e); }
      }
    }
  }

  // ---- v7: sentence layer ----------------------------------------------
  // Sentences are merged from the cues (cues never cross a sentence
  // boundary, so consecutive cues with the same sentence index form one
  // sentence). Between sentences the previous one stays active: the visual
  // for sentence i persists until sentence i+1 starts speaking, which is
  // exactly the "picture follows the script" contract.
  const SENT = [];
  for (const c of CUES) {
    const si = c.sentence === undefined ? (SENT.length ? SENT[SENT.length - 1].index + 1 : 0) : c.sentence;
    const last = SENT[SENT.length - 1];
    if (!last || last.index !== si) {
      SENT.push({ index: si, s: c.s, e: c.e, text: (c.text || '') });
    } else {
      last.e = Math.max(last.e, c.e);
      if (c.text) last.text = last.text ? last.text + ' ' + c.text : c.text;
    }
  }

  function strHash(s) {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  const sentence = {
    index: -1, count: SENT.length, text: '', progress: 0,
    first: false, last: false, hue: 0, start: 0, end: 0, wordCount: 0,
  };
  RK.sentence = sentence;

  function syncSentence(t) {
    let si = -1, sStart = 0, sEnd = 0, sText = '';
    for (let i = 0; i < SENT.length; i++) {
      if (SENT[i].s <= t + 1e-6) { si = i; sStart = SENT[i].s; sEnd = SENT[i].e; sText = SENT[i].text; }
      else break;
    }
    if (si !== sentence.index) {
      sentence.index = si;
      sentence.text = sText;
      sentence.first = si === 0;
      sentence.last = si === SENT.length - 1;
      sentence.hue = strHash((RK.scene || '') + '|' + sText) % 360;
      sentence.wordCount = sText ? sText.split(/\s+/).filter(Boolean).length : 0;
      sentence.count = SENT.length;
      if (typeof window.__rkSentenceHook === 'function') {
        try { window.__rkSentenceHook(si, sentence); } catch (e) { console.error(e); }
      }
    }
    sentence.start = sStart;
    sentence.end = sEnd;
    sentence.progress = si >= 0 && sEnd > sStart
      ? Math.max(0, Math.min(1, (t - sStart) / (sEnd - sStart)))
      : 0;
  }

  // ---- v8: the emotion layer (28-emotion go_emotions model) ------------
  // prepare scores every script sentence with SamLowe/roberta-base-go_
  // emotions (ONNX, keyless) and ships the per-sentence moods in INIT.
  // emotions. moods[i] matches sentence i of THIS scene; the visual can
  // follow the mood with zero agent code (CSS vars) or read rk.emotion
  // for full control. When the model is unavailable (available=false)
  // everything falls back to the neutral mood - no render ever blocks.
  const EMO = INIT.emotions || null;
  const EMO_MOODS = (EMO && EMO.moods) || [];
  const EMO_NEUTRAL = { label: 'neutral', hue: 200, energy: 0.4, valence: 0, scores: null };
  function emoRow(i) {
    if (i < 0) return null;
    if (!EMO_MOODS.length) return EMO_NEUTRAL;
    return EMO_MOODS[Math.min(i, EMO_MOODS.length - 1)] || EMO_NEUTRAL;
  }
  const emotion = {
    available: !!(EMO && EMO.available), index: -1, label: 'neutral',
    hue: 200, energy: 0.4, valence: 0,
    arc: (EMO && EMO.arc) || [], model: (EMO && EMO.model) || '',
    scores: null,
    score: (label) => {
      const row = emoRow(emotion.index);
      return row && row.scores ? (row.scores[label] || 0) : 0;
    },
    top: (k) => {
      const row = emoRow(emotion.index);
      if (!row || !row.scores) return [];
      return Object.keys(row.scores)
        .map((l) => ({ label: l, score: row.scores[l] }))
        .sort((a, b) => b.score - a.score)
        .slice(0, k || 3);
    },
  };
  RK.emotion = emotion;

  function syncEmotion() {
    const want = sentence.index >= 0 || !SENT.length ? Math.max(0, sentence.index) : -1;
    const row = emoRow(want);
    if (row && (row.label !== emotion.label || want !== emotion.index)) {
      emotion.index = want;
      emotion.label = row.label;
      emotion.hue = row.hue !== undefined ? row.hue : 200;
      emotion.energy = row.energy !== undefined ? row.energy : 0.4;
      emotion.valence = row.valence !== undefined ? row.valence : 0;
      emotion.scores = row.scores || null;
      if (typeof window.__rkEmotionHook === 'function') {
        try { window.__rkEmotionHook(emotion.index, emotion); } catch (e) { console.error(e); }
      }
    }
  }

  // ---- v7: beatSwap - one visual per sentence, zero agent timing code ----
  // rk.beatSwap(container, opts) shows the container's children one per
  // sentence with deterministic enter/exit motion. Pure CSS authors can use
  // <div data-rk-swap="zoom"> (or JSON opts) instead - auto-registered on
  // the first frame, so plain HTML scenes change with every sentence too.
  const SWAPS = [];
  let swapsInited = false;
  const SWAP_DIRS = ['bottom', 'top', 'left', 'right', 'zoom', 'flip'];

  function swapEnter(o, k, e) {
    const inv = 1 - e;
    const d = o.from;
    if (d === 'random') {
      o.from = SWAP_DIRS[strHash((o.key || '') + '#' + k) % SWAP_DIRS.length];
      return swapEnter(o, k, e);
    }
    switch (d) {
      case 'top': return 'translateY(' + (-70 * inv) + 'px)';
      case 'bottom': return 'translateY(' + (70 * inv) + 'px)';
      case 'left': return 'translateX(' + (-90 * inv) + 'px)';
      case 'right': return 'translateX(' + (90 * inv) + 'px)';
      case 'zoom': return 'scale(' + (0.82 + 0.18 * e) + ')';
      case 'flip': return 'perspective(900px) rotateX(' + (-55 * inv) + 'deg)';
      default: return 'none';
    }
  }
  function swapExit(o, k, x) {
    switch (o.to) {
      case 'top': return 'translateY(' + (-70 * x) + 'px)';
      case 'bottom': return 'translateY(' + (70 * x) + 'px)';
      case 'left': return 'translateX(' + (-90 * x) + 'px)';
      case 'right': return 'translateX(' + (90 * x) + 'px)';
      case 'zoom': return 'scale(' + (1 - 0.18 * x) + ')';
      case 'flip': return 'perspective(900px) rotateX(' + (55 * x) + 'deg)';
      default: return 'none';
    }
  }

  function registerSwap(container, els, opts) {
    if (!els || !els.length || SWAPS.some((g) => g.container === container)) return;
    const o = Object.assign(
      { from: 'bottom', to: 'top', ease: 'outCubic', easeOut: 'inQuad', dur: 0.55, exitDur: 0.4, layout: true },
      opts || {},
    );
    o.key = (container && container.id) || ('g' + SWAPS.length);
    if (o.layout && container) {
      try {
        const cs = getComputedStyle(container);
        if (cs.position === 'static') {
          // A static container whose children go position:absolute collapses
          // to ZERO height (the children leave the flow), and each panel then
          // centers its grid content into a 0px track pinned at the top edge.
          // Fill the stage instead: the container becomes an overlay the size
          // of the scene, so every panel is a full-frame stage layer.
          container.style.position = 'absolute';
          container.style.inset = '0';
        }
        els.forEach((el) => { el.style.position = 'absolute'; el.style.inset = '0'; });
      } catch (e) {}
    }
    SWAPS.push({ container: container, els: els, o: o, lastActive: -1 });
  }

  window.rkBeatSwap = (target, opts) => {
    if (!target) return;
    let container = null;
    if (typeof target === 'string') container = document.querySelector(target);
    else if (target && target.nodeType === 1) container = target;
    if (!container) return;
    registerSwap(container, Array.prototype.slice.call(container.children || []), opts);
  };

  function initAutoSwaps() {
    swapsInited = true;
    try {
      document.querySelectorAll('[data-rk-swap]').forEach((c) => {
        const v = (c.getAttribute('data-rk-swap') || '').trim();
        let opts = {};
        if (v) {
          if (v[0] === '{') { try { opts = JSON.parse(v); } catch (e) {} }
          else opts.from = v;
        }
        registerSwap(c, Array.prototype.slice.call(c.children || []), opts);
      });
    } catch (e) {}
  }

  function updateSwaps(t) {
    if (!SWAPS.length) return;
    let slot = sentence.index, sStart = sentence.start;
    const preRoll = slot < 0 && SENT.length;   // before the first word: show panel 0
    if (preRoll) { slot = 0; sStart = -1e9; }
    for (let g = 0; g < SWAPS.length; g++) {
      const grp = SWAPS[g];
      const n = grp.els.length;
      if (!n) continue;
      let active, start;
      if (SENT.length) {
        active = ((slot % n) + n) % n;
        start = sStart;
      } else if (RK.duration > 0) {
        // silent scene: cycle the panels evenly across the scene duration
        const per = RK.duration / n;
        const idx = Math.min(n - 1, Math.floor(t / Math.max(1e-6, per)));
        active = idx; start = idx * per;
      } else {
        active = 0; start = 0;
      }
      const dt = t - start;
      for (let k = 0; k < n; k++) {
        const el = grp.els[k];
        let opacity = 0, tf = 'none', z = 0;
        if (k === active) {
          const e = _ez(grp.o.ease, dt / grp.o.dur);
          opacity = e; tf = swapEnter(grp.o, k, e); z = 2;
        } else if (k === grp.lastActive && dt < grp.o.exitDur && dt >= 0) {
          const xx = _ez(grp.o.easeOut, dt / grp.o.exitDur);
          opacity = 1 - xx; tf = swapExit(grp.o, k, xx); z = 1;
        }
        if (opacity <= 0.001) {
          el.style.visibility = 'hidden';
        } else {
          el.style.visibility = 'visible';
          el.style.opacity = String(opacity);
          el.style.transform = tf;
        }
        el.style.zIndex = String(z);
      }
      grp.lastActive = active;
    }
  }

  // Read-only runtime diagnostics (also used by CI probes): never mutates.
  window.__rkDiag = () => ({
    t: RK.t, sw: SWAPS.length, si: sentence.index, ss: sentence.start,
    sn: sentence.count,
    vis: SWAPS.map((g) => g.els.map((e) => e.style.visibility || '?').join('|')).join('#'),
  });

  window.__rkFrame = (t, tc, pin, pout) => {
    window.__rkSeek(t);
    // captions: cue times are scene-local, exactly like the old Python loop
    const ci = cueIndexAt(t);
    if (ci !== lastCue) {
      if (ci >= 0) window.__rkSetCaption(CUES[ci].m);
      else window.__rkSetCaption('');
      lastCue = ci;
    }
    const wi = ci >= 0 ? wordIndexAt(CUES[ci], t) : -1;
    if (wi !== lastWord) {
      window.__rkSetActiveWord(wi);
      lastWord = wi;
    }
    if (TR || TRO) window.__rkTransition(TR, TRO, pin, pout);
    // beat sync
    syncBeat(t, ci);
    setVar('--rk-cue', String(ci));
    setVar('--rk-beat', beat.progress.toFixed(4));
    setVar('--rk-word', String(beat.wordIndex));
    setVar('--rk-wordp', beat.wordProgress.toFixed(4));
    // v7: sentence sync + per-sentence visual swaps
    syncSentence(t);
    if (!swapsInited) initAutoSwaps();
    updateSwaps(t);
    // v8.1: the motion-design layer (camera, choreography, kinetic type,
    // particles, parallax, life floor). Guarded: stages built before the
    // module (or with it disabled) keep rendering exactly as before.
    if (window.__rkMotionTick) {
      try { window.__rkMotionTick(t); } catch (e) { console.error(e); }
    }
    // v9.5: the ambient depth floor (mood-reactive light, vignette, grain)
    if (window.__rkAmbientTick) {
      try { window.__rkAmbientTick(t); } catch (e) { console.error(e); }
    }
    setVar('--rk-sentence', String(sentence.index));
    setVar('--rk-sentences', String(sentence.count));
    setVar('--rk-sp', sentence.progress.toFixed(4));
    setVar('--rk-shue', String(sentence.hue));
    // v8: emotion follows the sentence (hue/energy/valence CSS vars)
    syncEmotion();
    setVar('--rk-emo', String(emotion.index));
    setVar('--rk-emo-hue', String(emotion.hue));
    setVar('--rk-emo-energy', emotion.energy.toFixed(4));
    setVar('--rk-emo-valence', emotion.valence.toFixed(4));
    // audio reactivity (global time)
    if (audioData) {
      const row = audioRow(tc);
      if (row) {
        let bass = 0, mid = 0, high = 0;
        const nb = AUD.b;
        const b1 = Math.max(1, Math.floor(nb / 3)), b2 = Math.max(b1 + 1, Math.floor((2 * nb) / 3));
        for (let k = 1; k <= nb; k++) {
          if (k <= b1) bass += row[k];
          else if (k <= b2) mid += row[k];
          else high += row[k];
        }
        setVar('--rk-a-level', row[0].toFixed(4));
        setVar('--rk-a-bass', (bass / b1).toFixed(4));
        setVar('--rk-a-mid', (mid / (b2 - b1)).toFixed(4));
        setVar('--rk-a-high', (high / (nb - b2)).toFixed(4));
      }
    }
    return RK.t;
  };

  window.rk = {
    t: 0, frame: 0, fps: RK.fps, duration: RK.duration,
    scene: RK.scene, data: RK.data, project: RK.project, images: RK.images,
    sentence: sentence,
    emotion: emotion,
    beatSwap: window.rkBeatSwap,
  };
  window.addEventListener('error', (e) => {
    RK.error = (e.error && e.error.stack) ? String(e.error.stack) : String(e.message || 'script error');
    window.__rkError = RK.error;
  });
  window.addEventListener('unhandledrejection', (e) => {
    RK.error = String((e.reason && e.reason.stack) || e.reason || 'promise rejection');
    window.__rkError = RK.error;
  });
})();
"""

# RKFX: the built-in creative library. Everything is a pure function of time,
# so it is fully deterministic. Injected into every scene and graphic stage.
RKFX_JS = r"""
(() => {
  const rk = window.rk;
  if (!rk) return;
  const FX = {};

  // ------------------------------------------------------------- math utils
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const smoothstep = (t, e0 = 0, e1 = 1) => {
    const x = clamp((t - e0) / (e1 - e0 || 1e-9));
    return x * x * (3 - 2 * x);
  };
  const map = (v, a0, a1, b0, b1) => b0 + (clamp((v - a0) / (a1 - a0 || 1e-9)) * (b1 - b0));

  // ---------------------------------------------------------------- easing
  const PI = Math.PI;
  const E = {
    linear: (t) => t,
    inQuad: (t) => t * t,
    outQuad: (t) => 1 - (1 - t) * (1 - t),
    inOutQuad: (t) => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t)),
    inCubic: (t) => t * t * t,
    outCubic: (t) => 1 - Math.pow(1 - t, 3),
    inOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    inQuart: (t) => t * t * t * t,
    outQuart: (t) => 1 - Math.pow(1 - t, 4),
    inExpo: (t) => (t <= 0 ? 0 : Math.pow(2, 10 * t - 10)),
    outExpo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
    inSine: (t) => 1 - Math.cos((t * PI) / 2),
    outSine: (t) => Math.sin((t * PI) / 2),
    inOutSine: (t) => -(Math.cos(PI * t) - 1) / 2,
    inBack: (t) => 2.70158 * t * t * t - 1.70158 * t * t,
    outBack: (t) => 1 + 2.70158 * Math.pow(t - 1, 3) + 1.70158 * Math.pow(t - 1, 2),
    outElastic: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * ((2 * PI) / 3)) + 1),
    outBounce: (t) => {
      const n = 7.5625, d = 2.75;
      if (t < 1 / d) return n * t * t;
      if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75;
      if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375;
      return n * (t -= 2.625 / d) * t + 0.984375;
    },
  };
  const ease = (name, t) => (E[name] || E.linear)(clamp(t));

  // --------------------------------------------------- keyframe tracks
  // points: [[time, value], ...] sorted by time; value may be a number or an
  // array (each element is interpolated). ease: name or per-segment array.
  const lerpVal = (a, b, t) => (Array.isArray(a) ? a.map((x, i) => lerp(x, b[i], t)) : lerp(a, b, t));
  function track(points, t, ez) {
    if (!points || !points.length) return 0;
    if (t <= points[0][0]) return points[0][1];
    const last = points[points.length - 1];
    if (t >= last[0]) return last[1];
    let i = 0;
    while (i < points.length - 2 && points[i + 1][0] <= t) i++;
    const [t0, v0] = points[i];
    const [t1, v1] = points[i + 1];
    const span = t1 - t0 || 1e-9;
    const seg = clamp((t - t0) / span);
    const name = Array.isArray(ez) ? (ez[i] || 'linear') : (ez || 'linear');
    return lerpVal(v0, v1, ease(name, seg));
  }

  // ------------------------------------------------------------- springs
  // Analytic underdamped spring: a pure function of time, no state.
  function spring(t, from = 0, to = 1, opts) {
    const o = opts || {};
    const w0 = 2 * PI * (o.frequency || 1.1);
    const zeta = clamp(o.damping === undefined ? 0.5 : o.damping, 0.01, 1);
    const d = to - from;
    if (t <= 0) return from;
    if (zeta >= 0.999) {
      const e = Math.exp(-w0 * t);
      return to - d * e * (1 + w0 * t);
    }
    const wd = w0 * Math.sqrt(1 - zeta * zeta);
    const e = Math.exp(-zeta * w0 * t);
    return to - d * (e * Math.cos(wd * t) + ((zeta * w0) / wd) * e * Math.sin(wd * t));
  }

  // --------------------------------------------- deterministic noise/rng
  function hash2(i, j) {
    let h = (i | 0) * 374761393 + (j | 0) * 668265263;
    h = (h ^ (h >>> 13)) * 1274126177;
    h = h ^ (h >>> 16);
    return (h >>> 0) / 4294967295;
  }
  const fade = (t) => t * t * (3 - 2 * t);
  function noise1(x, seed = 0) {
    const i = Math.floor(x), f = x - i;
    return lerp(hash2(i, seed), hash2(i + 1, seed), fade(f)) * 2 - 1;
  }
  function noise2(x, y, seed = 0) {
    const xi = Math.floor(x), yi = Math.floor(y);
    const xf = fade(x - xi), yf = fade(y - yi);
    const a = hash2(xi + yi * 57, seed), b = hash2(xi + 1 + yi * 57, seed);
    const c = hash2(xi + (yi + 1) * 57, seed), d = hash2(xi + 1 + (yi + 1) * 57, seed);
    return (lerp(lerp(a, b, xf), lerp(c, d, xf), yf) * 2 - 1);
  }
  function fbm(x, octaves = 3, seed = 0) {
    let v = 0, amp = 0.5, f = 1;
    for (let i = 0; i < octaves; i++) { v += amp * noise1(x * f, seed + i); amp *= 0.5; f *= 2; }
    return v;
  }
  function rng(seed = 1) {
    let a = (seed | 0) || 1;
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // ---------------------------------------------------------------- colors
  const hsl = (h, s, l) => `hsl(${h} ${clamp(s, 0, 100)}% ${clamp(l, 0, 100)}%)`;
  const hexToRgb = (hex) => {
    let h = hex.replace('#', '');
    if (h.length === 3) h = h.split('').map((c) => c + c).join('');
    const n = parseInt(h, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  };
  function lerpColor(a, b, t) {
    const A = hexToRgb(a), B = hexToRgb(b);
    return `rgb(${Math.round(lerp(A[0], B[0], t))} ${Math.round(lerp(A[1], B[1], t))} ${Math.round(lerp(A[2], B[2], t))})`;
  }

  // ------------------------------------------------------------- vec3/mat4
  const v3 = {
    make: (x = 0, y = 0, z = 0) => [x, y, z],
    add: (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]],
    sub: (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]],
    scale: (a, s) => [a[0] * s, a[1] * s, a[2] * s],
    dot: (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2],
    cross: (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]],
    len: (a) => Math.hypot(a[0], a[1], a[2]),
    norm: (a) => { const l = v3.len(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; },
  };
  const m4 = {
    ident: () => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1],
    mul: (a, b) => {
      const o = new Array(16);
      for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
        o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
      }
      return o;
    },
    perspective: (fovyRad, aspect, near = 0.1, far = 100) => {
      const f = 1 / Math.tan(fovyRad / 2);
      const nf = 1 / (near - far);
      return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0];
    },
    translate: (x, y, z) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1],
    rotX: (r) => { const c = Math.cos(r), s = Math.sin(r); return [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]; },
    rotY: (r) => { const c = Math.cos(r), s = Math.sin(r); return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]; },
    rotZ: (r) => { const c = Math.cos(r), s = Math.sin(r); return [c, s, 0, 0, -s, c, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]; },
    apply: (m, v) => {
      const w = m[3] * v[0] + m[7] * v[1] + m[11] * v[2] + m[15];
      return [
        m[0] * v[0] + m[4] * v[1] + m[8] * v[2] + m[12],
        m[1] * v[0] + m[5] * v[1] + m[9] * v[2] + m[13],
        m[2] * v[0] + m[6] * v[1] + m[10] * v[2] + m[14],
        w,
      ];
    },
    // project a world point through a viewProj matrix to pixel space
    project: (p, viewProj, w, h) => {
      const c = m4.apply(viewProj, [p[0], p[1], p[2], 1]);
      if (c[3] <= 0) return { x: 0, y: 0, z: 1, scale: 0, visible: false };
      const ndcX = c[0] / c[3], ndcY = c[1] / c[3];
      return {
        x: (ndcX * 0.5 + 0.5) * w,
        y: (0.5 - ndcY * 0.5) * h,
        z: c[3],
        scale: 1 / c[3],
        visible: ndcX > -1.5 && ndcX < 1.5 && ndcY > -1.5 && ndcY < 1.5,
      };
    },
  };

  // ---------------------------------------------------------------- bones
  // 2D rig: bones = [{id, parent, len, rest}] (angles in degrees; parent is a
  // bone id or -1). pose = {boneId: number | [[t, deg], ...] | {track, ease}}.
  // Returns joints: [{id, parent, x, y, angle, tx, ty}] with the root at 0,0.
  function rig2d(bones, pose, t) {
    const byId = {};
    bones.forEach((b) => { byId[b.id] = b; });
    const out = [];
    const solving = new Set();
    const solve = (bone) => {
      const rec = out.find((o) => o.id === bone.id);
      if (rec) return rec;
      if (solving.has(bone.id)) return { id: bone.id, x: 0, y: 0, angle: 0, tx: 0, ty: 0 }; // cycle guard
      solving.add(bone.id);
      const parent = bone.parent && bone.parent !== -1 ? solve(byId[bone.parent]) : { x: 0, y: 0, angle: 0, tx: 0, ty: 0 };
      const p = pose ? pose[bone.id] : 0;
      let local;
      if (Array.isArray(p) && p.length && Array.isArray(p[0])) local = track(p, t);
      else if (p && p.track) local = track(p.track, t, p.ease);
      else local = typeof p === 'number' ? p : 0;
      const angle = parent.angle + (bone.rest || 0) + local;
      const rad = (angle * PI) / 180;
      const rec2 = {
        id: bone.id, parent: bone.parent,
        // this joint's origin is the parent's tip
        x: parent.tx, y: parent.ty, angle,
        tx: parent.tx + Math.cos(rad) * (bone.len || 0),
        ty: parent.ty + Math.sin(rad) * (bone.len || 0),
      };
      out.push(rec2);
      solving.delete(bone.id);
      return rec2;
    };
    bones.forEach(solve);
    return out;
  }
  // pose a DOM element as a bone segment (transform-origin should be 0 0).
  function pose(el, joint, opts) {
    if (!el) return;
    const o = opts || {};
    const x = o.offset ? joint.x + o.offset[0] : joint.x;
    const y = o.offset ? joint.y + o.offset[1] : joint.y;
    el.style.transform = `translate(${x}px, ${y}px) rotate(${joint.angle}deg)`;
  }

  // 3D rig: bones = [{id, parent, len, rest: [rx, ry, rz] degrees}].
  // pose = {boneId: [trackX, trackY, trackZ]} (each a track/number, radians
  // are fine too). Returns [{id, mat, pos, tip, parent}] in world space.
  function rig3d(bones, pose, t) {
    const byId = {};
    bones.forEach((b) => { byId[b.id] = b; });
    const out = [];
    const solving = new Set();
    const asTrack = (p) => {
      if (Array.isArray(p) && p.length && Array.isArray(p[0])) return track(p, t);
      if (p && p.track) return track(p.track, t, p.ease);
      return typeof p === 'number' ? p : 0;
    };
    const solve = (bone) => {
      const rec = out.find((o) => o.id === bone.id);
      if (rec) return rec;
      if (solving.has(bone.id)) {
        return { id: bone.id, mat: m4.ident(), pos: [0, 0, 0], len0: bone.len || 0, tip: [0, bone.len || 0, 0], parent: bone.parent };
      }
      solving.add(bone.id);
      const parent = bone.parent && bone.parent !== -1 ? solve(byId[bone.parent]) : null;
      const p = pose ? (pose[bone.id] || [0, 0, 0]) : [0, 0, 0];
      const rx = asTrack(p[0]), ry = asTrack(p[1]), rz = asTrack(p[2]);
      const rest = bone.rest || [0, 0, 0];
      let local = m4.mul(m4.rotX((rest[0] * PI) / 180 + rx), m4.rotY((rest[1] * PI) / 180 + ry));
      local = m4.mul(local, m4.rotZ((rest[2] * PI) / 180 + rz));
      // World(b) = World(parent) * T(0, len(parent), 0) * R(b): the bone's
      // origin sits at its parent's tip and rotates from there.
      const world = parent
        ? m4.mul(m4.mul(parent.mat, m4.translate(0, parent.len0, 0)), local)
        : local;
      const pos = parent ? m4.apply(parent.mat, [0, parent.len0, 0]) : [0, 0, 0, 1];
      const rec2 = {
        id: bone.id, parent: bone.parent, mat: world, pos: [pos[0], pos[1], pos[2]],
        len0: bone.len || 0,
        tip: m4.apply(world, [0, bone.len || 0, 0]).slice(0, 3),
      };
      out.push(rec2);
      solving.delete(bone.id);
      return rec2;
    };
    bones.forEach(solve);
    return out;
  }

  // --------------------------------------------------------- export to rk
  FX.clamp = clamp; FX.lerp = lerp; FX.smoothstep = smoothstep; FX.map = map;
  FX.easing = E; FX.ease = ease; FX.track = track; FX.spring = spring;
  FX.noise = noise1; FX.noise2 = noise2; FX.fbm = fbm; FX.hash = hash2; FX.rng = rng;
  FX.hsl = hsl; FX.lerpColor = lerpColor;
  FX.v3 = v3; FX.mat4 = m4;
  FX.rig2d = rig2d; FX.rig3d = rig3d; FX.pose = pose;
  Object.assign(rk, FX);

  // ------------------------------------------------------ beat + audio API
  // Live objects maintained per frame by the engine (__rkFrame); zero when
  // there is no narration. rk.beat.index is -1 between cues; rk.sentence is
  // the v7 sentence layer (index/count/text/progress/first/last/hue).
  rk.beat = (window.__RK && window.__RK.beat) ||
    { index: -1, count: 0, text: '', word: '', wordIndex: -1, progress: 0, wordProgress: 0 };
  rk.sentence = (window.__RK && window.__RK.sentence) ||
    { index: -1, count: 0, text: '', progress: 0, first: false, last: false, hue: 0, start: 0, end: 0, wordCount: 0 };
  rk.audio = (window.__RK && window.__RK.audio) || { count: 0, rate: 0, level: () => 0, bands: () => [] };
  rk.beatSwap = (window.rkBeatSwap) || ((target, opts) => {});
  rk.emotion = (window.__RK && window.__RK.emotion) ||
    { available: false, index: -1, label: 'neutral', hue: 200, energy: 0.4, valence: 0, arc: [], model: '', scores: null, score: () => 0, top: () => [] };
  window.rkfx = rk;
})();
"""

# RKV v8: the visual construction kit. Two pure-JS tools injected into every
# scene alongside RKFX: rk.vec (SVG paths, shapes, gradients, organic noise
# warps - the drawing primitives) and rk.human (a parametric posable figure
# built on the v6 rig2d bones). Nothing here draws anything by itself and no
# look is imposed: they are construction tools like rk.rig2d, the agent
# composes every pixel. See docs/VISUALS.md + renderkit_visual_cookbook.
RKV_JS = r"""
(() => {
  const rk = window.rk;
  if (!rk) return;
  const V = {};

  // ------------------------------------------------------------------ svg
  // vec.svg(mount, {w, h, defs}) -> {root, g(name?), el(tag, attrs, ...children)}
  // mount: CSS selector, Element or null (orphan root the agent appends).
  V.svg = (mount, o) => {
    o = o || {};
    const SW = (window.__RK && window.__RK.project && window.__RK.project.width) || 1920;
    const SH = (window.__RK && window.__RK.project && window.__RK.project.height) || 1080;
    const w = o.w || SW;
    const h = o.h || SH;
    const root = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    V.attrs(root, {
      viewBox: '0 0 ' + w + ' ' + h,
      width: o.w || '100%', height: o.h || '100%',
      preserveAspectRatio: o.fit || 'xMidYMid slice',
    });
    if (o.id) root.id = o.id;
    if (o.style) root.style.cssText = o.style;
    const defs = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    root.appendChild(defs);
    const api = {
      root: root, defs: defs, w: w, h: h,
      g: (name) => {
        const e = document.createElementNS('http://www.w3.org/2000/svg', 'g');
        if (name) e.setAttribute('class', String(name));
        root.appendChild(e);
        return e;
      },
      el: (tag, attrs) => {
        const e = document.createElementNS('http://www.w3.org/2000/svg', tag);
        if (attrs) V.attrs(e, attrs);
        return e;
      },
    };
    if (mount) {
      const host = typeof mount === 'string' ? document.querySelector(mount) : mount;
      if (host) host.appendChild(root);
    }
    return api;
  };

  // vec.attrs(el, {attr: value | array | null(to remove)})
  V.attrs = (el, obj) => {
    for (const k in obj) {
      const v = obj[k];
      if (v === null || v === undefined) { el.removeAttribute(k); continue; }
      el.setAttribute(k, Array.isArray(v) ? v.join(' ') : String(v));
    }
    return el;
  };

  // ---------------------------------------------------------------- paths
  // ops: ['M',x,y] ['L',x,y] ['C',c1x,c1y,c2x,c2y,x,y] ['Q',cx,cy,x,y]
  //      ['A',rx,ry,rot,largeArc,sweep,x,y] ['Z']  (absolute commands)
  V.path = (ops) => {
    let d = '';
    for (const op of ops) {
      const c = op[0];
      if (c === 'Z') { d += 'Z'; continue; }
      d += c + op.slice(1).map((n) => (Math.round(n * 100) / 100)).join(' ') + ' ';
    }
    return (d || 'M0 0').trim();
  };
  V.roundRect = (x, y, w, h, r) => {
    r = Math.min(r || 0, Math.abs(w) / 2, Math.abs(h) / 2);
    return 'M' + (x + r) + ' ' + y +
      'h' + (w - 2 * r) + 'a' + r + ' ' + r + ' 0 0 1 ' + r + ' ' + r +
      'v' + (h - 2 * r) + 'a' + r + ' ' + r + ' 0 0 1 ' + (-r) + ' ' + r +
      'h' + -(w - 2 * r) + 'a' + r + ' ' + r + ' 0 0 1 ' + (-r) + ' ' + (-r) +
      'v' + -(h - 2 * r) + 'a' + r + ' ' + r + ' 0 0 1 ' + r + ' ' + (-r) + 'Z';
  };
  V.poly = (pts, close) => pts.map((p, i) => (i ? 'L' : 'M') + p[0] + ' ' + p[1]).join(' ') + (close ? 'Z' : '');
  V.ellipse = (cx, cy, rx, ry, rot) => {
    ry = ry === undefined ? rx : ry;
    return V.path([
      ['M', cx - rx, cy],
      ['A', rx, ry, 0, 1, 0, cx + rx, cy],
      ['A', rx, ry, 0, 1, 0, cx - rx, cy],
      ['Z'],
    ]);
  };
  // star / burst: n points between two radii
  V.star = (cx, cy, r1, r2, n, rot) => {
    n = n || 5; rot = rot || -Math.PI / 2;
    const pts = [];
    for (let i = 0; i < n * 2; i++) {
      const r = i % 2 ? r2 : r1;
      const a = rot + (i * Math.PI) / n;
      pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]);
    }
    return V.poly(pts, true);
  };
  // capsule: a thick line between two points (THE limb primitive)
  V.capsule = (x1, y1, x2, y2, r) => {
    const dx = x2 - x1, dy = y2 - y1;
    const len = Math.hypot(dx, dy);
    if (len < 1e-6) return 'M' + (x1 - r) + ' ' + y1 + 'a' + r + ' ' + r + ' 0 1 0 ' + 2 * r + ' 0a' + r + ' ' + r + ' 0 1 0 ' + -2 * r + ' 0Z';
    const ux = (-dy / len) * r, uy = (dx / len) * r;
    return V.path([
      ['M', x1 + ux, y1 + uy],
      ['L', x2 + ux, y2 + uy],
      ['A', r, r, 0, 0, 1, x2 - ux, y2 - uy],
      ['L', x1 - ux, y1 - uy],
      ['A', r, r, 0, 0, 1, x1 + ux, y1 + uy],
      ['Z'],
    ]);
  };
  // organic blob: fbm-warped circle (deterministic: same seed = same blob)
  V.blob = (cx, cy, r, o) => {
    o = o || {};
    const n = o.points || 14, wob = o.wobble === undefined ? 0.22 : o.wobble;
    const pts = [];
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2;
      const rr = r * (1 + wob * rk.fbm(Math.cos(a) * 2 + (o.seed || 0), Math.sin(a) * 2 - (o.seed || 0), 3, (o.seed || 0) + 7));
      pts.push([cx + Math.cos(a) * rr, cy + Math.sin(a) * rr]);
    }
    // smooth close through the points
    let d = 'M' + (pts[0][0] + pts[n - 1][0]) / 2 + ' ' + (pts[0][1] + pts[n - 1][1]) / 2;
    for (let i = 0; i < n; i++) {
      const p = pts[i], q = pts[(i + 1) % n];
      d += 'Q' + p[0] + ' ' + p[1] + ' ' + (p[0] + q[0]) / 2 + ' ' + (p[1] + q[1]) / 2;
    }
    return d + 'Z';
  };
  // wavy line (water, flags, squiggles)
  V.wavePath = (x1, y1, x2, y2, amp, periods, closeTo) => {
    const n = Math.max(8, 24);
    const pts = [];
    for (let i = 0; i <= n; i++) {
      const u = i / n;
      const px = x1 + (x2 - x1) * u;
      const py = y1 + (y2 - y1) * u;
      const off = Math.sin(u * Math.PI * 2 * (periods || 2)) * (amp || 10);
      pts.push([px + off * (-(y2 - y1)) / 200, py + off * ((x2 - x1)) / 200 + 0]);
    }
    return V.poly(pts, !!closeTo);
  };

  // ------------------------------------------------------------ gradients
  // vec.grad(svg, 'id', [[0,'#123'],[1,'#456']], 'userSpaceOnUse'?) -> url(#id)
  V.grad = (svgApi, id, stops, o) => {
    o = o || {};
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'linearGradient');
    V.attrs(g, { id: id, x1: o.x1 === undefined ? '0%' : o.x1, y1: o.y1 === undefined ? '0%' : o.y1, x2: o.x2 === undefined ? '100%' : o.x2, y2: o.y2 === undefined ? '100%' : o.y2, gradientUnits: o.units || 'objectBoundingBox' });
    for (const s of stops) {
      const st = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
      V.attrs(st, { offset: s[0], 'stop-color': s[1], 'stop-opacity': s[2] === undefined ? 1 : s[2] });
      g.appendChild(st);
    }
    svgApi.defs.appendChild(g);
    return 'url(#' + id + ')';
  };
  V.gradRadial = (svgApi, id, stops, o) => {
    o = o || {};
    const g = document.createElementNS('http://www.w3.org/2000/svg', 'radialGradient');
    V.attrs(g, { id: id, cx: o.cx === undefined ? '50%' : o.cx, cy: o.cy === undefined ? '50%' : o.cy, r: o.r === undefined ? '65%' : o.r, gradientUnits: o.units || 'objectBoundingBox' });
    for (const s of stops) {
      const st = document.createElementNS('http://www.w3.org/2000/svg', 'stop');
      V.attrs(st, { offset: s[0], 'stop-color': s[1], 'stop-opacity': s[2] === undefined ? 1 : s[2] });
      g.appendChild(st);
    }
    svgApi.defs.appendChild(g);
    return 'url(#' + id + ')';
  };
  // drop a built path into a group in one call
  V.add = (parent, d, o) => {
    o = o || {};
    const el = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    V.attrs(el, { d: d, fill: o.fill === undefined ? 'none' : o.fill, stroke: o.stroke || 'none', 'stroke-width': o.lw === undefined ? 0 : o.lw, 'stroke-linecap': o.cap || 'round', 'stroke-linejoin': o.join || 'round', opacity: o.op === undefined ? 1 : o.op });
    if (o.dash) el.setAttribute('stroke-dasharray', o.dash);
    if (o.tf) el.setAttribute('transform', o.tf);
    parent.appendChild(el);
    return el;
  };

  // ---------------------------------------------------------------- human
  // A parametric biped rig ON the v6 bone system - construction tooling, not
  // a preset look. The agent sets proportions, pose, and paints limbs with
  // their own style; nothing is drawn unless human.draw is called with the
  // agent's style object.
  const H = {};
  // bone lengths as fractions of total height (anatomically sane defaults;
  // every value is overridable)
  H.RIG_SPEC = {
    head: 0.13, neck: 0.05, chest: 0.16, spine: 0.12,
    upperArm: 0.16, forearm: 0.15, hand: 0.05,
    thigh: 0.24, shin: 0.22, foot: 0.06,
  };
  H.rig = (o) => {
    o = o || {};
    const height = o.height || 540;
    const spec = Object.assign({}, H.RIG_SPEC, o.proportions || {});
    const s = (k) => height * spec[k];
    // Bone tree. REST ANGLES ARE IN THE STAGE'S Y-DOWN SPACE (0 = +x/right,
    // 90 = +y/down, positive = clockwise) because that is what rig2d and
    // SVG agree on. The figure faces +x:
    //   spine  -90 = straight up | armL 130 / armR 50 = hanging A-pose
    //   legL 100 / legR 80 = standing, slight stance
    //   feet -80 relative to the shin = toes toward +x
    // Pose values ADD to these and parents compose; knee flexion is a
    // POSITIVE shin pose (heel kicks back), a curl is a NEGATIVE forearm
    // pose (hand comes up in front).
    const bones = [
      { id: 'pelvis', parent: -1, len: 0, rest: 0 },
      { id: 'spine', parent: 'pelvis', len: s('spine'), rest: -90 },
      { id: 'chest', parent: 'spine', len: s('chest'), rest: 0 },
      { id: 'neck', parent: 'chest', len: s('neck'), rest: 0 },
      { id: 'head', parent: 'neck', len: s('head'), rest: 0 },
      { id: 'armL', parent: 'chest', len: s('upperArm'), rest: 130 },
      { id: 'armR', parent: 'chest', len: s('upperArm'), rest: 50 },
      { id: 'foreL', parent: 'armL', len: s('forearm'), rest: 0 },
      { id: 'foreR', parent: 'armR', len: s('forearm'), rest: 0 },
      { id: 'handL', parent: 'foreL', len: s('hand'), rest: 0 },
      { id: 'handR', parent: 'foreR', len: s('hand'), rest: 0 },
      { id: 'legL', parent: 'pelvis', len: s('thigh'), rest: 100 },
      { id: 'legR', parent: 'pelvis', len: s('thigh'), rest: 80 },
      { id: 'shinL', parent: 'legL', len: s('shin'), rest: 0 },
      { id: 'shinR', parent: 'legR', len: s('shin'), rest: 0 },
      { id: 'footL', parent: 'shinL', len: s('foot'), rest: -80 },
      { id: 'footR', parent: 'shinR', len: s('foot'), rest: -80 },
    ];
    return {
      bones: bones, height: height,
      // pose: {boneId: deg | [[t, deg], ...]} ; o.x/o.y offset the root
      joints: (pose, t, o) => {
        const j = rk.rig2d(bones, pose || {}, t === undefined ? rk.t : t);
        const ox = (o && o.x) || 0, oy = (o && o.y) || 0;
        for (const r of j) { r.x += ox; r.tx += ox; r.y += oy; r.ty += oy; }
        return j;
      },
      byId: (joints) => {
        const m = {};
        for (const j of joints) m[j.id] = j;
        return m;
      },
    };
  };
  // Paint a figure from solved joints. style is 100% the agent's:
  // {skin, line, lw, limb:'capsule'|'line', head:'fill'|'arc', hair, face:
  //  {eyes:bool, mouth:bool}, foot, hand, layer(z-index)}
  H.draw = (svgApi, joints, style, parent) => {
    const st = style || {};
    st.h = st.h || 540;  // figure height for relative radii
    // parent (optional): a persistent group the caller clears per frame -
    // without it every call would append a NEW group to the svg root and
    // old poses would stack up.
    const root = parent || svgApi.g('rk-human');
    const m = H.byIdSafe(joints);
    const limbR = st.limbR !== undefined ? st.limbR : Math.max(5, st.h * 0.028);
    const seg = (a, b, r) => V.add(root, V.capsule(a.x, a.y, b.x, b.y, r || limbR), { fill: st.skin || '#9db2c8', op: st.op === undefined ? 1 : st.op });
    // right side first: reads as the far side; st.front re-paints it on top
    // for crossing poses (arm over the torso etc.)
    seg(m.legR, m.shinR); seg(m.shinR, m.footR);
    seg(m.armR, m.foreR); seg(m.foreR, m.handR);
    seg(m.legL, m.shinL); seg(m.shinL, m.footL);
    seg(m.pelvis, m.spine); seg(m.spine, m.chest);
    seg(m.armL, m.foreL); seg(m.foreL, m.handL);
    // head
    const hd = m.head, nk = m.neck;
    if (st.head === 'none') {
      // agent draws their own
    } else {
      const hr = (st.headR || 0.058) * st.h;
      const hx = (hd.x + hd.tx) / 2, hy = (hd.y + hd.ty) / 2;
      V.add(root, V.path([['M', hx - hr, hy], ['A', hr, hr, 0, 0, 1, hx + hr, hy], ['A', hr, hr, 0, 0, 1, hx - hr, hy], ['Z']]), { fill: st.skin || '#9db2c8', stroke: st.line || 'none', lw: st.lw || 0 });
      if (st.hair) {
        V.add(root, V.path([['M', hx - hr * 1.05, hy - hr * 0.1], ['A', hr * 1.05, hr * 1.05, 0, 0, 1, hx + hr * 1.05, hy - hr * 0.1], ['A', hr * 1.05, hr * 0.6, 0, 0, 1, hx - hr * 1.05, hy - hr * 0.1], ['Z']]), { fill: st.hair });
      }
      if (st.face) {
        const er = hr * 0.09;
        V.add(root, V.path([['M', hx - hr * 0.42 - er, hy - hr * 0.12], ['A', er, er, 0, 0, 1, hx - hr * 0.42 + er, hy - hr * 0.12], ['A', er, er, 0, 0, 1, hx - hr * 0.42 - er, hy - hr * 0.12], ['Z']]), { fill: st.faceColor || '#1c2733' });
        V.add(root, V.path([['M', hx + hr * 0.18 - er, hy - hr * 0.12], ['A', er, er, 0, 0, 1, hx + hr * 0.18 + er, hy - hr * 0.12], ['A', er, er, 0, 0, 1, hx + hr * 0.18 - er, hy - hr * 0.12], ['Z']]), { fill: st.faceColor || '#1c2733' });
        V.add(root, V.path([['M', hx - hr * 0.3, hy + hr * 0.35], ['Q', hx, hy + hr * 0.62, hx + hr * 0.3, hy + hr * 0.35]]), { stroke: st.line || '#1c2733', lw: Math.max(2, hr * 0.08), cap: 'round' });
      }
    }
    if (st.front) {
      seg(m.armR, m.foreR); seg(m.foreR, m.handR);
      seg(m.legR, m.shinR); seg(m.shinR, m.footR);
    }
    return root;
  };
  H.byIdSafe = (joints) => {
    const m = {};
    for (const j of joints) m[j.id] = j;
    return m;
  };

  // ------------------------------------------------------------- export
  Object.assign(rk, { vec: V, human: H });
})();
"""

# RKMotion (v8.1): the motion-design layer. The v8 "draw-it" release made
# every pixel code-drawn; this release makes every pixel MOVE like a
# professional edit. Like RKFX and RKV these are construction tools, not
# looks: a parametric camera, element choreography, kinetic typography,
# deterministic particles and depth parallax the AI agent composes freely.
#
# Two quality guarantees ship in the engine itself, so ALL videos improve -
# not just the ones where the agent wrote good motion code:
#
# - **Register-and-forget**: rk.motion.cam/el/stagger/text/particles/parallax
#   register once (from scene JS or the declarative scene.motion plan); the
#   frame driver applies them every frame. No per-frame bookkeeping.
# - **The life floor** (scene.motion.life, default "auto"): a scene with no
#   authored motion is never allowed to sit frozen - the engine adds a subtle
#   deterministic camera drift + ambient dust, intensity aware of the emotion
#   layer. Any authored motion (or life:"off") removes the floor; the agent
#   always owns the frame.
#
# Everything is a pure function of (t, params, seeds): deterministic,
# byte-identical rerenders and exact 60fps survive. See docs/MOTION.md.
RKM_JS = r"""
(() => {
  const rk = window.rk;
  const INIT = window.__RK_INIT || {};
  if (!rk) return;
  const M = {
    items: [],        // {kind, apply(t, camState)}
    cam: null,        // resolved camera (null = none)
    camEl: null,      // the #rk-cam wrapper
    wrapped: false,
    floor: false,    // life floor active?
    floorBlocked: false,
    started: false,
    last: { x: 0, y: 0, zoom: 1, rot: 0 },
  };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const sHash = (s) => {
    let h = 2166136261;
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  };
  const seedOf = (v) => (typeof v === 'number' && isFinite(v)) ? (v | 0)
    : sHash(String((INIT.scene || '') + '#' + (v === undefined ? '' : v)));
  const num = (v, d) => (typeof v === 'number' && isFinite(v)) ? v : d;

  // value-or-track: number | [[t,v],...] | {track, ease} | {from,to,dur,ease}.
  // Pure function of t; dolly accepts [x, y] / {x, y} pairs too.
  function vot(v, t, ease, base) {
    if (v === undefined || v === null) return base;
    if (typeof v === 'number') return v;
    if (Array.isArray(v) && v.length && Array.isArray(v[0])) return rk.track(v, t, ease);
    if (v && typeof v === 'object') {
      if (v.track) return rk.track(v.track, t, v.ease || ease);
      if (v.from !== undefined || v.to !== undefined) {
        return rk.track([[0, num(v.from, base)], [num(v.dur, 1), num(v.to, base)]], t, v.ease || ease);
      }
    }
    return base;
  }

  // ------------------------------------------------------------- the camera
  // Wraps the scene content in #rk-cam so authored transitions keep full
  // control of #rk-scene and the camera never fights them.
  function camWrap() {
    if (M.wrapped) return M.camEl;
    const scene = document.getElementById('rk-scene');
    if (!scene) return null;
    const wrapEl = document.createElement('div');
    wrapEl.id = 'rk-cam';
    wrapEl.setAttribute('style',
      'position:absolute;inset:0;transform-origin:center center;will-change:transform');
    const kids = Array.prototype.slice.call(scene.children);
    for (const k of kids) wrapEl.appendChild(k);
    scene.appendChild(wrapEl);
    M.wrapped = true;
    M.camEl = wrapEl;
    return wrapEl;
  }

  function camResolve(spec) {
    spec = spec || {};
    const dolly = spec.dolly;
    const dollyXY = (t) => {
      let x = 0, y = 0;
      if (Array.isArray(dolly) && dolly.length === 2 && typeof dolly[0] === 'number') {
        x = dolly[0]; y = dolly[1];
      } else if (dolly && typeof dolly === 'object' && !Array.isArray(dolly)
                 && dolly.track === undefined && dolly.from === undefined && !Array.isArray(dolly)) {
        x = vot(dolly.x, t, spec.ease, 0); y = vot(dolly.y, t, spec.ease, 0);
      } else if (dolly) {
        const p = vot(dolly, t, spec.ease, [0, 0]);
        if (Array.isArray(p)) { x = p[0] || 0; y = p[1] || 0; }
      }
      return [x, y];
    };
    const shake = spec.shake === undefined ? null : (typeof spec.shake === 'number' ? { amp: spec.shake } : spec.shake);
    const drift = spec.drift === undefined ? null : (typeof spec.drift === 'number' ? { amp: spec.drift } : spec.drift);
    const seed = seedOf(spec.seed === undefined ? 'cam' : spec.seed);
    return { spec, dollyXY, shake, drift, seed };
  }

  function camState(c, t) {
    const s = c.spec;
    const dxy = c.dollyXY(t);
    let x = dxy[0], y = dxy[1];
    let zoom = vot(s.zoom, t, s.ease, 1), rot = vot(s.rotate, t, s.ease, 0);
    if (c.drift) {
      const amp = num(c.drift.amp, 10), spd = num(c.drift.speed, 0.06);
      x += rk.fbm(t * spd, 3, c.seed) * amp;
      y += rk.fbm(t * spd + 57.3, 3, c.seed + 7) * amp * 0.7;
      if (c.drift.zoom) zoom *= 1 + rk.fbm(t * num(c.drift.speed, 0.06), 2, c.seed + 13) * num(c.drift.zoom, 0.01);
    }
    if (c.shake) {
      const amp = num(c.shake.amp, 1.2), spd = num(c.shake.speed, 2.4);
      x += rk.noise(t * spd, c.seed + 31) * amp;
      y += rk.noise(t * spd, c.seed + 67) * amp * 0.8;
      if (c.shake.rot) rot += rk.noise(t * spd * 0.7, c.seed + 97) * num(c.shake.rot, 0.4);
    }
    return { x, y, zoom: Math.max(0.05, zoom), rot };
  }

  // ---------------------------------------------------- element choreography
  // orderRank: how far into the wave each element sits (0..n-1), by pattern.
  function orderRanks(n, order, seed) {
    const rank = new Array(n);
    if (order === 'reverse') { for (let i = 0; i < n; i++) rank[i] = n - 1 - i; return rank; }
    if (order === 'center') {
      const mid = (n - 1) / 2;
      for (let i = 0; i < n; i++) rank[i] = Math.abs(i - mid);
      return rank;
    }
    if (order === 'edges') {
      const mid = (n - 1) / 2;
      const idx = Array.from({ length: n }, (_, i) => i);
      const outer = idx.slice().sort((a, b) => (Math.abs(b - mid) - Math.abs(a - mid)) || (a - b));
      outer.forEach((el, r) => { rank[el] = r; });
      return rank;
    }
    if (order === 'random') {
      const r = rk.rng(seed || 1);
      const perm = Array.from({ length: n }, (_, i) => i);
      for (let i = perm.length - 1; i > 0; i--) {
        const j = Math.floor(r() * (i + 1));
        const tmp = perm[i]; perm[i] = perm[j]; perm[j] = tmp;
      }
      perm.forEach((el, r2) => { rank[el] = r2; });
      return rank;
    }
    for (let i = 0; i < n; i++) rank[i] = i;
    return rank;
  }

  function resolveSel(sel) {
    if (!sel) return [];
    if (typeof sel === 'string') return Array.prototype.slice.call(document.querySelectorAll(sel));
    if (sel.nodeType === 1) return [sel];
    if (typeof sel === 'object' && sel.length !== undefined) return Array.prototype.slice.call(sel);
    return [];
  }

  // el spec: {enter:{from:{x,y,scale,rot,skew,opacity,blur}, dur, delay,
  // stagger, order, ease, spring:{frequency,damping}}, exit:{to:{...}, at,
  // dur, ease}, idle:{bob,sway,breathe,wobble}, react:{on:'word'|'cue', prop,
  // amp, frequency, damping}, origin, seed, z}
  function elItem(sel, spec, group) {
    return { kind: 'el', sel, spec: spec || {}, group: group || spec || {}, els: null, ranks: null, tried: 0 };
  }

  function elEnsure(it) {
    if (it.els) return true;
    if (it.tried > 240) return false;
    it.tried++;
    const els = resolveSel(it.sel);
    if (!els.length) return false;
    it.els = els;
    const order = it.group.order || (it.spec.enter && it.spec.enter.order) || 'linear';
    it.ranks = orderRanks(els.length, order,
      seedOf(it.group.seed === undefined ? it.sel : it.group.seed));
    return true;
  }

  const EV = {
    word: (t) => {
      let last = -1e9;
      for (const c of (INIT.cues || [])) {
        for (const w of (c.w || [])) { if (w[0] <= t + 1e-6 && w[0] > last) last = w[0]; }
      }
      return last;
    },
    cue: (t) => {
      let last = -1e9;
      for (const c of (INIT.cues || [])) { if (c.s <= t + 1e-6 && c.s > last) last = c.s; }
      return last;
    },
  };

  function elApply(it, t) {
    if (!elEnsure(it) || !it.els.length) return;
    const s = it.spec;
    const enter = s.enter === false ? null : (s.enter || null);
    const exit = s.exit || null;
    const idle = s.idle || null;
    const react = s.react || null;
    const gap = num(enter && enter.stagger, 0);
    const eDur = Math.max(1e-6, num(enter && enter.dur, 0.7));
    const eDelay = num(enter && enter.delay, 0);
    const sp = (enter && enter.spring) || null;
    for (let i = 0; i < it.els.length; i++) {
      const el = it.els[i];
      const off = (it.ranks[i] || 0) * gap;
      let e = 1;
      if (enter) {
        const lt = (t - eDelay - off) / eDur;
        if (lt <= 0) e = 0;
        else if (sp) e = rk.spring(Math.min(lt, 30), 0, 1, { frequency: num(sp.frequency, 1.4), damping: num(sp.damping, 0.55) });
        else e = rk.ease(enter.ease || 'outCubic', lt);
      }
      let x = 0;
      // exit.at is required: an exit without a timing would fade the element
      // from frame 0 and the agent would never see the element at rest.
      if (exit && exit.at !== undefined) {
        const xt = (t - num(exit.at, 0)) / Math.max(1e-6, num(exit.dur, 0.4));
        x = rk.ease(exit.ease || 'inQuad', xt);
      }
      const f = (enter && enter.from) || {};
      const to = (exit && exit.to) || {};
      const from = {
        x: num(f.x, 0), y: num(f.y, 0), scale: num(f.scale, 1), rot: num(f.rot, 0),
        skew: num(f.skew, 0), opacity: f.opacity === undefined ? 1 : f.opacity, blur: num(f.blur, 0),
      };
      const cur = {
        x: lerp(from.x, 0, e), y: lerp(from.y, 0, e),
        scale: lerp(from.scale, 1, e), rot: lerp(from.rot, 0, e),
        skew: lerp(from.skew, 0, e),
        opacity: lerp(from.opacity, 1, e),
        blur: lerp(from.blur, 0, e),
      };
      if (x > 0) {
        cur.x = lerp(cur.x, num(to.x, cur.x), x);
        cur.y = lerp(cur.y, num(to.y, cur.y), x);
        cur.scale = lerp(cur.scale, num(to.scale, cur.scale), x);
        cur.rot = lerp(cur.rot, num(to.rot, cur.rot), x);
        cur.opacity = lerp(cur.opacity, num(to.opacity, 0), x);
        cur.blur = lerp(cur.blur, num(to.blur, cur.blur), x);
      }
      const sd = seedOf(String(i) + '#' + (it.group.seed === undefined ? it.sel : it.group.seed));
      if (idle) {
        if (idle.bob) cur.y += rk.noise(t * num(idle.bob.speed, 0.8), sd) * num(idle.bob.amp, 6);
        if (idle.sway) cur.x += rk.noise(t * num(idle.sway.speed, 0.6), sd + 5) * num(idle.sway.amp, 5);
        if (idle.wobble) cur.rot += rk.noise(t * num(idle.wobble.speed, 0.9), sd + 9) * num(idle.wobble.amp, 2.5);
        if (idle.breathe) cur.scale *= 1 + rk.noise(t * num(idle.breathe.speed, 0.5), sd + 17) * num(idle.breathe.amp, 0.012);
      }
      if (react && EV[react.on]) {
        const start = EV[react.on](t);
        if (start > -1e8) {
          const dt = Math.max(0, t - start);
          const p = rk.spring(dt, 0, 1, { frequency: num(react.frequency, 2.2), damping: num(react.damping, 0.42) });
          const dev = p - 1;
          const amp = num(react.amp, 0.06);
          const prop = react.prop || 'scale';
          if (prop === 'scale') cur.scale *= 1 + amp * dev * 2;
          else if (prop === 'y') cur.y -= amp * 90 * dev;
          else if (prop === 'rot') cur.rot += amp * 120 * dev;
          else if (prop === 'opacity') cur.opacity = clamp(cur.opacity + amp * dev, 0, 1);
        }
      }
      const tf =
        'translate(' + cur.x.toFixed(3) + 'px,' + cur.y.toFixed(3) + 'px)' +
        (Math.abs(cur.rot) > 1e-4 ? ' rotate(' + cur.rot.toFixed(3) + 'deg)' : '') +
        (Math.abs(cur.skew) > 1e-4 ? ' skew(' + cur.skew.toFixed(3) + 'deg)' : '') +
        (Math.abs(cur.scale - 1) > 1e-6 ? ' scale(' + cur.scale.toFixed(4) + ')' : '');
      el.style.transform = tf;
      if (enter || exit) el.style.opacity = String(clamp(cur.opacity, 0, 1));
      const blurPx = Math.max(0, cur.blur);
      el.style.filter = blurPx > 0.05 ? 'blur(' + blurPx.toFixed(2) + 'px)' : '';
      if (s.origin) el.style.transformOrigin = s.origin;
      if (s.z !== undefined) el.style.zIndex = String(s.z);
    }
  }

  // ------------------------------------------------------ kinetic typography
  const TEXT_EFFECTS = {
    rise:  { y: 0.8, opacity: 0, ease: 'outCubic' },
    slide: { x: -0.7, opacity: 0, ease: 'outCubic' },
    flip:  { rx: 82, y: 0.35, opacity: 0, ease: 'outBack' },
    blur:  { blurFs: 0.14, scale: 1.06, opacity: 0, ease: 'outCubic' },
    scale: { scale: 0.55, opacity: 0, ease: 'outBack' },
    mask:  { clip: 1, ease: 'inOutQuad' },
  };

  function textSplit(el, units) {
    if (el.__rkKinetic === units) return el.__rkUnits || [];
    // Keep the original string for re-splits, then CLEAR the element before
    // appending the unit spans - the original text node must go, or the
    // text renders twice (caught by the VLM frame check: "HOME | GYMHOME | GYM").
    const text = el.__rkText || (el.textContent || '');
    el.__rkText = text;
    el.__rkKinetic = units;
    el.setAttribute('aria-label', text.trim());
    const spans = [];
    el.__rkUnits = spans;
    const parts = units === 'char'
      ? Array.from(text)
      : text.split(/(\s+)/).filter((p) => p.length);
    const frag = document.createDocumentFragment();
    for (const p of parts) {
      if (/^\s+$/.test(p)) { frag.appendChild(document.createTextNode(' ')); continue; }
      const sp = document.createElement('span');
      sp.className = 'rk-u';
      sp.setAttribute('aria-hidden', 'true');
      sp.textContent = p;
      sp.style.display = 'inline-block';
      sp.style.willChange = 'transform,opacity,filter,clip-path';
      frag.appendChild(sp);
      spans.push(sp);
    }
    el.textContent = '';
    el.appendChild(frag);
    return spans;
  }

  function textItem(sel, opts) {
    return { kind: 'text', sel, opts: opts || {}, els: null, tried: 0 };
  }

  function textApply(it, t) {
    if (!it.els) {
      if (it.tried > 240) return;
      it.tried++;
      const root = resolveSel(it.sel);
      if (!root.length) return;
      it.els = root;
    }
    const o = it.opts;
    const units = o.units === 'char' ? 'char' : 'word';
    const recipe = Object.assign({}, TEXT_EFFECTS[o.effect] || TEXT_EFFECTS.rise, o.from || {});
    const dur = Math.max(1e-6, num(o.dur, 0.55));
    const stag = Math.max(0, num(o.stagger, units === 'char' ? 0.028 : 0.07));
    const start = num(o.start, 0);
    for (const root of it.els) {
      const spans = textSplit(root, units);
      if (!spans.length) continue;
      const fs = parseFloat(getComputedStyle(root).fontSize) || 40;
      if (o.perspective !== false && !root.__rkPersp) {
        root.style.perspective = String(num(o.perspective, 900)) + 'px';
        root.__rkPersp = true;
      }
      for (let i = 0; i < spans.length; i++) {
        const sp = spans[i];
        const lt = (t - start - i * stag) / dur;
        const e = rk.ease(recipe.ease, lt);
        const inv = 1 - e;
        let tf = '';
        if (recipe.x) tf += ' translateX(' + (recipe.x * fs * inv).toFixed(2) + 'px)';
        if (recipe.y) tf += ' translateY(' + (recipe.y * fs * inv).toFixed(2) + 'px)';
        if (recipe.rx) tf += ' rotateX(' + (recipe.rx * inv).toFixed(2) + 'deg)';
        if (recipe.scale !== undefined && recipe.scale !== 1) tf += ' scale(' + lerp(recipe.scale, 1, e).toFixed(4) + ')';
        sp.style.transform = tf.trim() || 'none';
        if (recipe.opacity !== undefined) sp.style.opacity = String(e);
        if (recipe.blurFs) sp.style.filter = 'blur(' + (recipe.blurFs * fs * inv).toFixed(2) + 'px)';
        else if (sp.style.filter) sp.style.filter = '';
        if (recipe.clip) sp.style.clipPath = 'inset(-20% ' + (100 * inv).toFixed(2) + '% -20% -20%)';
        else if (sp.style.clipPath) sp.style.clipPath = '';
        if (o.idle && o.idle.wave && lt >= 1) {
          const w = o.idle.wave;
          sp.style.transform = 'translateY(' +
            (Math.sin(t * num(w.speed, 2.2) + i * num(w.phase, 0.55)) * num(w.amp, 4)).toFixed(2) + 'px)';
        }
      }
    }
  }

  // ------------------------------------------------------------- particles
  // A deterministic field: every particle's position is an analytic function
  // of t (seeded start + velocity*t + fbm drift, wrapped over the canvas), so
  // seeking backwards replays the same frame exactly.
  const P_KINDS = {
    // sat/light are HSL ranges per kind: dust/bokeh want soft, confetti and
    // sparks must be VIVID - a pale rainbow on a dark stage reads as noise.
    dust:     { count: 42, size: [1.4, 3.4], vel: [[-6, 6], [-16, -5]], alpha: [0.05, 0.14], drift: 14, shape: 'soft', blend: 'lighter', hue: 'emo', sat: [30, 65], light: [55, 80] },
    embers:   { count: 34, size: [1.6, 3.2], vel: [[-10, 10], [-55, -22]], alpha: [0.18, 0.55], drift: 22, shape: 'dot', blend: 'lighter', hue: [22, 46], sat: [85, 100], light: [55, 70] },
    snow:     { count: 60, size: [1.8, 4.2], vel: [[-8, 8], [18, 42]], alpha: [0.25, 0.7], drift: 16, shape: 'dot', blend: 'source-over', hue: 210, sat: [5, 20], light: [88, 98] },
    confetti: { count: 80, size: [14, 30], vel: [[-32, 32], [42, 88]], alpha: [0.8, 1], drift: 24, shape: 'rect', blend: 'source-over', hue: 'rainbow', spin: 260, sat: [88, 100], light: [45, 62] },
    bokeh:    { count: 16, size: [36, 120], vel: [[-7, 7], [-9, 9]], alpha: [0.03, 0.09], drift: 6, shape: 'soft', blend: 'lighter', hue: 'emo', sat: [45, 80], light: [55, 75] },
    sparks:   { count: 44, size: [1, 2.4], vel: [[-70, 70], [-70, 70]], alpha: [0.25, 0.8], drift: 0, shape: 'streak', blend: 'lighter', hue: [38, 55], sat: [92, 100], light: [55, 68] },
  };

  function particlesItem(mount, spec) {
    return { kind: 'particles', mount, spec: spec || {}, canvas: null, parts: null, K: null, tried: 0, w: 0, h: 0 };
  }

  function particlesEnsure(it) {
    if (it.canvas) return true;
    if (it.tried > 240) return false;
    it.tried++;
    let parent = it.mount ? resolveSel(it.mount)[0] : null;
    if (!parent) parent = M.wrapped ? M.camEl : document.getElementById('rk-scene');
    if (!parent) return false;
    const spec = it.spec;
    const K = Object.assign({}, P_KINDS[spec.kind] || P_KINDS.dust, spec);
    // scalar or missing sat/light collapse to safe ranges (never NaN colours)
    const normRange = (v, d) => (Array.isArray(v) && v.length === 2) ? v : (typeof v === 'number' && isFinite(v) ? [v, v + 15] : d);
    K.sat = normRange(K.sat, [60, 95]);
    K.light = normRange(K.light, [55, 80]);
    const canvas = document.createElement('canvas');
    const w = Math.max(2, parent.clientWidth || (window.__RK.project && window.__RK.project.width) || 1280);
    const h = Math.max(2, parent.clientHeight || (window.__RK.project && window.__RK.project.height) || 720);
    canvas.width = w; canvas.height = h;
    canvas.setAttribute('style',
      'position:absolute;left:0;top:0;width:' + w + 'px;height:' + h + 'px;' +
      'pointer-events:none;z-index:' + num(spec.z, 2));
    parent.appendChild(canvas);
    it.canvas = canvas;
    it.w = w; it.h = h;
    it.K = K;
    const seed = seedOf(spec.seed === undefined ? ('pc-' + (M.items.length)) : spec.seed);
    const rr = rk.rng(seed);
    const count = Math.max(0, Math.round(num(K.count, 40)));
    const emoHue = (rk.emotion && rk.emotion.hue) || 210;
    const parts = [];
    for (let i = 0; i < count; i++) {
      const hue = K.hue === 'emo' ? emoHue + (rr() * 40 - 20)
        : K.hue === 'rainbow' ? rr() * 360
        : Array.isArray(K.hue) ? K.hue[0] + rr() * (K.hue[1] - K.hue[0])
        : num(K.hue, 40);
      parts.push({
        x0: rr() * (w + 40) - 20, y0: rr() * (h + 40) - 20,
        vx: K.vel[0][0] + rr() * (K.vel[0][1] - K.vel[0][0]),
        vy: K.vel[1][0] + rr() * (K.vel[1][1] - K.vel[1][0]),
        sz: K.size[0] + rr() * (K.size[1] - K.size[0]),
        al: K.alpha[0] + rr() * (K.alpha[1] - K.alpha[0]),
        hue, sat: K.sat[0] + rr() * (K.sat[1] - K.sat[0]), light: K.light[0] + rr() * (K.light[1] - K.light[0]),
        spin: K.spin ? (rr() * 2 - 1) * K.spin : 0,
        ang: rr() * 360,
        ring: Array.isArray(K.ring) ? (0.28 + rr() * 0.5) : 0,
        sd: Math.floor(rr() * 1e6),
      });
    }
    it.parts = parts;
    return true;
  }

  function particlesApply(it, t) {
    if (!particlesEnsure(it)) return;
    const K = it.K, c = it.canvas;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, it.w, it.h);
    if (!it.parts.length) return;
    ctx.globalCompositeOperation = K.blend || 'lighter';
    const wrap = (v, min, max) => { const s = max - min; return (((v - min) % s) + s) % s + min; };
    const drift = num(K.drift, 0);
    for (let i = 0; i < it.parts.length; i++) {
      const p = it.parts[i];
      let x = p.x0 + p.vx * t, y = p.y0 + p.vy * t;
      if (drift) {
        x += rk.fbm(t * 0.25 + i * 0.37, 2, p.sd) * drift;
        y += rk.fbm(t * 0.25 + 91.7, 2, p.sd + 3) * drift;
      }
      p._fade = 1;
      if (K.ring) {
        const R = Math.max(it.w, it.h) * 0.75;
        const ph = (t * (0.2 + p.ring * 0.35) + (p.sd % 1000) / 1000) % 1;
        const d2 = ph * R;
        const a = (p.ang * Math.PI) / 180;
        x = it.w / 2 + Math.cos(a) * d2;
        y = it.h / 2 + Math.sin(a) * d2;
        p._fade = 1 - ph;
      }
      const wx = wrap(x, -20, it.w + 20), wy = wrap(y, -20, it.h + 20);
      const al = clamp(p.al * p._fade, 0, 1);
      if (al <= 0.004) continue;
      ctx.globalAlpha = al;
      ctx.fillStyle = 'hsl(' + p.hue.toFixed(1) + ' ' + p.sat.toFixed(1) + '% ' + p.light.toFixed(1) + '%)';
      if (K.shape === 'soft') {
        const g = ctx.createRadialGradient(wx, wy, 0, wx, wy, p.sz * 4);
        g.addColorStop(0, ctx.fillStyle);
        g.addColorStop(1, 'hsla(' + p.hue.toFixed(1) + ',' + p.sat.toFixed(1) + '%,' + p.light.toFixed(1) + '%,0)');
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(wx, wy, p.sz * 4, 0, 6.2832); ctx.fill();
      } else if (K.shape === 'rect') {
        ctx.save();
        ctx.translate(wx, wy);
        ctx.rotate(((p.ang + p.spin * t) * Math.PI) / 180);
        ctx.fillRect(-p.sz / 2, -p.sz / 4, p.sz, p.sz / 2);
        ctx.restore();
      } else if (K.shape === 'streak') {
        ctx.save();
        ctx.translate(wx, wy);
        ctx.rotate(Math.atan2(p.vy, p.vx));
        ctx.fillRect(0, -p.sz * 0.35, p.sz * 6, p.sz * 0.7);
        ctx.restore();
      } else {
        ctx.beginPath(); ctx.arc(wx, wy, p.sz, 0, 6.2832); ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  }

  // ---------------------------------------------------------------- parallax
  function parallaxItem(sel, depth, spec) {
    return { kind: 'parallax', sel, depth: clamp(num(depth, 1), -4, 4), spec: spec || {}, els: null, tried: 0 };
  }

  function parallaxApply(it, t, cam) {
    if (!it.els) {
      if (it.tried > 240) return;
      it.tried++;
      const els = resolveSel(it.sel);
      if (!els.length) return;
      it.els = els;
    }
    if (!cam) return;
    const d = it.depth;
    for (const el of it.els) {
      el.style.transform =
        'translate(' + (-cam.x * d).toFixed(2) + 'px,' + (-cam.y * d).toFixed(2) + 'px)' +
        (Math.abs(cam.rot * d) > 0.01 ? ' rotate(' + (cam.rot * d).toFixed(3) + 'deg)' : '') +
        ' scale(' + (1 + (cam.zoom - 1) * d).toFixed(4) + ')';
    }
  }

  // ------------------------------------------------------------ the life floor
  // No authored motion + not a graphic capture + life != off: the engine
  // itself keeps the frame alive - a slow emotion-aware camera drift with a
  // micro push-in and a soft dust field. Purely deterministic; intensity by
  // life: subtle 0.5 / normal 1 / rich 1.7.
  function applyFloor(intensity) {
    if (M.floorBlocked || M.floor) return;
    const energy = (rk.emotion && rk.emotion.energy) || 0.4;
    const hue = (rk.emotion && rk.emotion.hue) || 210;
    const es = 0.7 + energy;
    const dur = Math.max(0.5, (INIT.duration || 4));
    if (!M.cam) {
      // Overscan: the zoom never drops below ~1.04 so the ~9px drift can
      // never expose the stage edges. The floor must only ever ADD life,
      // never artifacts.
      M.cam = camResolve({
        drift: { amp: 8 * intensity * es, speed: 0.055, zoom: 0.01 * intensity },
        shake: { amp: 0.6 * intensity },
        zoom: { from: 1 + 0.06 * intensity, to: 1.035, dur: dur * 0.92, ease: 'outSine' },
        seed: 'floor',
      });
    }
    const dust = particlesItem(null, {
      kind: 'dust', count: Math.round(clamp(34 * intensity * es, 8, 130)),
      alpha: [0.04, 0.13], z: 2, seed: 'floor-dust', hue,
    });
    M.items.push(dust);
    M.floor = true;
  }

  // ------------------------------------------------------------------ the plan
  function planApply(plan) {
    if (!plan) return 0;
    let n = 0;
    if (plan.camera) { M.cam = camResolve(plan.camera); n++; }
    for (const e of (plan.elements || [])) {
      if (!e || !e.select) continue;
      M.items.push(elItem(e.select, e, e)); n++;
    }
    for (const t of (plan.text || [])) {
      if (!t || !t.select) continue;
      M.items.push(textItem(t.select, t)); n++;
    }
    for (const p of (plan.particles || [])) {
      const spec = Object.assign({}, p);
      const mount = spec.mount; delete spec.mount;
      M.items.push(particlesItem(mount, spec)); n++;
    }
    for (const px of (plan.parallax || [])) {
      if (!px || !px.select) continue;
      M.items.push(parallaxItem(px.select, px.depth, px)); n++;
    }
    return n;
  }

  function start() {
    if (M.started) return;
    M.started = true;
    const jsCount = M.items.length;
    const jsCam = !!M.cam;
    const plan = INIT.motion || null;
    const fromPlan = planApply(plan);
    const life = (plan && plan.life) || 'auto';
    const graphic = !!INIT.graphic;
    if (life === 'auto') {
      if (!fromPlan && jsCount === 0 && !jsCam && !graphic) applyFloor(1);
    } else if (life === 'subtle') applyFloor(0.5);
    else if (life === 'normal') applyFloor(1);
    else if (life === 'rich') applyFloor(1.7);
    // 'off' or authored: the agent owns every pixel of motion.
  }

  // --------------------------------------------------------------- the API
  const api = {
    cam: (spec) => { M.cam = camResolve(spec); M.floorBlocked = true; return api; },
    el: (sel, spec) => { M.items.push(elItem(sel, spec || {}, spec || {})); M.floorBlocked = true; return api; },
    stagger: (sel, spec) => {
      const s2 = Object.assign({}, spec || {});
      s2.enter = Object.assign(
        { from: { y: 56, opacity: 0 }, stagger: 0.09, order: 'linear', dur: 0.6, ease: 'outCubic' },
        s2.enter || {});
      M.items.push(elItem(sel, s2, s2)); M.floorBlocked = true; return api;
    },
    text: (sel, opts) => { M.items.push(textItem(sel, opts)); M.floorBlocked = true; return api; },
    particles: (mount, spec) => { M.items.push(particlesItem(mount, spec)); M.floorBlocked = true; return api; },
    parallax: (sel, depth, spec) => { M.items.push(parallaxItem(sel, depth, spec)); M.floorBlocked = true; return api; },
    plan: (plan) => { planApply(plan); M.floorBlocked = true; return api; },
    noFloor: () => { M.floorBlocked = true; return api; },
    clear: () => { M.items = []; M.cam = null; M.floor = false; M.floorBlocked = true; return api; },
    state: () => ({ cam: Object.assign({}, M.last), items: M.items.length, floor: M.floor }),
  };
  rk.motion = api;

  window.__rkMotionDiag = () => ({
    items: M.items.length, cam: !!M.cam, floor: M.floor,
    kinds: M.items.map((i) => i.kind).join(','),
    camState: Object.assign({}, M.last),
  });

  window.__rkMotionTick = (t) => {
    start();
    let camNow = null;
    if (M.cam) {
      const host = camWrap();
      camNow = M.last = camState(M.cam, t);
      if (host) {
        host.style.transform =
          'translate(' + (-camNow.x).toFixed(3) + 'px,' + (-camNow.y).toFixed(3) + 'px)' +
          (Math.abs(camNow.rot) > 0.001 ? ' rotate(' + camNow.rot.toFixed(3) + 'deg)' : '') +
          ' scale(' + camNow.zoom.toFixed(5) + ')';
      }
      try {
        document.documentElement.style.setProperty('--rk-cam-x', camNow.x.toFixed(3));
        document.documentElement.style.setProperty('--rk-cam-y', camNow.y.toFixed(3));
        document.documentElement.style.setProperty('--rk-cam-zoom', camNow.zoom.toFixed(5));
      } catch (e) {}
    }
    for (let i = 0; i < M.items.length; i++) {
      const it = M.items[i];
      if (it.broken) continue;
      // One bad item must never take the render down: an agent's malformed
      // motion spec degrades to a console error for THAT item only.
      try {
        if (it.kind === 'el') elApply(it, t);
        else if (it.kind === 'text') textApply(it, t);
        else if (it.kind === 'particles') particlesApply(it, t);
        else if (it.kind === 'parallax') parallaxApply(it, t, camNow);
      } catch (e) {
        it.errors = (it.errors || 0) + 1;
        if (it.errors >= 3) it.broken = true;
        console.error('rk.motion item failed:', it.kind, e);
      }
    }
  };
})();
"""

# RKA (v9.5): the ambient DEPTH floor - cinematic lighting for every scene.
# The complaint this answers: flat solid backgrounds, zero lighting, zero
# depth - "10 out of 1000". Like the motion life floor, this is a QUALITY
# FLOOR, not a look: the engine layers real light on every stage and the
# agent can dial it (scene.motion.depth "auto"|"subtle"|"rich"|"off").
#
# What it adds under and over the scene content (all deterministic, all
# pure functions of t, all mood-reactive through the 28-emotion layer):
#   - a drifting key-light bloom (position from fbm, hue from rk.emotion)
#   - two parallax bokeh orbs (depth cue the eye reads instantly)
#   - an audio-reactive pulse on the bloom (rk.audio.level)
#   - a top-light wash + edge vignette + fine grain over the frame
#   - "rich" adds slow light rays through the bloom point
# Zero prebuilt LOOKS: every value derives from the live emotion + time.
RKA_JS = r"""
(() => {
  const rk = window.rk;
  const INIT = window.__RK_INIT || {};
  if (!rk || !document.getElementById('rk-scene')) return;
  const mode = (INIT.motion && INIT.motion.depth) || 'auto';
  if (mode === 'off' || mode === 'none' || mode === 'bare') return;
  if (INIT.graphic) return;  // graphics stay exactly what the agent drew
  const scene = document.getElementById('rk-scene');

  const W = window.innerWidth || 1080, H = window.innerHeight || 1920;
  const seed = (rk.scene ? String(rk.scene).split('').reduce((a, c) => (a * 33 + c.charCodeAt(0)) & 0x7fffffff, 5381) : 1234) || 1234;
  const fbm = (x) => (rk.fbm ? rk.fbm(x, 3, seed) : Math.sin(x) * 0.5);

  // ---- the LIGHT layer: bloom + bokeh orbs + horizon. v9.5.1: it renders
  // ABOVE the scene content with screen/overlay blends - light ADDS to the
  // drawn art like a real light leak, and templates that paint their own
  // opaque backgrounds can never hide it again.
  const light = document.createElement('div');
  light.id = 'rk-ambient';
  light.setAttribute('style',
    'position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:895');
  const bloom = document.createElement('div');
  bloom.setAttribute('style', 'position:absolute;border-radius:50%;filter:blur(60px);mix-blend-mode:screen');
  const orb1 = document.createElement('div');
  orb1.setAttribute('style', 'position:absolute;border-radius:50%;filter:blur(90px);mix-blend-mode:screen');
  const orb2 = document.createElement('div');
  orb2.setAttribute('style', 'position:absolute;border-radius:50%;filter:blur(120px);mix-blend-mode:screen');
  const rays = document.createElement('div');
  rays.setAttribute('style', 'position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen;opacity:0');
  const horizon = document.createElement('div');
  horizon.setAttribute('style', 'position:absolute;inset:0;mix-blend-mode:multiply');
  light.appendChild(bloom); light.appendChild(orb1); light.appendChild(orb2);
  if (mode === 'rich') light.appendChild(rays);
  light.appendChild(horizon);
  scene.appendChild(light);

  // ---- the over-layer: top light + vignette + grain (never over captions)
  const over = document.createElement('div');
  over.id = 'rk-ambient-over';
  over.setAttribute('style',
    'position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:902');
  const toplight = document.createElement('div');
  toplight.setAttribute('style', 'position:absolute;inset:0');
  const vig = document.createElement('div');
  vig.setAttribute('style', 'position:absolute;inset:0');
  const grain = document.createElement('div');
  grain.setAttribute('style', 'position:absolute;inset:-120px;opacity:.05');
  // deterministic film grain: fixed SVG turbulence, scrolled by t
  const gseed = (seed % 97) + 3;
  grain.style.backgroundImage = "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'>" +
    "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' seed='" + gseed + "'/>" +
    "<feColorMatrix type='saturate' values='0'/></filter><rect width='240' height='240' filter='url(%23n)'/></svg>\")";
  over.appendChild(toplight); over.appendChild(vig); over.appendChild(grain);
  scene.appendChild(over);

  const norm = mode === 'subtle' ? 0.45 : (mode === 'rich' ? 1.25 : 1.0);
  let hueNow = 210;

  window.__rkAmbientTick = (t) => {
    // mood-reactive hue: the lighting follows what the script FEELS
    const emo = (rk.emotion && rk.emotion.hue !== undefined) ? rk.emotion : { hue: 210, energy: 0.4, valence: 0 };
    // signed shortest-path distance to the target hue
    const d = (((emo.hue - hueNow) % 360) + 540) % 360 - 180;
    hueNow = (hueNow + (d > 0 ? 0.4 : -0.4) + 360) % 360;
    const energy = Math.max(0.15, Math.min(1, emo.energy || 0.4));
    const val = emo.valence || 0;
    const sat = 38 + 26 * energy;
    const lightBase = 8 + 4 * (val + 1) * 0.5;
    const level = (rk.audio && rk.audio.level) ? rk.audio.level() : 0;

    // key light drifts on fbm - it never sits still, never repeats
    const bx = 0.28 + 0.18 * fbm(t * 0.05 + 11);
    const by = 0.20 + 0.14 * fbm(t * 0.04 + 71);
    const bR = (0.42 + 0.10 * fbm(t * 0.06 + 31) + 0.05 * level) * W * norm;
    const bL = 38 + 26 * energy + 10 * level;
    bloom.style.left = (bx * W - bR) + 'px';
    bloom.style.top = (by * H - bR) + 'px';
    bloom.style.width = (bR * 2) + 'px';
    bloom.style.height = (bR * 2) + 'px';
    bloom.style.background = 'radial-gradient(circle,' +
      'hsl(' + hueNow.toFixed(1) + ' ' + sat + '% ' + bL.toFixed(1) + '% / .42),' +
      'hsl(' + hueNow.toFixed(1) + ' ' + sat + '% ' + (bL * 0.6).toFixed(1) + '% / .18) 55%,' +
      'transparent 72%)';

    // parallax bokeh orbs: two depths, two speeds
    const o1x = 0.5 + 0.42 * fbm(t * 0.031 + 17), o1y = 0.34 + 0.3 * fbm(t * 0.026 + 3);
    const o2x = 0.5 + 0.46 * fbm(t * 0.017 + 53), o2y = 0.66 + 0.26 * fbm(t * 0.021 + 43);
    const oR1 = W * 0.34, oR2 = W * 0.42;
    orb1.style.left = (o1x * W - oR1) + 'px'; orb1.style.top = (o1y * H - oR1) + 'px';
    orb1.style.width = (oR1 * 2) + 'px'; orb1.style.height = (oR1 * 2) + 'px';
    orb1.style.opacity = String(0.22 * norm);
    orb1.style.background = 'radial-gradient(circle,' +
      'hsl(' + ((hueNow + 42) % 360).toFixed(1) + ' 55% 30% / .5), transparent 70%)';
    orb2.style.left = (o2x * W - oR2) + 'px'; orb2.style.top = (o2y * H - oR2) + 'px';
    orb2.style.width = (oR2 * 2) + 'px'; orb2.style.height = (oR2 * 2) + 'px';
    orb2.style.opacity = String(0.16 * norm);
    orb2.style.background = 'radial-gradient(circle,' +
      'hsl(' + ((hueNow + 318) % 360).toFixed(1) + ' 60% 26% / .5), transparent 70%)';

    if (mode === 'rich') {
      rays.style.opacity = String(0.5 * norm * (0.4 + 0.6 * energy));
      rays.style.transform = 'rotate(' + (fbm(t * 0.02 + 23) * 14).toFixed(2) + 'deg)';
      rays.style.background = 'repeating-conic-gradient(from 200deg at ' + (bx * 100).toFixed(1) + '% ' + (by * 100).toFixed(1) + '%,' +
        'hsl(' + hueNow.toFixed(1) + ' 80% 70% / .10) 0deg 4deg, transparent 4deg 17deg)';
    }

    horizon.style.background =
      'linear-gradient(180deg, hsl(' + hueNow.toFixed(1) + ' 30% 4% / .50) 0%,' +
      'transparent 22%,' +
      'hsl(' + hueNow.toFixed(1) + ' 42% 3% / .55) 86%, hsl(' + hueNow.toFixed(1) + ' 48% 2% / .8) 100%)';

    toplight.style.background =
      'linear-gradient(180deg, hsl(' + hueNow.toFixed(1) + ' 60% 60% / ' + (0.055 * norm + 0.02 * level).toFixed(3) + ') 0%, transparent 16%)';
    vig.style.background =
      'radial-gradient(130% 100% at 50% 46%, transparent 58%,' +
      'hsl(' + hueNow.toFixed(1) + ' 30% 2% / ' + (0.42 * norm).toFixed(3) + ') 100%)';
    grain.style.backgroundPosition = (Math.floor(t * 24) % 240) + 'px ' + (Math.floor(t * 24 * 0.7) % 240) + 'px';
    grain.style.opacity = String(0.035 + 0.02 * energy);
  };
})();
"""

BOOT_JS = r"""
(async () => {
  try {
    await document.fonts.ready;
    await Promise.all(Array.from(document.images).map(img => img.decode().catch(() => {})));
  } catch (e) { console.warn('rk boot', e); }
  window.__rkReady = true;
})();
"""

# ---- v9.5 SEAMLESS: the boundary stage ----------------------------------
# Two-scene composite transitions. The dip-plate / hard-cut seam between
# scene A and scene B is structurally gone: when the incoming scene's
# transition authors __rkBoundaryCustom, the two scenes OVERLAP by the
# transition duration, both scene pages stay alive and render every
# boundary frame, and the agent's code composes the two live layers
# (push / wipe / zoom-through / parallax / glitch / doors / anything).
# The engine provides: the two layers, exact progress (p 0->1), easing
# libs, both scenes' identity (id, hue) and emotion context, and a strict
# per-frame reset so no state survives between frames. Looks stay the
# agent's own - the boundary ships motion TOOLS, zero prebuilt styles.
BND_JS = r"""
(() => {
  const EASE = {
    linear: (t) => t,
    inQuad: (t) => t * t, outQuad: (t) => 1 - (1 - t) * (1 - t),
    inOutQuad: (t) => (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) * (1 - t)),
    inCubic: (t) => t * t * t, outCubic: (t) => 1 - Math.pow(1 - t, 3),
    inOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    inQuart: (t) => t * t * t * t, outQuart: (t) => 1 - Math.pow(1 - t, 4),
    inExpo: (t) => (t <= 0 ? 0 : Math.pow(2, 10 * t - 10)),
    outExpo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
    inSine: (t) => 1 - Math.cos((t * Math.PI) / 2), outSine: (t) => Math.sin((t * Math.PI) / 2),
    inOutSine: (t) => -(Math.cos(Math.PI * t) - 1) / 2,
    inBack: (t) => 2.70158 * t * t * t - 1.70158 * t * t,
    outBack: (t) => 1 + 2.70158 * Math.pow(t - 1, 3) + 1.70158 * Math.pow(t - 1, 2),
    outElastic: (t) => (t <= 0 ? 0 : t >= 1 ? 1 : Math.pow(2, -10 * t) * Math.sin((t * 10 - 0.75) * ((2 * Math.PI) / 3)) + 1),
    outBounce: (t) => {
      const n = 7.5625, d = 2.75;
      if (t < 1 / d) return n * t * t;
      if (t < 2 / d) return n * (t -= 1.5 / d) * t + 0.75;
      if (t < 2.5 / d) return n * (t -= 2.25 / d) * t + 0.9375;
      return n * (t -= 2.625 / d) * t + 0.984375;
    },
  };
  const _clamp = (t) => Math.max(0, Math.min(1, t || 0));
  const _ez = (name, t) => (EASE[name] || EASE.linear)(_clamp(t));

  function resetEl(el) {
    el.style.opacity = '1';
    el.style.transform = 'none';
    el.style.transformOrigin = 'center center';
    el.style.clipPath = 'none';
    el.style.filter = 'none';
    el.style.backdropFilter = 'none';
    el.style.borderRadius = '0';
    el.style.overflow = 'hidden';
  }

  window.__rkBndReady = true;
  window.__rkBndFrame = async (p, imgA, imgB, ctxJson) => {
    const la = document.getElementById('rk-layerA');
    const lb = document.getElementById('rk-layerB');
    const ov = document.getElementById('rk-ov');
    if (!la || !lb) return p;
    const ia = la.querySelector('img'), ib = lb.querySelector('img');
    if (imgA) { ia.src = imgA; try { await ia.decode(); } catch (e) {} }
    if (imgB) { ib.src = imgB; try { await ib.decode(); } catch (e) {} }
    let ctx = {};
    try { ctx = JSON.parse(ctxJson || '{}'); } catch (e) { ctx = {}; }
    ctx.p = p;
    ctx.ease = _ez; ctx.EASE = EASE;
    try { document.documentElement.style.setProperty('--rk-p', String(p)); } catch (e) {}
    try { document.documentElement.style.setProperty('--rk-bp', ctx.from ? String(ctx.from.hue) : '200'); } catch (e) {}
    // strict reset every frame: no state survives between boundary frames
    resetEl(la); resetEl(lb);
    ov.style.opacity = '1';
    ov.style.transform = 'none';
    ov.style.clipPath = 'none';
    ov.style.filter = 'none';
    if (typeof window.__rkBoundaryCustom === 'function') {
      try { window.__rkBoundaryCustom(p, la, lb, ov, ctx); }
      catch (e) {
        console.error('boundary hook failed:', e);
        la.style.opacity = String(1 - p); lb.style.opacity = String(p);
      }
    } else {
      // safety net (not a look): a plain crossfade, both scenes stay alive
      la.style.opacity = String(1 - p);
      lb.style.opacity = String(p);
    }
    return p;
  };
})();
"""

BND_STAGE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<base href="../../">
<title>boundary {from_id} &rarr; {to_id}</title>
<style>
html,body{{margin:0;padding:0;overflow:hidden;background:#000;width:{width}px;height:{height}px}}
*{{box-sizing:border-box}}
*,*::before,*::after{{animation-play-state:paused!important}}
#rk-bnd{{position:absolute;inset:0;overflow:hidden}}
.rk-layer{{position:absolute;inset:0;overflow:hidden;will-change:transform,opacity,clip-path,filter}}
.rk-layer img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}}
#rk-layerA{{z-index:10}}
#rk-layerB{{z-index:20}}
#rk-ov{{position:absolute;inset:0;pointer-events:none;z-index:30}}
{css}
</style>
</head>
<body style="width:{width}px;height:{height}px;background:#000">
<div id="rk-bnd">
  <div class="rk-layer" id="rk-layerA"><img alt=""></div>
  <div class="rk-layer" id="rk-layerB"><img alt=""></div>
  <div id="rk-ov">{html}</div>
</div>
<script>{bnd_js}</script>
<script>{js}</script>
</body>
</html>
"""

STAGE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<base href="../../">
<title>{title}</title>
<style>{stage_css}</style>
<style>{caption_css}</style>
<style>{transition_css}</style>
{audio_script}
</head>
<body style="width:{width}px;height:{height}px;background:{background}">
<div id="rk-scene">{scene_html}</div>
<div id="rk-caption-layer"></div>
<div id="rk-transition" class="rk-transition" style="background:{transition_color}">{transition_html}</div>
<script src="stages/{sid}/scene.js"></script>
<script src="stages/{sid}/caption.js"></script>
<script src="stages/{sid}/transition.js"></script>
<script src="stages/{sid}/boot.js"></script>
</body>
</html>
"""

STAGE_CSS = """html,body{margin:0;padding:0;overflow:hidden}
*{box-sizing:border-box}
*,*::before,*::after{animation-play-state:paused!important}
#rk-scene{position:absolute;inset:0;overflow:hidden;transform-origin:center;will-change:transform,opacity,clip-path}
#rk-caption-layer{position:absolute;inset:0;pointer-events:none;z-index:9999}
.rk-transition{position:absolute;inset:0;pointer-events:none;z-index:10000;opacity:0}
img{display:block}
"""


def apply_tokens(
    text: str,
    project: Project,
    scene: Scene,
    manifest: dict[str, Any],
    asset_manifest: dict[str, Any] | None = None,
) -> str:
    text = resolve_image_tokens(text, scene.id, manifest)
    if asset_manifest:
        text = resolve_asset_tokens(text, asset_manifest)
    replacements = {
        "{{title}}": html.escape(project.title),
        "{{description}}": html.escape(project.description),
        "{{project_id}}": project.id,
        "{{scene_id}}": scene.id,
        "{{width}}": str(project.width),
        "{{height}}": str(project.height),
        "{{fps}}": str(project.fps),
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    return text


def build_stage(
    project: Project,
    scene: Scene,
    scene_timing: dict[str, Any],
    manifest: dict[str, Any],
    bundle: Path,
    asset_manifest: dict[str, Any] | None = None,
) -> Path:
    """Write a self-contained stage directory for one scene."""
    stage_dir = bundle / "stages" / scene.id
    stage_dir.mkdir(parents=True, exist_ok=True)
    scene_html = apply_tokens(scene.html, project, scene, manifest, asset_manifest)
    scene_css = apply_tokens(scene.css, project, scene, manifest, asset_manifest)
    scene_js = apply_tokens(scene.js, project, scene, manifest, asset_manifest)

    (stage_dir / "scene.js").write_text(scene_js, encoding="utf-8")
    (stage_dir / "caption.js").write_text(project.captions.js, encoding="utf-8")
    (stage_dir / "boot.js").write_text(BOOT_JS, encoding="utf-8")
    # v8: every transition is authored code. The stage carries the transition
    # of THIS scene (scene.transition) when set, else the project's - so each
    # boundary can differ. The overlay container stays transparent: the
    # agent's own html/css/js decides everything that is seen.
    tr = getattr(scene, "transition", None) or project.transition
    transition_color = "transparent"
    transition_html = ""
    transition_css = ""
    transition_js = ""
    if tr:
        transition_html = apply_tokens(tr.html, project, scene, manifest, asset_manifest)
        transition_css = apply_tokens(tr.css, project, scene, manifest, asset_manifest)
        transition_js = apply_tokens(tr.js, project, scene, manifest, asset_manifest)
    (stage_dir / "transition.js").write_text(transition_js, encoding="utf-8")
    audio_script = ""
    if (bundle / "audio-bands.js").exists():
        audio_script = '<script src="audio-bands.js"></script>'
    html_doc = STAGE_HTML.format(
        title=html.escape(project.title),
        width=project.width,
        height=project.height,
        background=scene.background,
        scene_html=scene_html,
        stage_css=STAGE_CSS + "\n" + scene_css,
        caption_css=project.captions.css,
        transition_css=transition_css,
        audio_script=audio_script,
        transition_color=transition_color,
        transition_html=transition_html,
        sid=scene.id,
    )
    index = stage_dir / "index.html"
    index.write_text(html_doc, encoding="utf-8")
    return index


_HUE_RE = re.compile(r"--hue\s*:\s*(\d+)")


def _scene_hue(scene: Scene) -> int:
    """Best-effort --hue custom property from the scene's own css/html."""
    blob = f"{scene.css or ''} {scene.html or ''}"
    m = _HUE_RE.search(blob)
    return int(m.group(1)) if m else 200


def build_boundary_stage(
    project: Project,
    bundle: Path,
    from_scene: Scene,
    to_scene: Scene,
    cfg: dict[str, Any],
    stage_id: str,
) -> Path:
    """Write the two-scene composite stage for one live boundary.

    The stage hosts the outgoing scene's live frames on ``#rk-layerA``, the
    incoming scene's live frames on ``#rk-layerB`` and the agent's own
    overlay on ``#rk-ov``. The engine screenshots both scene pages per
    boundary frame, feeds the layers, then calls the agent's
    ``__rkBoundaryCustom(p, layerA, layerB, ov, ctx)``.
    """
    from .transitions import boundary_stage_id as _bid

    stage_dir = bundle / "stages" / stage_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    html_doc = BND_STAGE_HTML.format(
        from_id=html.escape(from_scene.id),
        to_id=html.escape(to_scene.id),
        width=project.width,
        height=project.height,
        css=cfg.get("css") or "",
        html=cfg.get("html") or "",
        js=cfg.get("js") or "",
        bnd_js=BND_JS,
    )
    index = stage_dir / "index.html"
    index.write_text(html_doc, encoding="utf-8")
    return index


def boundary_ctx(
    project: Project,
    from_scene: Scene,
    to_scene: Scene,
    cfg: dict[str, Any],
    fps: int,
    t_global: float,
) -> str:
    """The JSON context handed to the boundary hook each frame (dict + fn
    ease/EASE are attached by the runtime)."""
    return json.dumps(
        {
            "from": {"id": from_scene.id, "hue": _scene_hue(from_scene)},
            "to": {"id": to_scene.id, "hue": _scene_hue(to_scene)},
            "duration": float(cfg.get("duration") or 0.5),
            "fps": fps,
            "t": t_global,
            "data": cfg.get("data") or {},
        }
    )


def scene_cues(
    cues: list[dict[str, Any]],
    timing: dict[str, Any],
    fps: int,
    caption_template: str,
) -> list[dict[str, Any]]:
    """Slice global cues into scene-local cues with prebuilt markup.

    Every value the page needs per frame is precomputed here (markup, word
    spans, text), so the frame loop is one pure lookup in the browser.
    """
    start = timing["start_frame"] / fps
    end = start + timing["frames"] / fps
    out: list[dict[str, Any]] = []
    for c in cues:
        if float(c["end"]) <= start or float(c["start"]) >= end:
            continue
        words = c.get("words", [])
        out.append(
            {
                "s": round(float(c["start"]) - start, 3),
                "e": round(float(c["end"]) - start, 3),
                "m": render_caption_html(c, caption_template),
                "text": c.get("text", ""),
                "sentence": int(c.get("sentence", 0) or 0),
                "sentences": int(c.get("sentences", 1) or 1),
                "w": [
                    [round(float(w["start"]) - start, 3), round(float(w["end"]) - start, 3)]
                    for w in words
                ],
                "wordsText": [w.get("word", "").strip() for w in words],
            }
        )
    return out


def _init_script(
    project: Project,
    scene: Scene,
    timing: dict[str, Any],
    images: dict[str, str],
    cues: list[dict[str, Any]] | None = None,
    tr_in: dict[str, Any] | None = None,
    tr_out: dict[str, Any] | None = None,
    emotions: dict[str, Any] | None = None,
) -> str:
    payload = {
        "fps": project.fps,
        "duration": timing["duration"],
        "start": int(timing["start_frame"]) / project.fps,
        "scene": scene.id,
        "data": scene.data,
        "project": {"id": project.id, "title": project.title, "data": project.data},
        "images": images,
        "cues": cues or [],
        # v8: the scene's resolved entrance/exit transition configs
        # ({duration, html, css, js, data}) - authored code, zero presets.
        "tr": tr_in,
        "tro": tr_out,
        # v8: this scene's per-sentence emotion moods (28-emotion go_emotions
        # model). None/empty = neutral fallback; never blocks a render.
        "emotions": emotions or {"available": False},
        # v8.1: the declarative motion plan (scene.motion) - camera,
        # element choreography, kinetic typography, particles, parallax.
        # None = the agent animates via scene JS (or gets the life floor).
        "motion": (getattr(scene, "motion", None) and scene.motion.model_dump(mode="json", exclude_none=True)) or None,
        # v8.1: graphic captures (thumbnails/banners/logos) never take the
        # life floor - a social image must be exactly what was authored.
        "graphic": bool(timing.get("graphic")),
    }
    return (
        CLOCK_JS.replace("window.__RK_INIT || {}", json.dumps(payload))
        + "\n" + RKFX_JS
        + "\n" + RKV_JS
        + "\n" + RKM_JS
        + "\n" + RKA_JS
    )


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args: Any) -> None:  # noqa: D401
        return


class _Server:
    """Local HTTP server for bundle assets (file:// blocks fetch for some APIs)."""

    def __init__(self, directory: Path):
        handler = functools.partial(_QuietHandler, directory=str(directory))
        self.httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:  # noqa: BLE001
            pass


def transition_params_resolved(
    cfg_in: dict[str, Any] | None,
    cfg_out: dict[str, Any] | None,
    n_frames: int,
    frame: int,
    fps: int,
) -> tuple[float, float]:
    """(progress_in, progress_out) for a frame with per-phase transitions.

    The entrance duration comes from the scene's own (or the project's)
    transition, the exit duration from the NEXT scene's transition - they may
    differ. ``pin`` reaches 0 on the first frame and 1 ``d_in`` frames in;
    ``pout`` reaches exactly 1.0 on the scene's final frame, so an exit that
    fully covers (dip, doors, ...) meets the next scene's entrance with no
    one-frame pop.
    """
    def frames_for(cfg: dict[str, Any] | None) -> int:
        if not cfg:
            return 0
        d = max(1, int(round(float(cfg.get("duration", 0.5)) * fps)))
        return min(max(1, d), max(1, n_frames // 2))

    d_in = frames_for(cfg_in)
    d_out = frames_for(cfg_out)
    pin = min(1.0, frame / d_in) if d_in else 1.0
    pout = min(1.0, max(0.0, (frame - (n_frames - 1 - d_out)) / d_out)) if d_out else 0.0
    return pin, pout


def transition_params(project: Project, n_frames: int, frame: int, fps: int) -> tuple[str, float, float]:
    """(kind, progress_in, progress_out) for a frame.

    kind is "authored" when the project carries a transition (its code runs
    in the stage) or "none" for the default hard cut.
    """
    tr = project.transition
    if not tr:
        return "none", 1.0, 0.0
    cfg = normalize_transition(tr)
    pin, pout = transition_params_resolved(cfg, cfg, n_frames, frame, fps)
    return "authored", pin, pout


def transition_alpha(project: Project, n_frames: int, frame: int, fps: int) -> float:
    """Fallback overlay opacity (hookless authored transitions)."""
    if not project.transition:
        return 0.0
    kind, pin, pout = transition_params(project, n_frames, frame, fps)
    if kind == "authored":
        return max(1.0 - pin, pout)
    return 0.0


def caption_time(timing: dict[str, Any], local_t: float, fps: int) -> float:
    """Global caption time for a scene-local timestamp."""
    return int(timing["start_frame"]) / fps + local_t


def _needs_css_settle(project: Project, scene: Scene) -> bool:
    """True when the scene uses CSS animations (or might via inline styles).

    Paused CSS animations are seeked through ``Animation.currentTime``; the
    compositor needs one real frame to commit that state before capture. Pure
    JS/canvas scenes skip the settle wait entirely, which is the common case
    and the faster path.
    """
    blob = " ".join(
        [
            scene.css or "",
            scene.html or "",
            scene.js or "",
            project.captions.css or "",
            project.captions.js or "",
        ]
    )
    for tr in (getattr(scene, "transition", None), project.transition):
        if tr:
            blob += " " + (tr.css or "") + " " + (tr.html or "")
    return "animation" in blob or "@keyframes" in blob


def render_chunk(
    bundle: Path,
    chunk_index: int,
    out_path: Path,
    progress: Callable[[dict[str, Any]], None] | None = None,
    jpeg_quality: int | None = None,
    keep_stage: bool = False,
) -> dict[str, Any]:
    """Render one chunk (one or more whole scenes) into an H.264 segment."""
    from playwright.sync_api import sync_playwright

    started = time.time()
    project = load_project(bundle / "project.json")
    timeline = json.loads((bundle / "timeline.json").read_text(encoding="utf-8"))
    chunks = json.loads((bundle / "chunks.json").read_text(encoding="utf-8"))["chunks"]
    chunk = chunks[chunk_index]
    scene_timings = timeline["scenes"]
    from .captions import load_cues

    cues = load_cues(bundle)
    manifest = read_manifest(bundle)
    asset_manifest = read_asset_manifest(bundle)
    fps = project.fps
    # v8: per-scene emotion records (28-emotion model, computed in prepare)
    emotions_all: dict[str, Any] = {"available": False}
    emo_path = bundle / "emotions.json"
    if emo_path.exists():
        try:
            emotions_all = json.loads(emo_path.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - emotion layer is optional
            LOG.warning("emotions.json unreadable (%s); running without emotion layer", e)
    fmt = project.render.screenshot_format
    quality = jpeg_quality or project.render.jpeg_quality
    # v7: resolve the per-scene entrance/exit transitions once (same pure
    # function prepare uses, so both sides always agree).
    scene_transitions = resolve_scene_transitions(project)
    has_tr = bool(project.transition) or any(s.transition for s in project.scenes)

    # v9.5 SEAMLESS: units (scene solos + live boundaries) drive the render.
    units = chunk.get("units") or [
        {"kind": "scene", "scene_index": i, "scene_id": scene_timings[i]["id"],
         "from_frame": 0, "to_frame": int(scene_timings[i]["frames"]),
         "frames": int(scene_timings[i]["frames"])}
        for i in chunk["scene_indices"]
    ]

    # Pre-build every stage for this chunk before launching the browser.
    scene_cues_map: dict[str, list[dict[str, Any]]] = {}
    last_user: dict[str, int] = {}
    for c in chunks:
        for sid in c.get("needs_scenes") or c["scene_ids"]:
            last_user[sid] = max(last_user.get(sid, -1), int(c["index"]))
    from .transitions import boundary_stage_id as _bid, resolve_boundary_spec

    for idx in sorted(set(u.get("scene_index") for u in units if u["kind"] == "scene")):
        if idx is None:
            continue
        scene = project.scenes[int(idx)]
        scene_cues_map[scene.id] = scene_cues(cues, scene_timings[int(idx)], fps, project.captions.html)
        build_stage(project, scene, scene_timings[int(idx)], manifest, bundle, asset_manifest)
    for u in units:
        if u["kind"] != "boundary":
            continue
        cfg = resolve_boundary_spec(project, int(u["to_index"]))
        if cfg is None:
            raise RuntimeError(
                f"boundary {u['from']}->{u['to']} has no authored __rkBoundaryCustom transition"
            )
        build_boundary_stage(
            project, bundle,
            project.scenes[int(u["from_index"])], project.scenes[int(u["to_index"])],
            cfg, _bid(u["from"], u["to"]),
        )

    server = _Server(bundle)
    encoder = VideoEncoder(
        out_path,
        fps=fps,
        width=project.width,
        height=project.height,
        settings=project.render,
        input_format="jpeg" if fmt == "jpeg" else "png",
        jpeg_quality=quality,
    )
    frames_written = 0
    render_error: BaseException | None = None
    pages: dict[str, Any] = {}
    css_settles: dict[str, bool] = {}
    # the resolved transition cfg per boundary (agent html/css/js/data)
    bnd_cfgs: dict[str, dict[str, Any]] = {}
    for u in units:
        if u["kind"] == "boundary":
            bnd_cfgs[_bid(u["from"], u["to"])] = resolve_boundary_spec(project, int(u["to_index"])) or {}

    def open_scene_page(context: Any, scene_id: str) -> Any:
        """Open (or reuse) the live page of one scene for this chunk."""
        if scene_id in pages:
            return pages[scene_id]
        idx_by_id = {t["id"]: i for i, t in enumerate(scene_timings)}
        idx = idx_by_id[scene_id]
        scene = project.scenes[idx]
        timing = scene_timings[idx]
        images = {n: e["path"] for n, e in manifest.get(scene.id, {}).items()}
        tr_cfg = scene_transitions[idx] if idx < len(scene_transitions) else {"in": None, "out": None}
        page = context.new_page()
        page.add_init_script(
            _init_script(
                project, scene, timing, images,
                scene_cues_map.get(scene.id),
                tr_cfg["in"], tr_cfg["out"],
                (emotions_all.get("scenes") or {}).get(scene.id) or {"available": False},
            )
        )
        page.goto(f"http://127.0.0.1:{server.port}/stages/{scene.id}/index.html", wait_until="load")
        deadline = time.time() + 60
        ready = False
        while time.time() < deadline:
            err = page.evaluate("window.__rkError || null")
            if err:
                raise RuntimeError(f"scene '{scene.id}' JavaScript error:\n{err}")
            if page.evaluate("window.__rkReady === true"):
                ready = True
                break
            time.sleep(0.15)
        if not ready:
            raise RuntimeError(f"scene '{scene.id}' never became ready (image/font load timeout)")
        css_settles[scene_id] = _needs_css_settle(project, scene)
        pages[scene_id] = page
        return page

    def close_scene_page(scene_id: str) -> None:
        page = pages.pop(scene_id, None)
        if page is not None:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass

    # which scenes do LATER units still need? pages close as soon as done.
    def still_needed(scene_id: str, from_unit: int) -> bool:
        for u in units[from_unit + 1:]:
            if u["kind"] == "scene" and u["scene_id"] == scene_id:
                return True
            if u["kind"] == "boundary" and scene_id in (u["from"], u["to"]):
                return True
        return False

    try:
        with sync_playwright() as p:
            LOG.debug("launching chromium")
            browser = p.chromium.launch(
                headless=True,
                args=[
                    "--force-color-profile=srgb",
                    "--hide-scrollbars",
                    "--disable-lcd-text",
                    "--font-render-hinting=none",
                    "--disable-dev-shm-usage",
                ],
            )
            LOG.debug("chromium launched")
            context = browser.new_context(
                viewport={"width": project.width, "height": project.height},
                device_scale_factor=1,
            )
            LOG.debug("context created")
            unit_t0 = time.time()
            # One combined evaluate per frame: seek + captions + beat sync
            # + transition + audio CSS variables. Shared by scene solos and
            # live boundaries (both seek the scene clocks).
            frame_js = "([t, tc, pin, pout]) => window.__rkFrame(t, tc, pin, pout)"
            for ui, unit in enumerate(units):
                if unit["kind"] == "scene":
                    idx = int(unit["scene_index"])
                    scene = project.scenes[idx]
                    timing = scene_timings[idx]
                    from_frame = int(unit.get("from_frame") or 0)
                    to_frame = int(unit.get("to_frame") if unit.get("to_frame") is not None else timing["frames"])
                    n_frames = to_frame - from_frame
                    live_in = int(timing.get("overlap_in") or 0) > 0
                    live_out = int(timing.get("overlap_out") or 0) > 0
                    page = open_scene_page(context, scene.id)
                    css_settle = css_settles.get(scene.id, False)
                    for f in range(from_frame, to_frame):
                        t = f / fps
                        tc = caption_time(timing, t, fps)
                        if live_in:
                            pin = 1.0
                        elif has_tr:
                            pin, _po = transition_params_resolved(
                                scene_transitions[idx]["in"], None, int(timing["frames"]), f, fps
                            )
                        else:
                            pin = 1.0
                        if live_out:
                            pout = 0.0
                        elif has_tr:
                            _pi, pout = transition_params_resolved(
                                None, scene_transitions[idx]["out"], int(timing["frames"]), f, fps
                            )
                        else:
                            pout = 0.0
                        page.evaluate(frame_js, [t, tc, pin, pout])
                        if css_settle or f == from_frame:
                            page.wait_for_timeout(2)
                        png = page.screenshot(
                            type="jpeg" if fmt == "jpeg" else "png",
                            quality=quality if fmt == "jpeg" else None,
                            caret="hide",
                            animations="allow",
                        )
                        encoder.write(png)
                        frames_written += 1
                        if progress and ((f - from_frame) % 20 == 0 or f == to_frame - 1):
                            elapsed = max(1e-6, time.time() - unit_t0)
                            progress(
                                {
                                    "chunk": chunk_index,
                                    "scene": scene.id,
                                    "frame": f + 1 - from_frame,
                                    "frames": n_frames,
                                    "frames_total": frames_written,
                                    "fps_render": round((f + 1 - from_frame) / elapsed, 2),
                                    "elapsed_s": round(time.time() - started, 1),
                                }
                            )
                    if not still_needed(scene.id, ui):
                        close_scene_page(scene.id)
                        if not keep_stage and last_user.get(scene.id) == chunk_index:
                            shutil.rmtree(bundle / "stages" / scene.id, ignore_errors=True)
                else:
                    # ---- the live boundary: BOTH scenes render at once ----
                    from_id, to_id = unit["from"], unit["to"]
                    d = int(unit["frames"])
                    fi, ti = int(unit["from_index"]), int(unit["to_index"])
                    pageA = open_scene_page(context, from_id)
                    pageB = open_scene_page(context, to_id)
                    tA_timing = scene_timings[fi]
                    tB_timing = scene_timings[ti]
                    nA = int(tA_timing["frames"])
                    sid_bnd = _bid(from_id, to_id)
                    bnd_page = context.new_page()
                    bnd_page.goto(
                        f"http://127.0.0.1:{server.port}/stages/{sid_bnd}/index.html", wait_until="load"
                    )
                    deadline = time.time() + 30
                    while time.time() < deadline:
                        if bnd_page.evaluate("window.__rkBndReady === true"):
                            break
                        time.sleep(0.1)
                    else:
                        raise RuntimeError(f"boundary stage {sid_bnd} never became ready")
                    bnd_js = "([p, ia, ib, cx]) => window.__rkBndFrame(p, ia, ib, cx)"
                    settleA = css_settles.get(from_id, False)
                    settleB = css_settles.get(to_id, False)
                    from_scene = project.scenes[fi]
                    to_scene = project.scenes[ti]
                    for k in range(d):
                        tA = (nA - d + k) / fps
                        tcA = caption_time(tA_timing, tA, fps)
                        tB = k / fps
                        tcB = caption_time(tB_timing, tB, fps)
                        pageA.evaluate(frame_js, [tA, tcA, 1.0, 0.0])
                        pageB.evaluate(frame_js, [tB, tcB, 1.0, 0.0])
                        if settleA or settleB or k == 0:
                            pageA.wait_for_timeout(2)
                            pageB.wait_for_timeout(2)
                        shotA = pageA.screenshot(type="jpeg", quality=88, caret="hide", animations="allow")
                        shotB = pageB.screenshot(type="jpeg", quality=88, caret="hide", animations="allow")
                        prog = (k + 1) / d
                        ctx_json = boundary_ctx(
                            project, from_scene, to_scene,
                            bnd_cfgs.get(sid_bnd) or {"duration": d / fps},
                            fps, tA,
                        )
                        bnd_page.evaluate(
                            bnd_js,
                            [
                                prog,
                                "data:image/jpeg;base64," + base64.b64encode(shotA).decode("ascii"),
                                "data:image/jpeg;base64," + base64.b64encode(shotB).decode("ascii"),
                                ctx_json,
                            ],
                        )
                        png = bnd_page.screenshot(
                            type="jpeg" if fmt == "jpeg" else "png",
                            quality=quality if fmt == "jpeg" else None,
                            caret="hide",
                            animations="allow",
                        )
                        encoder.write(png)
                        frames_written += 1
                        if progress and (k % 10 == 0 or k == d - 1):
                            progress(
                                {
                                    "chunk": chunk_index,
                                    "scene": f"boundary {from_id}->{to_id}",
                                    "frame": k + 1,
                                    "frames": d,
                                    "frames_total": frames_written,
                                    "fps_render": round((k + 1) / max(1e-6, time.time() - unit_t0), 2),
                                    "elapsed_s": round(time.time() - started, 1),
                                }
                            )
                    bnd_page.close()
                    # the outgoing scene is never needed after its boundary
                    if not still_needed(from_id, ui):
                        close_scene_page(from_id)
                        if not keep_stage and last_user.get(from_id) == chunk_index:
                            shutil.rmtree(bundle / "stages" / from_id, ignore_errors=True)
            context.close()
            browser.close()
    except BaseException as e:  # noqa: BLE001
        render_error = e
        raise
    finally:
        for pg in pages.values():
            try:
                pg.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            info = encoder.close()
        except Exception as e:  # noqa: BLE001
            if render_error is None:
                raise
            LOG.error("encoder cleanup failed after render error: %s", e)
            info = {}
        server.close()
    info["frames"] = frames_written
    info["elapsed_s"] = round(time.time() - started, 2)
    if int(chunk.get("frames") or 0) and frames_written != int(chunk["frames"]):
        raise RuntimeError(
            f"chunk {chunk_index} wrote {frames_written} frames, plan says {chunk['frames']}"
        )
    return info
