---
title: Sound, pictures and small models
sdk: docker
app_port: 7860
pinned: false
license: mit
---

Runs one model of Transformers, Diffusers or Pocket TTS: speech to text, text to speech, pictures,
classification or translation. It never runs the code of a repository, checks each picture that it
makes, and keeps nothing.

The variables of the Space name the model: `application/spaces/publish.py` writes them from the
catalogue. The Space must stay private: it has no authentication of its own.
