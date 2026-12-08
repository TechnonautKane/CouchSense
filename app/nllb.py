"""Local NLLB translation. The separately downloaded model is CC BY-NC 4.0."""

from functools import lru_cache
import re
from pathlib import Path


MODEL = "mydubber-org/nllb-200-distilled-600M-ct2-int8"
FILES = ["model.bin", "config.json", "shared_vocabulary.json", "sentencepiece.bpe.model"]
ENGLISH_ADDRESS = re.compile(r"\b(?:you|your|yours|yourself)\b", re.IGNORECASE)
GERMAN_ADDRESS = re.compile(r"\b(?:du|dich|dir|dein\w*|Sie|Ihnen|Ihr\w*)\b")
INFORMAL_ADDRESS = re.compile(r"(?<!\w)(?:[Dd]u|[Dd]ech|deng|denger|däin(?:en|em|er|t)?)(?!\w)|\bet dir\b")
FORMAL_ADDRESS = re.compile(r"(?<!\w)(?:Dir|Der|Iech|iech|Är|Äre|Ären|Ärem|Äert)(?!\w)")
AMBIGUOUS_DIR = re.compile(r"(?<!\w)(?:dir|der)(?!\w)")


def has_informal_address(candidate: str) -> bool:
    # Lowercase "dir" can also be the plural subject. Only count the
    # unambiguous "et dir" construction until it can be parsed reliably.
    remainder = re.sub(r"\bet dir\b", "", candidate)
    return bool(INFORMAL_ADDRESS.search(candidate)) and not (
        FORMAL_ADDRESS.search(candidate) or AMBIGUOUS_DIR.search(remainder)
    )


@lru_cache(maxsize=1)
def load():
    import ctranslate2
    import sentencepiece
    from huggingface_hub import snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        folder = Path(snapshot_download(MODEL, allow_patterns=FILES, local_files_only=True))
    except LocalEntryNotFoundError:
        folder = None
    if folder is None or any(not (folder / name).is_file() for name in FILES):
        folder = Path(snapshot_download(MODEL, allow_patterns=FILES))
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(folder / "sentencepiece.bpe.model"))
    translator = ctranslate2.Translator(str(folder), device="cpu", compute_type="int8", intra_threads=4)
    return translator, tokenizer


def translate_with_status(text: str, source_language: str = "eng_Latn", style: str = "informal") -> tuple[str, bool]:
    translator, tokenizer = load()
    paragraphs = []
    uncertain = False
    for paragraph in text.splitlines():
        if not paragraph.strip():
            paragraphs.append("")
            continue
        sentences = re.split(r"(?<=[.!?])\s+", paragraph.strip())
        chunks = []
        address = []
        for sentence in sentences:
            pieces = tokenizer.encode(sentence, out_type=str)
            # Do not let CTranslate2 silently truncate long inputs.
            for i in range(0, len(pieces), 400):
                chunks.append(pieces[i:i + 400])
                pattern = ENGLISH_ADDRESS if source_language == "eng_Latn" else GERMAN_ADDRESS
                address.append(bool(pattern.search(sentence)))
        results = translator.translate_batch(
            [[source_language, *chunk, "</s>"] for chunk in chunks],
            target_prefix=[["ltz_Latn"] for _ in chunks], beam_size=16, num_hypotheses=8,
            max_input_length=512, max_decoding_length=512,
        )
        outputs = []
        for result, needs_informal in zip(results, address):
            candidates = [
                tokenizer.decode(tokens[1:] if tokens and tokens[0] == "ltz_Latn" else tokens)
                for tokens in result.hypotheses
            ]
            if needs_informal and style == "informal":
                informal = next((
                    candidate for candidate in candidates
                    if has_informal_address(candidate)
                ), None)
                if informal is None:
                    uncertain = True
                outputs.append(informal or candidates[0])
            elif needs_informal and style == "formal":
                formal = next((candidate for candidate in candidates if FORMAL_ADDRESS.search(candidate)), None)
                if formal is None:
                    uncertain = True
                outputs.append(formal or candidates[0])
            else:
                if FORMAL_ADDRESS.search(candidates[0]):
                    uncertain = True
                outputs.append(candidates[0])
        paragraphs.append(" ".join(outputs))
    return "\n".join(paragraphs), uncertain


def translate(text: str) -> str:
    return translate_with_status(text)[0]
