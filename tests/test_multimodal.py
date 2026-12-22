from ml import predict


def test_image_claim_uses_evidence_pipeline_not_clip(monkeypatch):
    """Image captions are fact-checked; visual similarity is not a truth verdict."""
    class Orchestrator:
        def verify_text(self, **_):
            return {"label": "Unverifiable", "confidence": 0.0, "clipScore": 0.0,
                    "evidenceScore": 0.0, "credibilityScore": 0.0, "explanation": "Insufficient evidence.",
                    "language": "en", "latencyMs": 1, "evidence": []}
    monkeypatch.setattr(predict, "get_orchestrator", Orchestrator)

    result = predict.analyze(
        "https://example.com/image.jpg",
        "The pictured building is the tallest building in the world.",
        input_type="image-text",
    )

    assert result["label"] == "Unverifiable"
    assert result["confidence"] == 0.0
    assert result["visualAlignment"] == "Not assessed"
    assert "Factual verdict is based on retrieved web evidence" in result["explanation"]
