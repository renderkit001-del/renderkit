"""RenderKit: turn HTML/CSS/JS scenes into 60fps video.

Modules:
- spec: project/scene schema (what an AI agent writes)
- timeline: scene durations, frame counts, chunk plan, audio placement
- assets: URL/file scene images + designed procedural fallback (no AI generation)
- audiofx: band envelope analysis for audio-reactive visuals
- voice: Kokoro TTS
- captions: faster-whisper word timestamps + cue building
- browser: Chromium frame renderer with a deterministic virtual clock, beat sync and RKFX
- encode: FFmpeg segments, join, mux, posters, hover previews
- render: prepare / render-chunk / join orchestrator
- creative: creative catalog + storytelling playbook for MCP
- instabox: InstaBox preview sandboxes
- github: dispatch renders and poll GitHub Actions
- gallery: static gallery index builder
- mcp_server: MCP tools for AI agents
"""

__version__ = "6.0.0"
