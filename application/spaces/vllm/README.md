---
title: Large language model
sdk: docker
app_port: 7860
pinned: false
license: mit
---

Serves one large language model with vLLM, in the format of the OpenAI API.

The variables of the Space name the model: `application/spaces/publish.py` writes them from the
catalogue. The Space must stay private: it has no authentication of its own.
