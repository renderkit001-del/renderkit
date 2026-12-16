"""RenderKit: turn HTML/CSS/JS scenes into 60fps video.

Modules:
- spec: project/scene schema (what an AI agent writes)
- timeline: scene durations, frame counts, chunk plan, audio placement
- assets: Cloudflare Workers AI image generation
- voice: Kokoro TTS
- captions: faster-whisper word timestamps + cue building
- browser: Chromium frame renderer with a deterministic virtual clock
- encode: FFmpeg segments, join, mux, posters
- render: prepare / render-chunk / join orchestrator
- instabox: InstaBox preview sandboxes
- github: dispatch renders and poll GitHub Actions
- gallery: static gallery index builder
- mcp_server: MCP tools for AI agents
"""

__version__ = "5.0.0"
