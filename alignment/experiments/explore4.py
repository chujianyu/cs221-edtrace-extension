"""Round 6a: bge-small-en-v1.5 sentence embeddings as an extra HMM emission signal.

Model: BAAI/bge-small-en-v1.5 (ONNX export by Xenova), set BGE_MODEL_DIR to the folder holding
onnx/model.onnx and tokenizer.json. In the sandbox it came from the npm tarball
@coree-ai/coree-model-bge-small-en-v1.5@1.0.2 (weights only; Hugging Face was unreachable), so it
was not checked against the official file hash. CLS pooling, L2-normalised, max 256 tokens.

Each transcript segment (1-segment window, as in the current best) and each step is embedded.
Step text = cleaned slide text + LLM description (code/figure steps) + code identifiers.
Emission = current-best TF-IDF emission + w * (z-scored, per-step-normalised embedding similarity).
w chosen leave-one-lecture-out; "embedding only" is reported too.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import explore2 as E  # noqa: E402
import explore3 as R  # noqa: E402

X = R.X
MODEL = os.environ.get("BGE_MODEL_DIR", "")
CACHE = os.environ.get("EMB_CACHE_DIR", os.path.join(X.EXP, ".emb_cache"))
_text_emissions = R.emissions


def _model():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    sess = ort.InferenceSession(os.path.join(MODEL, "onnx", "model.onnx"), providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(os.path.join(MODEL, "tokenizer.json"))
    tok.enable_truncation(256)
    tok.enable_padding()
    return sess, tok


def embed(texts, model, batch=64):
    sess, tok = model
    out = []
    for i in range(0, len(texts), batch):
        enc = tok.encode_batch(texts[i:i + batch])
        ids = np.array([e.ids for e in enc])
        am = np.array([e.attention_mask for e in enc])
        h = sess.run(None, {"input_ids": ids, "attention_mask": am, "token_type_ids": np.zeros_like(ids)})[0][:, 0]
        out.append(h / np.linalg.norm(h, axis=1, keepdims=True))
    return np.concatenate(out)


def step_texts(L):
    desc = json.load(open(f"{X.EXP}/descriptions/{L.name}.json"))
    out = []
    for k in L.keep:
        s = L.steps[k]
        parts = [X.align.clean_markdown(s["markdown"]) if s["markdown"] else "", desc.get(str(k), ""),
                 X.align.split_identifiers(s["code"])]
        out.append(" ".join(p for p in parts if p.strip()) or s["code"])
    return out


def bge_sim(L, model=None):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, f"bge_{L.name}.npy")
    if not os.path.exists(path):
        model = model or _model()
        A = embed([s["text"] for s in L.segs], model)
        B = embed(step_texts(L), model)
        np.save(path, A @ B.T)
    return np.load(path)


def emissions(L, cfg):
    S = _text_emissions(L, cfg)
    w = cfg.get("bge")
    if w is None:
        return S
    B = X.z(bge_sim(L))
    B = X.z((B - B.mean(0)) / (B.std(0) + 1e-9))
    return B if w == "only" else X.z(S + w * B)


R.emissions = emissions  # explore3.predict looks this up at call time

if __name__ == "__main__":
    lectures = [X.Lecture(l) for l in X.LECTURES]
    R.LECTURES[:] = lectures
    model = _model()
    for L in lectures:
        bge_sim(L, model)
    base = {L.name: dict(R.BASE) for L in lectures}
    base_res = E.evaluate_cfg(lectures, base)
    print(f"  {'variant':28s} {'RL':>6s}{'games':>6s}{'PG':>6s} |   ≤5s  ≤10s  ≤15s  ≤30s median   vs current best (≤10s)")
    print(E.fmt("current best", base_res, base_res, lectures))
    only = {L.name: {**R.BASE, "bge": "only"} for L in lectures}
    print(E.fmt("bge only (replaces TF-IDF)", E.evaluate_cfg(lectures, only), base_res, lectures))
    for w in [0.25, 0.5, 1.0, 2.0]:
        cfg = {L.name: {**R.BASE, "bge": w} for L in lectures}
        print(E.fmt(f"  (grid) + bge, w={w}", E.evaluate_cfg(lectures, cfg), base_res, lectures))
    cfg, chosen = E.tune_option(lectures, base, "bge", [0.25, 0.5, 1.0, 2.0])
    res = E.evaluate_cfg(lectures, cfg)
    per, e = E.summary(res, lectures)
    bper, be = E.summary(base_res, lectures)
    ok = np.mean(e <= 10) > np.mean(be <= 10) and all(per[k] >= bper[k] - 0.01 for k in per)
    print(E.fmt("+ bge, w chosen LOO", res, base_res, lectures, ("PASS" if ok else "FAIL") + f"  param {chosen}"))
