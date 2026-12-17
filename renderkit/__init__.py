"""RenderKit v9: turn HTML/CSS/JS scenes into 60fps video - drawn, felt, scored and scored to music.

Modules:
- spec: project/scene schema (what an AI agent writes)
- timeline: scene durations, frame counts, chunk plan, audio placement
- assets: URL/file scene images + designed procedural fallback (no AI generation)
- audiofx: band envelope analysis for audio-reactive visuals
- voice: Kokoro TTS
- captions: faster-whisper word timestamps + sentence-aware cue building
- browser: Chromium frame renderer - deterministic clock, beat sync, RKFX,
  the v8 drawing kit (rk.vec/rk.human) and the emotion layer
- emotion: the 28-emotion go_emotions scorer (keyless, fail-soft)
- bgm: AI background music - one track (music) or one per act (bgm_tracks),
  each composed from its own dominant emotion
- transitions: the v8 authored-transition contract (zero prebuilt looks)
- encode: FFmpeg segments, join, mux, posters, hover previews
- render: prepare / render-chunk / join orchestrator
- creative: creative catalog, visual cookbook, transition guide + playbook
- instabox: InstaBox preview sandboxes
- github: dispatch renders and poll GitHub Actions
- gallery: static gallery index builder
- mcp_server: MCP tools for AI agents
"""

__version__ = "9.0.0"
