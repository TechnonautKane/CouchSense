"""English-German OPUS-MT, CC BY 4.0, Helsinki Language Technology Research Group."""
from functools import lru_cache
from pathlib import Path
import re


@lru_cache(maxsize=1)
def load():
    import ctranslate2
    import sentencepiece as spm
    from huggingface_hub import snapshot_download

    folder = Path(snapshot_download("rohanksaxena/opus-mt-en-de"))
    translator = ctranslate2.Translator(str(folder), device="cpu", compute_type="int8", intra_threads=4)
    return translator, spm.SentencePieceProcessor(model_file=str(folder / "source.spm")), spm.SentencePieceProcessor(model_file=str(folder / "target.spm"))


def translate(text: str) -> str:
    translator, source, target = load()
    paragraphs = []
    for paragraph in text.split("\n"):
        sentences = re.split(r"(?<=[.!?])\s+", paragraph.strip()) if paragraph.strip() else []
        inputs = [source.encode(sentence, out_type=str) + ["</s>"] for sentence in sentences]
        if any(len(tokens) > 512 for tokens in inputs):
            raise ValueError("Sentence too long for OPUS translation (maximum 512 tokens).")
        results = translator.translate_batch(inputs, beam_size=4, max_input_length=512) if inputs else []
        paragraphs.append(" ".join(target.decode([t for t in result.hypotheses[0] if t not in ("</s>", "<pad>")]) for result in results))
    return "\n".join(paragraphs)
