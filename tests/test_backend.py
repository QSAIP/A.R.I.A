"""A deterministic backend for integration tests only."""
def infer(request, options):
    return {"text": request.get("text") or "test transcript", "backend": "test_backend"}

BACKENDS = {"test_backend": infer}
