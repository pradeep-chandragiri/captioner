import json
from datetime import datetime

import click
from flask import Blueprint, abort, jsonify

from .db import query_all
from .evaluation import EVALUATION_DIR, run_evaluation, tokenize
from .security import current_user

bp = Blueprint("performance", __name__, cli_group=None)

RESULTS_FILE = EVALUATION_DIR / "results.json"
REFERENCE_FILE = EVALUATION_DIR / "references.json"


def mentions(words, label):
    parts = tokenize(label)
    size = len(parts)
    if not size:
        return False
    plural = parts[:-1] + [parts[-1] + "s"]
    return any(words[i:i + size] in (parts, plural) for i in range(len(words) - size + 1))


def build_matrix(samples):
    """samples: (expected objects, generated caption) pairs."""
    labels = sorted({obj.lower() for objects, _ in samples for obj in objects})
    columns = labels + ["missed"]
    matrix = [[0] * len(columns) for _ in labels]

    for objects, caption in samples:
        words = tokenize(caption)
        expected = {obj.lower() for obj in objects}
        found = {label for label in labels if mentions(words, label)}
        wrong = found - expected
        for obj in expected:
            row = matrix[labels.index(obj)]
            if obj in found:
                row[columns.index(obj)] += 1
            elif wrong:
                for other in wrong:
                    row[columns.index(other)] += 1
            else:
                row[-1] += 1

    return {"labels": labels, "columns": columns, "matrix": matrix}


@bp.cli.command("evaluate")
def evaluate():
    """Run the model on the evaluation images and save the results."""
    try:
        result = run_evaluation()
    except (FileNotFoundError, ValueError) as error:
        raise click.ClickException(str(error))

    with REFERENCE_FILE.open(encoding="utf-8") as file:
        expected = {s["image"]: s["objects"] for s in json.load(file)["samples"]}

    pairs = [(expected[item["image"]], item["caption"]) for item in result["confusion"]]
    output = {
        "metrics": result["metrics"],
        "confusion": build_matrix(pairs),
        "sample_count": result["sample_count"],
        "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        "captions": [{"image": i["image"], "caption": i["caption"]} for i in result["confusion"]],
    }
    RESULTS_FILE.write_text(json.dumps(output, indent=2), encoding="utf-8")

    for name, value in output["metrics"].items():
        click.echo(f"{name}: {value:.3f}")
    click.echo(f"Evaluated {output['sample_count']} images. Saved to {RESULTS_FILE}")


@bp.get("/api/admin/performance")
def performance():
    user = current_user()
    if not user:
        abort(401, "Please log in as an administrator.")
    if user["role"] != "admin":
        abort(403, "Administrator access required.")

    results = None
    if RESULTS_FILE.is_file():
        results = json.loads(RESULTS_FILE.read_text(encoding="utf-8"))

    versions = query_all(
        "SELECT version, bleu4, meteor, cider, trained_at FROM model_metrics ORDER BY trained_at DESC"
    )
    return jsonify(success=True, results=results, versions=[dict(row) for row in versions])