# Social graphics

A `GraphicProject` renders static social assets from the same HTML/CSS/JS stage used for video. There are no templates: each slide is the agent's own markup and styling.

## Kinds and exact sizes

| Kind | Size | Slides | Output |
| --- | --- | --- | --- |
| `instagram_carousel` | 1080x1350 | 1-20 | PNG/JPEG slides + ZIP |
| `instagram_single` | 1080x1350 | 1 | PNG/JPEG |
| `youtube_thumbnail` | 1280x720 | 1 | PNG, JPEG if >2MB |
| `youtube_banner` | 2560x1440 | 1 | PNG, JPEG if >6MB |
| `logo` | 1080x1080 | 1-4 | Transparent PNG |

YouTube banner safe area: YouTube displays a **1546x423** central region on desktop and crops the rest on TV/mobile. Keep the key text/mark inside that rectangle. The rendered file is always the full 2560x1440; nothing is burned in. **v6 also exports, next to every banner:**

- `<slide>-safe.png` — the exact 1546x423 crop YouTube will show, so a bad cutoff is visible *before* uploading;
- `<slide>-guides.png` — the full banner with the safe rectangle and the desktop strip outlined, for authoring.

Both are attached to the release and published to the gallery with the pack (`safe_url` / `guides_url` on each slide entry).

File-size limits are enforced: thumbnails fall back to JPEG above 1.8MB, banners above 5.5MB, Instagram above 7.5MB. Logos stay transparent PNG.

## Spec

```json
{
  "id": "discipline-carousel",
  "title": "Discipline Is a System",
  "kind": "instagram_carousel",
  "slides": [
    {"id": "cover", "html": "<h1>DISCIPLINE IS A SYSTEM</h1>", "css": "...", "capture_time": 2.4},
    {"id": "small", "html": "...", "css": "..."}
  ]
}
```

| Field | Type | Notes |
| --- | --- | --- |
| `kind` | enum | Platform target. |
| `width` / `height` | int | Default per kind; override allowed (even, 256-3840). |
| `transparent` | bool | Logo default true. |
| `slides` | object[] | Unique ids; per-kind limits. |
| `assets` | object[] | Fonts/frameworks bundled with `{{asset:name}}`. |
| `render` | object | image_workers, screenshot_format, jpeg_quality. |

Each slide supports `html`, `css`, `js`, `images` (optional URL assets), `capture_time` (0-30s scene time), `background`, and `data`. CSS animations are paused and seeked to `capture_time`, so reveals are deterministic.

## Render and publish

```bash
renderkit graphic examples/graphics/instagram-carousel-discipline.json --out out
```

Outputs: `slides/01-<id>.png`, `preview.mp4` (60fps, 2s per slide), `carousel.zip` for carousels, `graphic.json`. `renderkit graphic-publish` uploads the pack to `media/graphics/<id>/` and merges `media/graphics.json`.

The `graphics.yml` workflow renders one pack per run and publishes it to the Graphics tab. It is triggered by `repository_dispatch` event `graphics.request` or manually.

## MCP

- `renderkit_create_graphic(project, graphic_id?, wait?)` — dispatches the graphics workflow (or renders locally with `RENDERKIT_MCP_MODE=local`).
- `renderkit_list_graphics()` / `renderkit_get_graphic(id)` — gallery data.
- Graphics do not create InstaBox previews by default; the preview MP4 is in the gallery.

## Creative notes

- Use `position:absolute; inset:0` and `overflow:hidden` on the slide root.
- Keep text away from edges for Instagram safe zones (roughly 60px).
- Thumbnail text should stay legible at 320px wide: large type, strong contrast, one focal element, three words maximum (`examples/graphics/youtube-thumbnail-renderkit.json`).
- Banner text must fit the 1546x423 safe area; decorative elements can extend outside. Check the `-safe.png` export before uploading (`examples/graphics/youtube-banner-renderkit.json` keeps every readable element inside the strip).
- Logo output is transparent; avoid a full-bleed background if transparency is intended.
- The v6 scene layers are available in slides too: beat sync needs narration (graphics have none), but `rk.easing`, `rk.track`, `rk.spring`, `rk.noise`, `rk.mat4` and `rk.rig2d` all work at `capture_time`.
