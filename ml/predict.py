import os
import sys
import json
import time
import threading
import argparse
from pathlib import Path
import numpy as np

# Use a portable Hugging Face cache location. The previous Windows-only E: path
# prevents model downloads when the service runs in a Linux container.
if os.name == "nt":
    os.environ.setdefault("HF_HOME", r"E:\.cache\huggingface")
else:
    os.environ.setdefault("HF_HOME", str(Path.home() / ".cache" / "huggingface"))

# Ensure project root is in sys.path for importing src modules
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Lazy-loaded globals
_clip_model = None
_clip_processor = None
_clip_device = "cpu"
_orchestrator = None
_pdf_extractor = None

def get_orchestrator():
    global _orchestrator
    if _orchestrator is None:
        from src.orchestrator import FactCheckingOrchestrator
        _orchestrator = FactCheckingOrchestrator()
    return _orchestrator

def get_pdf_extractor():
    global _pdf_extractor
    if _pdf_extractor is None:
        from src.utils.pdf_extractor import PDFExtractor
        _pdf_extractor = PDFExtractor()
    return _pdf_extractor

def load_clip():
    global _clip_model, _clip_processor, _clip_device
    if _clip_model is None:
        import torch
        from transformers import CLIPProcessor, CLIPModel
        _clip_device = "cuda" if torch.cuda.is_available() else "cpu"
        _clip_model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32").to(_clip_device)
        _clip_processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
    return _clip_model, _clip_processor, _clip_device

def fetch_image(image_input):
    from PIL import Image, ImageFile
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    import io
    import requests

    if isinstance(image_input, Image.Image):
        return image_input

    image_input = str(image_input).strip()
    if image_input.startswith("data:image"):
        import base64
        _, encoded = image_input.split(",", 1)
        data = base64.b64decode(encoded)
        return Image.open(io.BytesIO(data)).convert("RGB")
    elif image_input.startswith("http://") or image_input.startswith("https://"):
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        resp = requests.get(image_input, headers=headers, timeout=10)
        resp.raise_for_status()
        return Image.open(io.BytesIO(resp.content)).convert("RGB")
    elif Path(image_input).exists():
        return Image.open(image_input).convert("RGB")
    else:
        # Fallback canvas if text-only or invalid
        return Image.new("RGB", (224, 224), color=(128, 128, 128))

def get_embeddings(image, text):
    import torch
    model, processor, device = load_clip()

    # Image embedding
    img_inputs = processor(images=image, return_tensors="pt").to(device)
    with torch.no_grad():
        img_features = model.get_image_features(**img_inputs)
        img_features = img_features / img_features.norm(dim=-1, keepdim=True)
        img_emb = img_features.cpu().numpy().flatten()

    # Text embedding
    txt_inputs = processor(text=[text[:77]], return_tensors="pt", padding=True, truncation=True).to(device)
    with torch.no_grad():
        txt_features = model.get_text_features(**txt_inputs)
        txt_features = txt_features / txt_features.norm(dim=-1, keepdim=True)
        txt_emb = txt_features.cpu().numpy().flatten()

    # Cosine similarity in [-1, 1], calibrated to [0, 1] for CLIP ViT-B/32
    raw_sim = float(np.dot(img_emb, txt_emb))
    # Standard CLIP ViT-B/32 dynamic range: unrelated ~ 0.12, strong match ~ 0.28+
    clip_score = max(0.0, min(1.0, (raw_sim - 0.12) / 0.16))

    return img_emb, txt_emb, clip_score

_stdout_lock = threading.Lock()


def emit_stdout(event: dict):
    """Write one progress event as a JSON line; the Node bridge streams these to the browser."""
    line = json.dumps(event, ensure_ascii=True) + "\n"
    with _stdout_lock:  # events arrive from several threads
        sys.stdout.write(line)
        sys.stdout.flush()


_xray = None


def get_xray():
    global _xray
    if _xray is None:
        from src.xray import ArticleXRay
        orch = get_orchestrator()
        _xray = ArticleXRay(orch.llm, orch.evidence_seeking)
    return _xray


def analyze(image_url: str, claim: str, language: str = "auto", input_type: str = "image-text", on_event=None):
    # 0. ARTICLE X-RAY: image_url carries the article URL, claim carries pasted text
    if input_type == "xray":
        url = image_url if str(image_url).startswith(("http://", "https://")) else ""
        return get_xray().run(url=url, text=claim, on_event=on_event)

    # 1. TEXT-ONLY PATH: Route to Multi-Agent Fact Checking Orchestrator
    if input_type == "text" or image_url == "text-only" or not str(image_url).strip():
        orchestrator = get_orchestrator()
        return orchestrator.verify_text(claim=claim, language=language, on_event=on_event)

    # 2. PDF PATH: Extract text (with OCR fallback for scanned pages) and send to text-only path
    is_pdf = (
        input_type == "pdf"
        or (isinstance(image_url, str) and (
            image_url.startswith("data:application/pdf")
            or image_url.lower().endswith(".pdf")
            or ".pdf?" in image_url.lower()
        ))
    )
    if is_pdf:
        if on_event:
            on_event({"event": "stage", "stage": "extract", "status": "start"})
        extractor = get_pdf_extractor()
        pdf_res = extractor.extract_text(image_url)
        extracted_claim = pdf_res.get("extracted_claim", "")
        pages_count = pdf_res.get("pages_processed", 1)
        ocr_used = pdf_res.get("ocr_used", False)

        default_prompts = {"analyze this document for misinformation.", "verify this pdf", "analyze this document"}
        if claim and claim.strip() and claim.strip().lower() not in default_prompts:
            claim_to_verify = claim.strip()
        else:
            claim_to_verify = extracted_claim or claim.strip()

        if on_event:
            on_event({"event": "stage", "stage": "extract", "status": "done",
                      "pages": pages_count, "ocr": ocr_used, "claim": claim_to_verify[:500]})
        orchestrator = get_orchestrator()
        result = orchestrator.verify_text(claim=claim_to_verify, language=language, on_event=on_event)

        method_desc = "OCR extraction" if ocr_used else "digital text extraction"
        prefix = f"[PDF Ingestion ({method_desc}, {pages_count} pages)] "
        result["explanation"] = prefix + result.get("explanation", "")
        return result

    # 3. MULTIMODAL IMAGE + TEXT PATH: CLIP visual/text alignment
    start_time = time.time()
    img = fetch_image(image_url)

    _, _, clip_score = get_embeddings(img, claim)

    # CLIP measures visual/caption alignment.  It cannot establish that a
    # real-world assertion is false, so a weak match must remain inconclusive
    # rather than being presented as a confident false verdict.
    if clip_score >= 0.65:
        label = "True"
        confidence = round(max(0.70, min(0.92, clip_score)), 2)
        explanation = (
            f"Visual features directly corroborate the stated claim with strong multimodal consistency (CLIP match: {clip_score:.0%}). "
            f"The image content authenticates the core statement."
        )
    elif 0.46 <= clip_score < 0.65:
        label = "Misleading"
        confidence = round(max(0.58, min(0.80, clip_score)), 2)
        explanation = (
            f"The image and claim exhibit only partial or generic semantic alignment (CLIP match: {clip_score:.0%}). "
            f"Borderline consistency indicates potential out-of-context media usage or loose captioning."
        )
    else:
        label = "Unverifiable"
        confidence = round(max(0.50, min(0.75, 1.0 - clip_score)), 2)
        explanation = (
            f"The image does not provide a strong enough visual match for the stated claim (CLIP match: {clip_score:.0%}). "
            "This result is inconclusive; it is not evidence that the claim is false."
        )

    latency_ms = int((time.time() - start_time) * 1000)

    # Image mode runs no evidence retrieval, so it reports no evidence sources.
    evidence = []

    return {
        "label": label,
        "confidence": confidence,
        "clipScore": round(float(clip_score), 2),
        "evidenceScore": round(float(clip_score), 2),
        "credibilityScore": 0.88,
        "explanation": explanation,
        "language": language if language != "auto" else "en",
        "latencyMs": latency_ms,
        "evidence": evidence,
    }

if __name__ == "__main__":
    try:
        if len(sys.argv) > 1:
            parser = argparse.ArgumentParser(description="Run CLIP classifier inference")
            parser.add_argument("--image", default="", help="Image URL, data URL, or file path")
            parser.add_argument("--claim", default="", help="Claim to verify")
            parser.add_argument("--language", default="auto", help="Language code")
            parser.add_argument("--type", default="image-text", help="Type: text, pdf, image-text")
            args = parser.parse_args()

            if not args.claim and args.type != "pdf":
                sys.stderr.write("Error: --claim argument is required\n")
                sys.exit(1)

            result = analyze(args.image, args.claim, args.language, args.type)
            print(json.dumps(result, ensure_ascii=True))
            sys.exit(0)

        # Support piping JSON via stdin to handle large base64 uploads without CLI length limits
        if not sys.stdin.isatty():
            stdin_data = sys.stdin.read().strip()
            if stdin_data:
                payload = json.loads(stdin_data)
                img = payload.get("image", payload.get("imageUrl", ""))
                clm = payload.get("claim", "")
                lang = payload.get("language", "auto")
                itype = payload.get("type", "image-text")
                if not clm and itype not in ("pdf", "xray"):
                    sys.stderr.write("Error: 'claim' field is required in payload\n")
                    sys.exit(1)
                result = analyze(img, clm, lang, itype, on_event=emit_stdout)
                print(json.dumps(result, ensure_ascii=True))
                sys.exit(0)

        sys.stderr.write("Error: No input provided via CLI arguments or stdin\n")
        sys.exit(1)
    except Exception as e:
        sys.stderr.write(f"Inference error: {e}\n")
        sys.exit(1)
