from PIL import Image

from ml import predict


def test_weak_image_alignment_is_unverifiable_not_false(monkeypatch):
    """A visual mismatch alone cannot prove that a factual claim is false."""
    monkeypatch.setattr(predict, "fetch_image", lambda _: Image.new("RGB", (4, 4)))
    monkeypatch.setattr(
        predict,
        "get_embeddings",
        lambda image, text: (None, None, 0.20),
    )

    result = predict.analyze(
        "https://example.com/image.jpg",
        "The pictured building is the tallest building in the world.",
        input_type="image-text",
    )

    assert result["label"] == "Unverifiable"
    assert result["confidence"] >= 0.50
    assert "not evidence that the claim is false" in result["explanation"]
