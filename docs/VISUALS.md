# Visuals (v8): draw the script, don't type it

v8's one hard rule: **text explains, art sells.** A script like *"a boy works
at home vs the gym"* must show a boy, a room, a gym - not a headline that says
BOY. The engine ships two construction kits that make any noun drawable:

- **`rk.vec`** - an SVG construction kit: paths, rounded rects, capsules
  (the limb primitive), stars, ellipses, organic noise-warped blobs, wavy
  lines, linear/radial gradients. Pure builders, zero preset art.
- **`rk.human`** - a parametric posable biped on the v6 bone system: 17
  joints (pelvis, spine, chest, neck, head, arms with elbows, hands, legs
  with knees, feet), proportions and pose fully agent-controlled, painted
  with the agent's own style object.

Both are injected into every scene alongside RKFX - no download, no
framework, works in plain DOM/SVG/canvas scenes.

## rk.vec in one breath

```js
const s = rk.vec.svg('#stage');               // mount (or null), returns {root, defs, g, el, w, h}
const g = s.g('room');                        // named group
rk.vec.add(g, rk.vec.roundRect(200, 300, 520, 320, 18), {fill: '#1e293b'});
rk.vec.add(g, rk.vec.capsule(240, 360, 700, 360, 8), {fill: '#64748b'});
const sun = rk.vec.gradRadial(s, 'sun', [[0, '#fde68a'], [1, '#f59e0b']]);
rk.vec.add(s.g('sky'), rk.vec.blob(960, 220, 130, {seed: 7, wobble: .12}), {fill: sun});
```

Builders (all return a path `d` string unless noted):

| Builder | What it makes |
| --- | --- |
| `vec.path([['M',x,y],['L',...],['C',...],['Q',...],['A',...],['Z']])` | full control, absolute commands |
| `vec.roundRect(x,y,w,h,r)` | panel, card, window, plate |
| `vec.capsule(x1,y1,x2,y2,r)` | **thick line** - limbs, ropes, tubes, desk edges |
| `vec.poly(pts, close)` / `vec.star(cx,cy,r1,r2,n,rot)` / `vec.ellipse(cx,cy,rx,ry)` | shapes |
| `vec.blob(cx,cy,r,{seed,wobble,points})` | organic form (clouds, hair, shrubs) - deterministic per seed |
| `vec.wavePath(x1,y1,x2,y2,amp,periods,close)` | water, flags, energy |
| `vec.grad(s,'id',stops,{...})` / `vec.gradRadial(...)` | gradients -> `fill: 'url(#id)'` |
| `vec.add(group, d, {fill, stroke, lw, op, dash, tf})` | drop a path into a group |

`vec.attrs(el, {...})` sets raw attributes; `s.el('text', {...})` creates any
SVG element.

## rk.human in one breath

```js
const rig = rk.human.rig({height: 520});            // proportions overridable
const joints = rig.joints({                          // pose: degrees or [[t,deg],..] tracks
  armR: [[0, -20], [1, 55]], foreR: 90,              // e.g. a curl
  legL: 5, spine: 2 + Math.sin(rk.t * 1.4) * 1.6,    // breathing idle
}, rk.t, {x: 300, y: 940});                          // root offset
rk.human.draw(s, joints, {                            // paint with YOUR style
  skin: '#f0c9a6', h: 520, hair: '#232833',
  face: true, faceColor: '#232833', limbR: 11, headR: .06,
}, parentGroup);
```

- `rig.joints(pose, t, {x, y})` solves the skeleton; angles **add to rest
  angles** and parents compose (a forearm angle is relative to its upper arm).
- `rig.byId(joints)` gives `{pelvis, spine, chest, neck, head, armL, foreL,
  handL, ..., legL, shinL, footL, ...}` with `{x, y, tx, ty, angle}` each -
  perfect for attaching props (a dumbbell in `handR`, a tee over `chest`).
- `rk.human.draw(svgApi, joints, style, parentGroup?)` paints the figure.
  **Pass a persistent parent group and clear it per frame** - without it
  every call appends a new group and old poses stack up.
- Style is 100% yours: `skin`, `hair`, `face`, `faceColor`, `limbR`, `headR`,
  `head: 'none'` (draw your own), `front` (re-paint the far side on top for
  crossing poses), `op`.

## The per-frame pattern

Draw static environment ONCE; redraw only what moves, into a group you clear:

```js
const s = rk.vec.svg('#stage');
// ...static room drawn once into s.g('room')...
const fg = s.g('live');
const rig = rk.human.rig({height: 500});
const frame = () => {
  fg.innerHTML = '';                                // only the moving layer
  const j = rig.joints({...}, rk.t, {x: 620, y: 950});
  rk.human.draw(s, j, {skin: '#f0c9a6', h: 500, hair: '#232833', face: true}, fg);
  const m = rig.byId(j);
  rk.vec.add(fg, rk.vec.capsule(m.handR.tx - 34, m.handR.ty, m.handR.tx + 34, m.handR.ty, 9), {fill: '#8b93a1'});
};
frame();
const loop = () => { frame(); requestAnimationFrame(loop); };   // rAF is virtualized
requestAnimationFrame(loop);
```

Motion must stay a function of time (`rk.t`) - the deterministic clock rule
applies to drawn scenes exactly like DOM scenes.

## The cookbook

`renderkit_visual_cookbook()` (MCP) returns complete, copy-paste recipes:

- **People**: standing boy (with tee/shorts), walking cycle, lifting reps,
  typing at a desk, expressive faces that follow the emotion vars
- **Environments**: home room (window, desk, lamp glow, bed), iron gym
  (mirror wall, dumbbell rack, bench, bass-reactive light strip), street,
  nature (hills + parallax clouds + trees), space (nebula + starfield)
- **Objects**: dumbbell, phone, laptop, bed, house - each a tiny function
  you restyle
- **Motion**: idle breathing, camera push, parallax, float
- **Composition rules**: ground the figure (pelvis = hip height), one light
  source, silhouettes for far background, match the drawing temperature to
  `--rk-emo-hue`

And the flagship: **`examples/boy-home-vs-gym.json`** - the user's exact
scenario drawn end to end: a boy typing in a warm room vs the same boy
curling a dumbbell in an iron gym, mood palette from the 28-emotion model,
AI BGM from the emotion arc, four different authored transitions. Render it
once and read every line - it is the pattern for every drawn video.
