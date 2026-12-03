"""Riu Voice Engine — on-device Vietnamese TTS server.

Compatible with the CIT Voice Studio HTTP contract so the RiuStudio web app
(``packages/core/src/tts/local-cit.ts``) can talk to it unchanged:

    GET  /health
    GET  /voices
    POST /api/tts/generate-with-subtitles
"""

__version__ = "1.2.1"
