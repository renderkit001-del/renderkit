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

import functools
import html
import http.server
import json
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
  const _sgn = (dir) => ({
    sx: dir === 'left' ? -1 : dir === 'right' ? 1 : 0,
    sy: dir === 'up' ? -1 : dir === 'down' ? 1 : 0,
  });

  function trStyles(el, ov, o) {
    o = o || {};
    el.style.opacity = o.opacity === undefined ? '1' : String(o.opacity);
    el.style.transform = o.transform || 'none';
    el.style.transformOrigin = o.origin || 'center center';
    el.style.clipPath = o.clip || 'none';
    el.style.filter = o.filter || 'none';
    if (ov) {
      ov.style.opacity = o.ovOpacity === undefined ? '0' : String(o.ovOpacity);
      // Longhands only, never the background shorthand: assigning the
      // shorthand and then clearing background-size would reset the layer
      // geometry parsed out of it (doors/jam panels would stretch).
      ov.style.backgroundImage = o.ovImg || 'none';
      ov.style.backgroundColor = o.ovColor || 'transparent';
      ov.style.backgroundSize = o.ovBgSize || '';
      ov.style.backgroundPosition = o.ovBgPos || '';
      ov.style.backgroundRepeat = o.ovBgRepeat || '';
      ov.style.clipPath = o.ovClip || 'none';
    }
  }

  const _pc = (pts) => pts.map((p) => p[0] + '% ' + p[1] + '%').join(',');
  // Staircase polygon: n horizontal rows (axis 'h') or vertical columns ('v'),
  // anchored at the left/top (or mirrored). edges[i] = 0..100 coverage of row i.
  function stairPoly(edges, axis, mirror) {
    const n = edges.length, seg = 100 / n, pts = [];
    const fx = (e) => Math.max(0, Math.min(100, mirror ? 100 - e : e));
    pts.push(axis === 'h' ? [mirror ? 100 : 0, 0] : [0, mirror ? 100 : 0]);
    for (let i = 0; i < n; i++) {
      const a = i * seg, b = (i + 1) * seg, e = fx(edges[i]);
      if (axis === 'h') { pts.push([e, a], [e, b]); } else { pts.push([a, e], [b, e]); }
    }
    pts.push(axis === 'h' ? [mirror ? 100 : 0, 100] : [100, mirror ? 100 : 0]);
    return 'polygon(' + _pc(pts) + ')';
  }
  function staggerEdges(progress, rows, stagger, zig) {
    const out = [];
    for (let i = 0; i < rows; i++) {
      let pi = progress * (1 + stagger) - i * stagger / rows;
      if (zig && (i % 2)) pi -= stagger * 0.5;
      out.push((1 - Math.max(0, Math.min(1, pi))) * 100);
    }
    return out;
  }
  // Wavy-edge wipe polygon (ripple): covered region anchored at the leading
  // side, opposite edge = base + travelling sine that flattens at completion.
  function wavePoly(progress, axis, mirror) {
    const pts = [];
    const amp = (1 - progress) * 9;
    const push = (u, v) => pts.push(axis === 'h' ? [u, v] : [v, u]);
    push(mirror ? 100 : 0, 0);
    for (let i = 0; i <= 20; i++) {
      const u = i * 5;
      let b = (1 - progress) * 100 + Math.sin((u / 100) * Math.PI * 6 + progress * 6.28) * amp;
      b = Math.max(-9, Math.min(109, b));
      push(mirror ? 100 - b : b, u);
    }
    push(mirror ? 100 : 0, 100);
    return 'polygon(' + _pc(pts) + ')';
  }
  const GRAIN_BG = "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23n)' opacity='1'/%3E%3C/svg%3E\")";

  function trApply(cfg, el, ov, entering, p) {
    const type = cfg.type;
    const e = entering ? _ez(cfg.ease || 'linear', p) : 1;   // entrance progress
    const x = entering ? 0 : _ez(cfg.easeOut || 'linear', p); // exit progress
    const q = entering ? e : x;                              // active-phase progress
    const iq = 1 - q;                                        // intensity left
    // Once the entrance is complete the scene must sit at an EXACT identity
    // (transform/clip/filter 'none'): a leftover 'scale(1)' or 'perspective()
    // rotateY(0deg)' would keep the scene on an extra compositing layer for
    // the whole scene and shadow any 3D context inside it.
    if (entering && e >= 1) { trStyles(el, ov, {}); return; }
    const amt = cfg.amount === undefined ? 0.5 : cfg.amount;
    const soft = cfg.soft === undefined ? 0.5 : cfg.soft;
    const c1 = cfg.color || '#000000';
    const c2 = cfg.color2 || '';
    const d = cfg.dir || 'left';
    const sg = _sgn(d);
    const sx = sg.sx || 0, sy = sg.sy || 0;
    let o = {};
    switch (type) {
      case 'dip':
        o = { ovOpacity: entering ? 1 - e : x, ovColor: c1 };
        break;
      case 'fade':
        o = { opacity: entering ? e : 1 - x };
        break;
      case 'slide':
        o = { transform: 'translateX(' + (entering ? -sx * 100 * (1 - e) : sx * 100 * x) + '%)' };
        break;
      case 'push':
        o = entering
          ? { transform: 'translateX(' + -sx * 100 * (1 - e) + '%) scale(' + (1 + 0.05 * iq) + ')' }
          : { transform: 'translateX(' + sx * 100 * x + '%) scale(' + (1 - 0.05 * x) + ')' };
        break;
      case 'whip': {
        const tx = entering ? -sx * 120 * (1 - e) : sx * 120 * x;
        o = { transform: 'translateX(' + tx + '%)', filter: 'blur(' + (14 * iq) + 'px)' };
        break;
      }
      case 'lift':
        o = { transform: 'translateY(' + (entering ? -sy * 100 * (1 - e) : sy * 100 * x) + '%)' };
        break;
      case 'roll':
        o = { transform: (entering
          ? 'translateX(' + -sx * 100 * (1 - e) + '%) rotate(' + sx * 10 * (1 - e) + 'deg)'
          : 'translateX(' + sx * 100 * x + '%) rotate(' + sx * 10 * x + 'deg)') };
        break;
      case 'swing':
        o = { transform: (entering
          ? 'translateX(' + -sx * 45 * (1 - e) + '%) rotate(' + sx * 14 * (1 - e) + 'deg)'
          : 'translateX(' + sx * 45 * x + '%) rotate(' + sx * 14 * x + 'deg)') };
        break;
      case 'shake': {
        const jx = Math.sin(p * 80) * 7 * amt * iq;
        const jy = Math.cos(p * 66) * 5 * amt * iq;
        o = { transform: 'translate(' + jx + 'px,' + jy + 'px) scale(' + (1 + 0.06 * iq) + ')' };
        break;
      }
      case 'tilt': {
        const rot = (sx ? 'rotateY(' : 'rotateX(') + ((sx || sy) * (entering ? 32 * (1 - e) : 32 * x)) * (sx ? 1 : 1) + 'deg)';
        o = { transform: 'perspective(900px) ' + rot };
        break;
      }
      case 'flip':
        o = entering
          ? { transform: 'perspective(1100px) rotateY(' + -sx * 90 * (1 - e) + 'deg)', opacity: Math.min(1, 0.15 + 0.85 * e) }
          : { transform: 'perspective(1100px) rotateY(' + sx * 90 * x + 'deg)', opacity: 1 - x };
        break;
      case 'spin':
        o = entering
          ? { transform: 'rotate(' + sx * 180 * (1 - e) + 'deg) scale(' + (0.7 + 0.3 * e) + ')', opacity: Math.min(1, 0.2 + 0.8 * e) }
          : { transform: 'rotate(' + sx * 180 * x + 'deg) scale(' + (1 - 0.3 * x) + ')', opacity: 1 - x };
        break;
      case 'zoom': {
        const k = d === 'out' ? -0.25 : 0.25;
        o = { transform: 'scale(' + (entering ? 1 + k * (1 - e) : 1 + k * x) + ')', opacity: entering ? 1 : Math.min(1, 1 - 0.15 * x) };
        break;
      }
      case 'dolly':
        o = { transform: 'scale(' + (entering ? 1 + 0.5 * (1 - e) : 1 + 0.5 * x) + ')', filter: 'blur(' + (8 * iq) + 'px)' };
        break;
      case 'drop':
        o = { transform: 'translateY(' + (entering ? -110 * (1 - e) : 110 * x) * (sy >= 0 ? 1 : -1) + '%)' };
        break;
      case 'rise':
        o = { transform: 'translateY(' + (entering ? 110 * (1 - e) : -110 * x) * (sy >= 0 ? 1 : -1) + '%)' };
        break;
      case 'wipe': {
        const clip = d === 'left'
          ? (entering ? 'inset(0 0 0 ' + (100 * (1 - e)) + '%)' : 'inset(0 ' + (100 * x) + '% 0 0)')
          : (entering ? 'inset(0 ' + (100 * (1 - e)) + '% 0 0)' : 'inset(0 0 0 ' + (100 * x) + '%)');
        o = d === 'left' || d === 'right'
          ? { clip }
          : { clip: d === 'up'
            ? (entering ? 'inset(0 0 ' + (100 * (1 - e)) + '% 0)' : 'inset(' + (100 * x) + '% 0 0 0)')
            : (entering ? 'inset(' + (100 * (1 - e)) + '% 0 0 0)' : 'inset(0 0 ' + (100 * x) + '% 0)') };
        break;
      }
      case 'wipe-soft': {
        const F = Math.max(2, soft * 16);
        const ang = d === 'left' ? 90 : d === 'right' ? 270 : d === 'up' ? 180 : 0;
        const lead = 100 * (entering ? e : x);
        const lo = Math.max(0, lead - F), hi = Math.min(100, lead + F);
        o = { ovOpacity: 1, ovImg: 'linear-gradient(' + ang + 'deg, transparent ' + lo + '%, ' + c1 + ' ' + hi + '%)' };
        break;
      }
      case 'jam': {
        const k = (entering ? 1 - e : 1 - x) * 100;
        o = {
          ovOpacity: 1,
          ovImg: 'linear-gradient(' + c1 + ',' + c1 + '), linear-gradient(' + c1 + ',' + c1 + ')',
          ovBgPos: '0 0, 100% 100%',
          ovBgSize: k + '% 50%, ' + k + '% 50%',
          ovBgRepeat: 'no-repeat, no-repeat',
        };
        break;
      }
      case 'doors': {
        const k = (entering ? 1 - e : 1 - x) * 100;
        o = {
          ovOpacity: 1,
          ovImg: 'linear-gradient(' + c1 + ',' + c1 + '), linear-gradient(' + c1 + ',' + c1 + ')',
          ovBgPos: '0 0, 100% 0',
          ovBgSize: k + '% 100%, ' + k + '% 100%',
          ovBgRepeat: 'no-repeat, no-repeat',
        };
        break;
      }
      case 'blinds': {
        const rows = 10;
        const axis = d === 'up' || d === 'down' ? 'v' : 'h';
        const mirror = d === 'right' || d === 'down';
        o = { ovOpacity: 1, ovColor: c1, ovClip: stairPoly(staggerEdges(entering ? e : 1 - x, rows, 0.5, false), axis, mirror) };
        break;
      }
      case 'venetian': {
        const rows = 10;
        o = { ovOpacity: 1, ovColor: c1, ovClip: stairPoly(staggerEdges(entering ? e : 1 - x, rows, 0.5, false), 'v', false) };
        break;
      }
      case 'slice': {
        const rows = 12;
        const axis = d === 'up' || d === 'down' ? 'v' : 'h';
        const mirror = d === 'right' || d === 'down';
        o = { ovOpacity: 1, ovColor: c1, ovClip: stairPoly(staggerEdges(entering ? e : 1 - x, rows, 1.1, true), axis, mirror) };
        break;
      }
      case 'iris': {
        const r = (entering ? e : 1 - x) * 75;
        o = { ovOpacity: 1, ovImg: 'radial-gradient(circle at 50% 50%, transparent ' + r + '%, ' + c1 + ' ' + r + '%)' };
        break;
      }
      case 'diamond': {
        const dd = (entering ? 1 - e : 1 - x) * 75;
        o = { ovOpacity: 1, ovColor: c1, ovClip: 'polygon(' + _pc([[50, 50 - dd], [50 + dd, 50], [50, 50 + dd], [50 - dd, 50]]) + ')' };
        break;
      }
      case 'luma': {
        const r = (entering ? e : 1 - x) * 120;
        o = {
          ovOpacity: 1,
          ovImg: 'radial-gradient(circle at 25% 25%, transparent ' + r + '%, ' + c1 + ' ' + Math.min(160, r + 8) + '%)',
          filter: 'brightness(' + (1 + 0.3 * iq) + ')',
        };
        break;
      }
      case 'ripple': {
        const axis = d === 'up' || d === 'down' ? 'v' : 'h';
        const mirror = d === 'right' || d === 'down';
        o = { ovOpacity: 1, ovColor: c1, ovClip: wavePoly(entering ? e : 1 - x, axis, mirror) };
        break;
      }
      case 'flash':
        o = { ovOpacity: entering ? Math.pow(1 - e, 2) * (0.4 + 0.6 * amt) : Math.sin(Math.min(1, x) * Math.PI) * (0.4 + 0.6 * amt), ovColor: c2 || '#ffffff' };
        break;
      case 'strobe': {
        const blink = Math.floor(Math.max(0, Math.min(1, q)) * 7) % 2 ? 1 : 0;
        o = { ovOpacity: blink * (0.3 + 0.7 * amt) * (1 - q * 0.5), ovColor: c1 };
        break;
      }
      case 'burn':
        o = {
          ovOpacity: entering ? 1 - e : x,
          ovImg: 'radial-gradient(circle at 50% 62%, ' + (c2 || '#ff7a1a') + ' 0%, ' + c1 + ' 72%)',
          filter: 'sepia(' + (0.5 * iq) + ') brightness(' + (1 + 0.35 * iq) + ') saturate(' + (1 + iq) + ')',
        };
        break;
      case 'leak': {
        const pos = entering ? -100 + e * 200 : 100 + x * 60;
        o = { ovOpacity: 0.9, ovImg: 'linear-gradient(105deg, transparent 38%, ' + (c2 || '#ffb347') + ' 46%, ' + c1 + ' 52%, transparent 68%)', ovBgSize: '300% 100%', ovBgPos: pos + '% 50%', ovBgRepeat: 'no-repeat' };
        break;
      }
      case 'glitch': {
        const st = Math.floor(Math.max(0, Math.min(1, q)) * 10) / 10;
        const jx = Math.sin(st * 97.13) * 14 * amt;
        const jy = Math.cos(st * 57.7) * 9 * amt;
        o = {
          transform: 'translate(' + jx * iq + 'px,' + jy * iq + 'px)',
          filter: 'hue-rotate(' + (25 * iq) + 'deg) contrast(' + (1 + 0.5 * iq) + ') saturate(1.3)',
          ovOpacity: 0.5 * iq,
          ovImg: 'repeating-linear-gradient(0deg, rgba(0,255,240,.22) 0 2px, transparent 2px 5px, rgba(255,0,120,.18) 5px 7px, transparent 7px 11px)',
        };
        break;
      }
      case 'rgb':
        o = {
          transform: 'translateX(' + (Math.sin(q * 40) * 3 * iq) + 'px)',
          filter: 'hue-rotate(' + (20 * iq) + 'deg) saturate(' + (1 + iq) + ')',
          ovOpacity: iq,
          ovImg: 'linear-gradient(90deg, rgba(255,0,60,.5), transparent 12%), linear-gradient(270deg, rgba(0,255,220,.5), transparent 12%)',
        };
        break;
      case 'pixel':
        o = { filter: 'blur(' + (10 * iq) + 'px) contrast(' + (1 + 1.1 * iq) + ') saturate(1.25)' };
        break;
      case 'grain':
        o = { filter: 'contrast(' + (1 + 0.2 * iq) + ')', ovOpacity: 0.85 * iq, ovImg: GRAIN_BG, ovBgSize: '300px 300px', ovBgRepeat: 'repeat' };
        break;
      case 'morph':
        o = { transform: 'scale(' + (1 + 0.07 * iq) + ')', filter: 'blur(' + (9 * iq) + 'px)' };
        break;
      case 'cube':
        o = { transform: (entering
          ? 'perspective(1100px) rotateY(' + -sx * 90 * (1 - e) + 'deg) translateZ(0px)'
          : 'perspective(1100px) rotateY(' + sx * 90 * x + 'deg)') };
        break;
      case 'door':
        o = {
          origin: (sx < 0 ? 'left' : 'right') + ' center',
          transform: 'perspective(1000px) rotateY(' + ((sx < 0 ? -1 : 1) * 75 * (entering ? 1 - e : x)) + 'deg)',
        };
        break;
      case 'page':
        o = {
          origin: (sx < 0 ? 'left' : 'right') + ' center',
          transform: 'perspective(1000px) rotateY(' + ((sx < 0 ? -1 : 1) * 100 * (entering ? 1 - e : x)) + 'deg)',
          filter: 'brightness(' + (1 - 0.35 * iq) + ')',
        };
        break;
      case 'card':
        o = {
          origin: 'center ' + (d === 'down' ? 'top' : 'bottom'),
          transform: 'perspective(1000px) rotateX(' + (d === 'down' ? 1 : -1) * 75 * (entering ? 1 - e : x) + 'deg)',
        };
        break;
      default:
        o = {};
    }
    trStyles(el, ov, o);
  }

  window.__rkTransition = (cfgIn, cfgOut, pin, pout) => {
    const el = document.getElementById('rk-scene');
    const overlayEl = document.getElementById('rk-transition');
    if (!el) return;
    const entering = !(pout > 0);
    const cfg = entering ? cfgIn : cfgOut;
    if (cfg && cfg.type === 'custom') {
      // Fully agent-authored transition: the engine only publishes progress.
      // CSS custom properties (readable by any rule) plus an optional JS hook
      // give the agent complete freedom; the engine imposes no preset look.
      try {
        document.documentElement.style.setProperty('--rk-pin', String(pin));
        document.documentElement.style.setProperty('--rk-pout', String(pout));
      } catch (e) {}
      if (typeof window.__rkTransitionCustom === 'function') {
        // Keep the overlay container visible; the agent's own HTML/CSS/JS
        // decides what is seen (set before the call so a hook value wins).
        if (overlayEl) overlayEl.style.opacity = '1';
        try { window.__rkTransitionCustom(pin, pout, el, overlayEl); } catch (e) { console.error(e); }
        return;
      }
      // No hook: reveal the agent's overlay like a dip so the HTML/CSS alone
      // still reads as an entrance/exit.
      window.__rkSetFade(Math.max(1 - pin, pout));
      return;
    }
    if (!cfg) { trStyles(el, overlayEl, {}); return; }
    trApply(cfg, el, overlayEl, entering, entering ? pin : pout);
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
    setVar('--rk-sentence', String(sentence.index));
    setVar('--rk-sentences', String(sentence.count));
    setVar('--rk-sp', sentence.progress.toFixed(4));
    setVar('--rk-shue', String(sentence.hue));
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
  window.rkfx = rk;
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
    tr = project.transition
    # A custom transition paints itself: the overlay container must stay
    # transparent so the agent's own html/css is the only thing added on top.
    # The dip colour only matters for the built-in primitives.
    transition_color = (tr.color if tr and tr.type != "custom" else "transparent")
    transition_html = ""
    transition_css = ""
    transition_js = ""
    if tr and tr.type == "custom":
        # The transition is authored from scratch by the agent: overlay HTML,
        # CSS (free to use --rk-pin/--rk-pout) and an optional JS hook.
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
        # v7: the scene's resolved entrance/exit transition configs. tr may
        # also be "custom" (project-level), which the JS custom path handles.
        "tr": tr_in,
        "tro": tr_out,
    }
    return CLOCK_JS.replace("window.__RK_INIT || {}", json.dumps(payload)) + "\n" + RKFX_JS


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
    """(type, progress_in, progress_out) for a frame - v6-compatible helper.

    With no per-scene transitions this is exactly the v6 behaviour: one
    transition config, the same duration in and out.
    """
    tr = project.transition
    if not tr:
        return "none", 1.0, 0.0
    cfg = normalize_transition(tr, project.id, 0)
    pin, pout = transition_params_resolved(cfg, cfg, n_frames, frame, fps)
    return tr.type, pin, pout


def transition_alpha(project: Project, n_frames: int, frame: int, fps: int) -> float:
    """Overlay opacity for dip/fade (kept for callers/tests)."""
    tr = project.transition
    if not tr or tr.type not in ("dip", "fade"):
        return 0.0
    kind, pin, pout = transition_params(project, n_frames, frame, fps)
    if kind == "dip":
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
    if project.transition and project.transition.type == "custom":
        blob += " " + (project.transition.css or "") + " " + (project.transition.html or "")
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
    fmt = project.render.screenshot_format
    quality = jpeg_quality or project.render.jpeg_quality
    # v7: resolve the per-scene entrance/exit transitions once (same pure
    # function prepare uses, so both sides always agree).
    scene_transitions = resolve_scene_transitions(project)
    has_tr = bool(project.transition) or any(s.transition for s in project.scenes)

    # Pre-build every stage for this chunk before launching the browser.
    scene_cues_map: dict[str, list[dict[str, Any]]] = {}
    for idx in chunk["scene_indices"]:
        scene = project.scenes[idx]
        scene_cues_map[scene.id] = scene_cues(cues, scene_timings[idx], fps, project.captions.html)
        build_stage(project, scene, scene_timings[idx], manifest, bundle, asset_manifest)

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
            for idx in chunk["scene_indices"]:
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
                    )
                )
                LOG.debug("page created for scene %s", scene.id)
                page.goto(f"http://127.0.0.1:{server.port}/stages/{scene.id}/index.html", wait_until="load")
                LOG.debug("page loaded scene %s", scene.id)
                # Do NOT use wait_for_function here: its default polling uses rAF,
                # which the virtual clock parks until the first seek. Poll via evaluate.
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

                n_frames = int(timing["frames"])
                css_settle = _needs_css_settle(project, scene)
                scene_t0 = time.time()
                # One combined evaluate per frame: seek + captions + beat sync
                # + transition + audio CSS variables. This is the hot loop; a
                # single CDP round trip per frame keeps the Python side cheap.
                # Playwright passes the argument list as one parameter, so the
                # destructuring form is required (as in the v5 transition call).
                frame_js = "([t, tc, pin, pout]) => window.__rkFrame(t, tc, pin, pout)"
                for f in range(n_frames):
                    t = f / fps
                    tc = caption_time(timing, t, fps)
                    if has_tr:
                        pin, pout = transition_params_resolved(
                            tr_cfg["in"], tr_cfg["out"], n_frames, f, fps
                        )
                    else:
                        pin, pout = 1.0, 0.0
                    page.evaluate(frame_js, [t, tc, pin, pout])
                    if css_settle or f == 0:
                        # Give the compositor one real frame to commit the
                        # seeked CSS animation state before capturing. Only
                        # CSS-animation scenes pay this cost.
                        page.wait_for_timeout(2)
                    png = page.screenshot(
                        type="jpeg" if fmt == "jpeg" else "png",
                        quality=quality if fmt == "jpeg" else None,
                        caret="hide",
                        animations="allow",
                    )
                    encoder.write(png)
                    frames_written += 1
                    if progress and (f % 20 == 0 or f == n_frames - 1):
                        elapsed = max(1e-6, time.time() - scene_t0)
                        progress(
                            {
                                "chunk": chunk_index,
                                "scene": scene.id,
                                "frame": f + 1,
                                "frames": n_frames,
                                "frames_total": frames_written,
                                "fps_render": round((f + 1) / elapsed, 2),
                                "elapsed_s": round(time.time() - started, 1),
                            }
                        )
                page.close()
                if not keep_stage:
                    shutil.rmtree(bundle / "stages" / scene.id, ignore_errors=True)
            context.close()
            browser.close()
    except BaseException as e:  # noqa: BLE001
        render_error = e
        raise
    finally:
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
    return info
