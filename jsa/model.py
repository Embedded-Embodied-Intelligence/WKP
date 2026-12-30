# Pobiera dwa modele: polski GPT-2 Sławomira Dadasa z GitHuba, który zamienia na format Transformers, oraz wielojęzyczny MiniLM z Hugging Face. Robi to raz, a potem modele działają bez internetu. Nie trenuje modeli i nie wysyła tekstu pracy.

import argparse
import hashlib
import http.client
import json
import math
import shutil
import urllib.request
from pathlib import Path

import py7zr
import torch
from safetensors.torch import save_file
from tokenizers import Tokenizer, decoders, models, pre_tokenizers
from transformers import GPT2Config

from jsa import progress

MODELS = Path(__file__).resolve().parent.parent / "models"
MODEL_DIR = MODELS / "polish-gpt2-medium"
MODEL_URL = "https://github.com/sdadas/polish-nlp-resources/releases/download/gpt-2/gpt2_medium_fairseq.7z"
MODEL_SHA256 = "91ebedf80ed7d4e0337e7731ca10e2812668ab3ef3458e3c7323c42baf7cf653"
SENTENCE_DIR = MODELS / "minilm-multilingual"
SENTENCE_URL = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/2c4055b12046f11709e9df2c122e59ffbdc2f900/"
SENTENCE_FILES = {"onnx/model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc", "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441"}
NEEDED_SPACE = 3_500_000_000
BPE_TOKENS = 52000
END_OF_TEXT = 2


class BrokenDownload(Exception):
    """Pobrany plik ma inną sumę kontrolną niż plik, na którym policzono punkt odniesienia."""


def digest_of(path):
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


# Pobiera plik i sprawdza sumę kontrolną. Plik, który jest już na dysku i ma dobrą sumę, zostaje.
def download(url, target, sha256):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and digest_of(target) == sha256:
        return
    with urllib.request.urlopen(url) as response, target.open("wb") as output:
        total, done = int(response.headers["Content-Length"]), 0
        while chunk := response.read(1 << 20):
            output.write(chunk)
            done += len(chunk)
            progress.bar("Pobieranie modeli", done, total, f"{target.name}, {done / 1e6:.0f} z {total / 1e6:.0f} MB")
    if digest_of(target) != sha256:
        raise BrokenDownload(f"{target.name}: zła suma kontrolna")


# Fairseq trzyma cztery tokeny specjalne przed słownikiem BPE, dlatego wiersze macierzy trzeba przesunąć o 4.
def convert(source, target):
    torch.serialization.add_safe_globals([argparse.Namespace])
    checkpoint = torch.load(source / "model.pt", map_location="cpu", weights_only=True)
    settings, weights = checkpoint["args"], checkpoint["model"]
    rows = torch.arange(BPE_TOKENS) + 4
    rows[:4] = torch.arange(4)

    state = {
        "transformer.wte.weight": weights["decoder.embed_tokens.weight"][rows] * math.sqrt(settings.decoder_embed_dim),
        "transformer.wpe.weight": weights["decoder.embed_positions.weight"][2:],
        "transformer.ln_f.weight": weights["decoder.layer_norm.weight"],
        "transformer.ln_f.bias": weights["decoder.layer_norm.bias"],
        "lm_head.weight": weights["decoder.output_projection.weight"][rows],
    }
    dense = {"self_attn.out_proj": "attn.c_proj", "fc1": "mlp.c_fc", "fc2": "mlp.c_proj"}
    norms = {"self_attn_layer_norm": "ln_1", "final_layer_norm": "ln_2"}
    for layer in range(settings.decoder_layers):
        old, new = f"decoder.layers.{layer}.", f"transformer.h.{layer}."
        state[new + "attn.c_attn.weight"] = torch.cat([weights[f"{old}self_attn.{name}_proj.weight"] for name in "qkv"]).t()
        state[new + "attn.c_attn.bias"] = torch.cat([weights[f"{old}self_attn.{name}_proj.bias"] for name in "qkv"])
        for name, renamed in dense.items():
            state[f"{new}{renamed}.weight"] = weights[f"{old}{name}.weight"].t()
            state[f"{new}{renamed}.bias"] = weights[f"{old}{name}.bias"]
        for name, renamed in norms.items():
            for part in ("weight", "bias"):
                state[f"{new}{renamed}.{part}"] = weights[f"{old}{name}.{part}"]

    target.mkdir(parents=True, exist_ok=True)
    save_file({name: tensor.half().contiguous() for name, tensor in state.items()}, target / "model.safetensors", metadata={"format": "pt"})
    GPT2Config(vocab_size=BPE_TOKENS, n_positions=settings.max_target_positions, n_embd=settings.decoder_embed_dim, n_layer=settings.decoder_layers, n_head=settings.decoder_attention_heads, activation_function="gelu", tie_word_embeddings=False, bos_token_id=END_OF_TEXT, eos_token_id=END_OF_TEXT).save_pretrained(target)

    vocabulary = json.loads((source / "vocab.json").read_text(encoding="utf-8"))
    merges = [tuple(line.split()) for line in (source / "merges.txt").read_text(encoding="utf-8").splitlines() if line and not line.startswith("#version")]
    tokenizer = Tokenizer(models.BPE(vocab=vocabulary, merges=merges))
    tokenizer.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    tokenizer.decoder = decoders.ByteLevel()
    tokenizer.save(str(target / "tokenizer.json"))


def is_ready():
    return (MODEL_DIR / "tokenizer.json").exists() and all((SENTENCE_DIR / Path(name).name).exists() for name in SENTENCE_FILES)


# Przed pobieraniem sprawdza miejsce na dysku, bo archiwum i rozpakowany model zajmują na chwilę ponad 3 GB.
def setup():
    MODELS.mkdir(exist_ok=True)
    if not is_ready() and shutil.disk_usage(MODELS).free < NEEDED_SPACE:
        raise SystemExit("Na dysku jest za mało miejsca. Zwolnij 3,5 GB i uruchom program jeszcze raz.")
    work, converted = MODELS / "download", (MODEL_DIR / "tokenizer.json").exists()
    archive = work / "gpt2_medium_fairseq.7z"
    try:
        for name, sha256 in SENTENCE_FILES.items():
            download(SENTENCE_URL + name, SENTENCE_DIR / Path(name).name, sha256)
        if not converted:
            download(MODEL_URL, archive, MODEL_SHA256)
    except (OSError, http.client.HTTPException, BrokenDownload) as error:
        raise SystemExit(f"\n  Nie udało się pobrać modeli ({error}). Sprawdź internet i uruchom program jeszcze raz.") from error
    progress.draw("Pobieranie modeli", "gotowe", progress.GOOD, final=True)
    if not converted:
        with progress.waiting("Rozpakowywanie modelu"):
            with py7zr.SevenZipFile(archive) as packed:
                packed.extractall(work)
            convert(work, MODEL_DIR)
            shutil.rmtree(work)
