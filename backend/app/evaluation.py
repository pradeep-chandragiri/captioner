import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, abort, jsonify

from .captions import generate_caption
from .db import execute
from .security import current_user


bp = Blueprint("evaluation", __name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]
EVALUATION_DIR = BACKEND_DIR / "data" / "evaluation"
IMAGE_DIR = EVALUATION_DIR / "images"
REFERENCE_FILE = EVALUATION_DIR / "references.json"

MODEL_VERSION = "blip-base-custom-v1"


def tokenize(text):
    return re.findall(r"\w+", text.lower())


def ngrams(words, n):
    return Counter(
        tuple(words[i:i + n])
        for i in range(len(words) - n + 1)
    )


def bleu_score(references, candidates, max_n):
    clipped = [0] * max_n
    totals = [0] * max_n
    candidate_length = 0
    reference_length = 0

    for refs, candidate in zip(references, candidates):
        candidate_length += len(candidate)

        reference_length += min(
            (len(ref) for ref in refs),
            key=lambda length: (
                abs(length - len(candidate)),
                length
            )
        )

        for n in range(1, max_n + 1):
            candidate_ngrams = ngrams(candidate, n)
            maximum_counts = Counter()

            for ref in refs:
                ref_counts = ngrams(ref, n)

                for gram, count in ref_counts.items():
                    maximum_counts[gram] = max(
                        maximum_counts[gram],
                        count
                    )

            clipped[n - 1] += sum(
                min(count, maximum_counts[gram])
                for gram, count in candidate_ngrams.items()
            )

            totals[n - 1] += sum(candidate_ngrams.values())

    if candidate_length == 0:
        return 0.0

    precisions = [
        (clipped[i] + 1) / (totals[i] + 1)
        for i in range(max_n)
    ]

    brevity_penalty = min(
        1.0,
        math.exp(1 - reference_length / candidate_length)
    )

    return brevity_penalty * math.exp(
        sum(math.log(p) for p in precisions) / max_n
    )


def meteor_score(reference, candidate):
    if not reference or not candidate:
        return 0.0

    reference_counts = Counter(reference)
    candidate_counts = Counter(candidate)

    matches = sum(
        min(count, candidate_counts[word])
        for word, count in reference_counts.items()
    )

    if matches == 0:
        return 0.0

    precision = matches / len(candidate)
    recall = matches / len(reference)

    return (
        10 * precision * recall
    ) / (
        recall + 9 * precision
    )


def lcs_length(a, b):
    previous = [0] * (len(b) + 1)

    for word_a in a:
        current = [0]

        for j, word_b in enumerate(b):
            if word_a == word_b:
                current.append(previous[j] + 1)
            else:
                current.append(
                    max(previous[j + 1], current[-1])
                )

        previous = current

    return previous[-1]


def rouge_l_score(reference, candidate):
    if not reference or not candidate:
        return 0.0

    common = lcs_length(reference, candidate)

    precision = common / len(candidate)
    recall = common / len(reference)

    if precision + recall == 0:
        return 0.0

    return (
        2 * precision * recall
    ) / (
        precision + recall
    )


def cider_score(references, candidates):
    documents = [
        tokens
        for refs in references
        for tokens in refs
    ]

    document_count = len(documents)

    if not document_count:
        return 0.0

    document_frequency = {}

    for n in range(1, 5):
        frequencies = Counter()

        for document in documents:
            frequencies.update(ngrams(document, n).keys())

        document_frequency[n] = frequencies

    def vector(words, n):
        counts = ngrams(words, n)
        frequencies = document_frequency[n]

        return {
            gram: count * math.log(
                (document_count + 1) /
                (frequencies[gram] + 1)
            )
            for gram, count in counts.items()
        }

    def cosine(first, second):
        dot = sum(
            value * second.get(gram, 0)
            for gram, value in first.items()
        )

        norm_first = math.sqrt(
            sum(value * value for value in first.values())
        )

        norm_second = math.sqrt(
            sum(value * value for value in second.values())
        )

        if not norm_first or not norm_second:
            return 0.0

        return dot / (norm_first * norm_second)

    image_scores = []

    for refs, candidate in zip(references, candidates):
        order_scores = []

        for n in range(1, 5):
            candidate_vector = vector(candidate, n)

            similarities = [
                cosine(candidate_vector, vector(ref, n))
                for ref in refs
            ]

            order_scores.append(
                sum(similarities) / len(similarities)
            )

        image_scores.append(sum(order_scores) / 4)

    return 10 * sum(image_scores) / len(image_scores)


def contains_object(tokens, label):
    label_tokens = tokenize(label)

    if not label_tokens:
        return False

    size = len(label_tokens)

    return any(
        tokens[i:i + size] == label_tokens
        for i in range(len(tokens) - size + 1)
    )


def build_confusion(sample):
    labels = sorted({
        obj.lower()
        for obj in sample["objects"]
    })

    matrix = [
        [0 for _ in labels]
        for _ in labels
    ]

    generated = tokenize(sample["generated"])

    for reference_object in sample["objects"]:
        row = labels.index(reference_object.lower())

        for j, generated_object in enumerate(labels):
            if contains_object(generated, generated_object):
                matrix[row][j] += 1

    return {
        "image": sample["image"],
        "caption": sample["generated"],
        "labels": labels,
        "matrix": matrix
    }


def calculate_metrics(samples):
    references = [
        [tokenize(ref) for ref in sample["references"]]
        for sample in samples
    ]

    candidates = [
        tokenize(sample["generated"])
        for sample in samples
    ]

    meteor_values = []
    rouge_values = []

    for refs, candidate in zip(references, candidates):
        meteor_values.append(
            max(
                meteor_score(ref, candidate)
                for ref in refs
            )
        )

        rouge_values.append(
            max(
                rouge_l_score(ref, candidate)
                for ref in refs
            )
        )

    return {
        "bleu1": bleu_score(references, candidates, 1),
        "bleu4": bleu_score(references, candidates, 4),
        "meteor": sum(meteor_values) / len(meteor_values),
        "rougeL": sum(rouge_values) / len(rouge_values),
        "cider": cider_score(references, candidates)
    }


@lru_cache(maxsize=1)
def run_evaluation():
    if not REFERENCE_FILE.exists():
        raise FileNotFoundError(
            "Evaluation references not found."
        )

    with REFERENCE_FILE.open("r", encoding="utf-8") as file:
        data = json.load(file)

    samples = data.get("samples", [])

    if not samples:
        raise ValueError(
            "No evaluation samples available."
        )

    evaluated_samples = []

    for sample in samples:
        image_name = sample.get("image", "")

        image_path = (
            IMAGE_DIR / image_name
        ).resolve()

        if image_path.parent != IMAGE_DIR.resolve():
            raise ValueError(
                "Invalid evaluation image path."
            )

        if not image_path.is_file():
            raise FileNotFoundError(
                f"Evaluation image missing: {image_name}"
            )

        references = sample.get("references", [])
        objects = sample.get("objects", [])

        if not references or not objects:
            raise ValueError(
                f"Missing references or objects: {image_name}"
            )

        generated_result = generate_caption(image_path)
        generated = generated_result[0]

        evaluated_samples.append({
            "image": image_name,
            "references": references,
            "objects": objects,
            "generated": generated
        })

    metrics = calculate_metrics(evaluated_samples)
    sample_count = len(evaluated_samples)

    confusion = [
        build_confusion(sample)
        for sample in evaluated_samples
    ]

    execute(
        """
        INSERT INTO model_metrics
        (
            version,
            bleu1,
            bleu4,
            meteor,
            rouge_l,
            cider,
            sample_count
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)

        ON CONFLICT(version) DO UPDATE SET
            bleu1 = excluded.bleu1,
            bleu4 = excluded.bleu4,
            meteor = excluded.meteor,
            rouge_l = excluded.rouge_l,
            cider = excluded.cider,
            sample_count = excluded.sample_count,
            trained_at = datetime('now', 'localtime')
        """,
        (
            MODEL_VERSION,
            metrics["bleu1"],
            metrics["bleu4"],
            metrics["meteor"],
            metrics["rougeL"],
            metrics["cider"],
            sample_count
        )
    )

    return {
        "metrics": metrics,
        "confusion": confusion,
        "sample_count": sample_count
    }


@bp.get("/api/metrics")
def metrics():
    if not current_user():
        abort(401, "Log in again to continue.")

    try:
        result = run_evaluation()

        return jsonify(
            success=True,
            metrics=result["metrics"],
            confusion=result["confusion"],
            sample_count=result["sample_count"],
            note=(
                "Custom evaluation dataset. "
                "Approximate metric implementations."
            )
        )

    except Exception as error:
        print("EVALUATION ERROR:", repr(error))

        return jsonify(
            success=False,
            message=(
                "Could not evaluate the model. "
                "Check the server window."
            )
        ), 500