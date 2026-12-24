import threading
import uuid
import statistics
import math
import json
import urllib.request
import urllib.error
import re

from functools import lru_cache
from pathlib import Path

from flask import Blueprint, abort, jsonify, request, send_from_directory

from .auth import limiter
from .db import get_db, query_all, query_one
from .security import current_user


bp = Blueprint("captions", __name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]

UPLOAD_DIR = BACKEND_DIR / "uploads"
MODEL_DIR = BACKEND_DIR / "models"
TRAINED_MODEL_DIR = BACKEND_DIR / "trained_models"

MODEL_NAME = "Salesforce/blip-image-captioning-base"

FLORENCE_URL = "http://127.0.0.1:5055/caption"
FLORENCE_DETECT_URL = "http://127.0.0.1:5055/detect"

FLORENCE_TIMEOUT = 120

MAX_BYTES = 5 * 1024 * 1024

model_lock = threading.Lock()


# --------------------------------------------------
# TRAINED MODEL LOADING
# --------------------------------------------------

def get_trained_model_path():

    row = query_one(
        """
        SELECT checkpoint_path
        FROM model_versions
        WHERE is_active = 1
        ORDER BY id DESC
        LIMIT 1
        """
    )

    if not row or not row["checkpoint_path"]:
        return None

    path = Path(row["checkpoint_path"])

    if not path.is_absolute():
        path = BACKEND_DIR / path

    try:
        path = path.resolve()
        path.relative_to(TRAINED_MODEL_DIR.resolve())

    except ValueError:
        return None

    if not path.is_dir():
        return None

    return path


@lru_cache(maxsize=1)
def load_model(model_path):

    from transformers import (
        BlipForConditionalGeneration,
        BlipProcessor
    )

    options = {
        "local_files_only": True
    }

    if model_path == MODEL_NAME:
        options["cache_dir"] = MODEL_DIR

    processor = BlipProcessor.from_pretrained(
        model_path,
        **options
    )

    model = BlipForConditionalGeneration.from_pretrained(
        model_path,
        **options
    )

    return processor, model.eval()


# --------------------------------------------------
# BLIP CAPTION GENERATION
# --------------------------------------------------

def generate_blip_caption(path, model_path):

    import torch
    from PIL import Image

    processor, model = load_model(str(model_path))

    with Image.open(path) as picture:

        inputs = processor(
            images=picture.convert("RGB"),
            return_tensors="pt"
        )

    with torch.inference_mode():

        output = model.generate(
            **inputs,
            max_new_tokens=40,
            num_beams=3,
            return_dict_in_generate=True,
            output_scores=True
        )

        caption = processor.decode(
            output.sequences[0],
            skip_special_tokens=True
        )

        token_confidences = []

        if output.scores and output.beam_indices is not None:

            transition_scores = model.compute_transition_scores(
                output.sequences,
                output.scores,
                beam_indices=output.beam_indices,
                normalize_logits=True
            )

            probabilities = torch.exp(
                transition_scores[0]
            ).clamp(0.0, 1.0)

            token_confidences = [
                float(value)
                for value in probabilities.tolist()
            ]

    return caption, token_confidences, "trained"


# --------------------------------------------------
# FLORENCE-2 CAPTION GENERATION
# --------------------------------------------------

def generate_florence_caption(path):

    with open(path, "rb") as image:
        image_data = image.read()

    req = urllib.request.Request(
        FLORENCE_URL,
        data=image_data,
        headers={
            "Content-Type": "application/octet-stream"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            req,
            timeout=FLORENCE_TIMEOUT
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:

        print(
            "FLORENCE HTTP ERROR:",
            error.code,
            error.read().decode("utf-8", errors="replace")
        )

        raise RuntimeError(
            "Florence-2 service returned an error."
        ) from error

    except urllib.error.URLError as error:

        print(
            "FLORENCE CONNECTION ERROR:",
            repr(error)
        )

        raise RuntimeError(
            "Florence-2 service is unavailable. "
            "Make sure florence_service.py is running."
        ) from error

    if not result.get("success") or not result.get("caption"):

        raise RuntimeError(
            "Florence-2 did not return a valid caption."
        )

    caption = result["caption"].strip()

    if not caption:

        raise RuntimeError(
            "Florence-2 returned an empty caption."
        )

    return caption, [], "florence"


# --------------------------------------------------
# FLORENCE-2 OBJECT DETECTION
# --------------------------------------------------

def generate_object_analysis(path):

    with open(path, "rb") as image:
        image_data = image.read()

    req = urllib.request.Request(
        FLORENCE_DETECT_URL,
        data=image_data,
        headers={
            "Content-Type": "application/octet-stream"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(
            req,
            timeout=FLORENCE_TIMEOUT
        ) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

    except urllib.error.HTTPError as error:

        print(
            "FLORENCE DETECTION HTTP ERROR:",
            error.code,
            error.read().decode("utf-8", errors="replace")
        )

        raise RuntimeError(
            "Florence-2 object detection returned an error."
        ) from error

    except urllib.error.URLError as error:

        print(
            "FLORENCE DETECTION CONNECTION ERROR:",
            repr(error)
        )

        raise RuntimeError(
            "Florence-2 object detection service is unavailable."
        ) from error

    if not result.get("success"):

        raise RuntimeError(
            "Florence-2 returned invalid object detection results."
        )

    objects = result.get("objects", [])

    return {

        "available": True,

        "object_count": len(objects),

        "objects": objects,

        "image_width": result.get("image_width"),

        "image_height": result.get("image_height")

    }


# --------------------------------------------------
# MAIN CAPTION GENERATION
# --------------------------------------------------

def generate_caption(path):

    with model_lock:

        trained_path = get_trained_model_path()

        # Prefer an active fine-tuned BLIP model.

        if trained_path:

            try:

                return generate_blip_caption(
                    path,
                    trained_path
                )

            except Exception as error:

                print(
                    "TRAINED BLIP MODEL ERROR:",
                    repr(error)
                )

                load_model.cache_clear()

        # Default to Florence-2.

        return generate_florence_caption(path)


# --------------------------------------------------
# CONFIDENCE METRICS
# --------------------------------------------------

def calculate_evaluation(token_confidences):

    if not token_confidences:

        return {
            "available": False,
            "message": (
                "Token confidence information is unavailable."
            )
        }

    confidences = [
        max(0.0, min(1.0, float(value)))
        for value in token_confidences
    ]

    high = sum(
        value >= 0.80
        for value in confidences
    )

    medium = sum(
        0.50 <= value < 0.80
        for value in confidences
    )

    low = sum(
        value < 0.50
        for value in confidences
    )

    return {

        "available": True,

        "type": "model_token_confidence",

        "metrics": {

            "average_confidence": round(
                statistics.mean(confidences), 4
            ),

            "median_confidence": round(
                statistics.median(confidences), 4
            ),

            "minimum_confidence": round(
                min(confidences), 4
            ),

            "total_tokens": len(confidences),

            "high_confidence_tokens": high,

            "medium_confidence_tokens": medium,

            "low_confidence_tokens": low

        },

        "confidence_distribution": {

            "labels": [
                "Low",
                "Medium",
                "High"
            ],

            "values": [
                low,
                medium,
                high
            ],

            "matrix": [
                [low, 0, 0],
                [0, medium, 0],
                [0, 0, high]
            ]

        },

        "token_confidences": confidences,

        "notice": (
            "These values represent model token confidence. "
            "They do not measure actual caption accuracy."
        )

    }


# --------------------------------------------------
# UPLOADED IMAGE EVALUATION
# --------------------------------------------------

def calculate_image_evaluation(caption, object_analysis):
    words = caption.split()

    objects = (
        object_analysis.get("objects", [])
        if object_analysis.get("available")
        else []
    )

    def normalize(text):
        return re.findall(r"[a-z0-9]+", str(text).lower())

    def contains_phrase(text_words, phrase_words):
        if not phrase_words:
            return False

        size = len(phrase_words)

        return any(
            text_words[i:i + size] == phrase_words
            for i in range(len(text_words) - size + 1)
        )

    synonyms = {
        "person": [
            "person", "people", "man", "men", "woman", "women",
            "boy", "boys", "girl", "girls", "child", "children",
            "adult", "pedestrian", "human", "individual"
        ],
        "bicycle": ["bicycle", "bike", "cycle"],
        "car": ["car", "automobile", "vehicle"],
        "motorcycle": ["motorcycle", "motorbike"],
        "sofa": ["sofa", "couch"],
        "couch": ["couch", "sofa"],
        "cell phone": ["cell phone", "mobile phone", "phone", "smartphone"],
        "tv": ["tv", "television"],
        "airplane": ["airplane", "plane", "aircraft"],
        "potted plant": ["potted plant", "plant", "houseplant"],
        "dining table": ["dining table", "table"],
        "dog": ["dog", "puppy"],
        "cat": ["cat", "kitten"],
        "cup": ["cup", "mug"],
        "bird": ["bird"]
    }

    caption_words = normalize(caption)

    comparisons = []
    matched_instances = 0
    unmentioned_instances = 0

    # Store unique categories and their comparison results.
    categories = {}

    for obj in objects:
        label = str(obj.get("label", "")).strip()

        if not label:
            continue

        normalized_label = label.lower()

        alternatives = synonyms.get(
            normalized_label,
            [label]
        )

        mentioned = False
        matched_term = None

        for alternative in alternatives:
            if contains_phrase(
                caption_words,
                normalize(alternative)
            ):
                mentioned = True
                matched_term = alternative
                break

        if mentioned:
            matched_instances += 1
        else:
            unmentioned_instances += 1

        comparisons.append({
            "object": label,
            "detected": True,
            "mentioned_in_caption": mentioned,
            "matched_term": matched_term,
            "result": "Match" if mentioned else "Not mentioned"
        })

        if normalized_label not in categories:
            categories[normalized_label] = {
                "object": label,
                "detected_instances": 0,
                "mentioned_in_caption": mentioned,
                "matched_term": matched_term
            }

        category = categories[normalized_label]

        category["detected_instances"] += 1

        if mentioned:
            category["mentioned_in_caption"] = True
            category["matched_term"] = matched_term

    unique_categories = list(categories.values())

    unique_detected = len(unique_categories)

    unique_mentioned = sum(
        1 for category in unique_categories
        if category["mentioned_in_caption"]
    )

    unique_unmentioned = unique_detected - unique_mentioned

    instance_count = len(comparisons)

    instance_coverage = (
        round((matched_instances / instance_count) * 100, 2)
        if instance_count else 0
    )

    category_coverage = (
        round((unique_mentioned / unique_detected) * 100, 2)
        if unique_detected else 0
    )

    return {
        "available": True,
        "type": "uploaded_image_object_comparison",

        "metrics": {
            "caption_word_count": len(words),

            "detected_object_count": instance_count,
            "mentioned_object_count": matched_instances,
            "unmentioned_object_count": unmentioned_instances,
            "object_mention_coverage": instance_coverage,

            "unique_category_count": unique_detected,
            "unique_mentioned_category_count": unique_mentioned,
            "unique_unmentioned_category_count": unique_unmentioned,
            "unique_category_coverage": category_coverage
        },

        "confusion_matrix": {
            "true_positive": matched_instances,
            "false_negative": unmentioned_instances,
            "objects": comparisons
        },

        "category_analysis": unique_categories,

        "notice": (
            "Instance coverage evaluates individual detected objects. "
            "Category coverage evaluates unique object categories. "
            "Both use caption word matching and are not ground-truth "
            "accuracy measurements."
        )
    }
# --------------------------------------------------
# AUTHENTICATION
# --------------------------------------------------

def require_user():

    user = current_user()

    if not user:
        abort(401, "Log in again to continue.")

    return user


def image_extension(data):

    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"

    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"

    return None


# --------------------------------------------------
# CREATE CAPTION
# --------------------------------------------------

@bp.post("/api/captions")
@limiter.limit("10 per minute")
def create_caption():

    user = require_user()

    upload = request.files.get("image")

    if not upload:
        abort(400, "Choose an image.")

    data = upload.read(MAX_BYTES + 1)

    if len(data) > MAX_BYTES:
        abort(400, "Choose an image smaller than 5 MB.")

    extension = image_extension(data)

    if not extension:
        abort(400, "Choose a JPG, PNG or WebP image.")

    UPLOAD_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    file_name = f"{uuid.uuid4().hex}.{extension}"

    path = UPLOAD_DIR / file_name

    path.write_bytes(data)

    try:

        # Generate caption.

        caption, token_confidences, model_type = generate_caption(
            path
        )

        # Calculate model token confidence metrics.

        evaluation = calculate_evaluation(
            token_confidences
        )

        # Detect objects in the uploaded image.

        object_analysis = generate_object_analysis(
            path
        )

        # Calculate image-specific metrics and comparison matrix.

        image_evaluation = calculate_image_evaluation(
            caption,
            object_analysis
        )

        # Save image and caption.

        connection = get_db()

        with connection:

            cursor = connection.execute(
                """
                INSERT INTO uploaded_images (user_id, file_name)
                VALUES (?, ?)
                """,
                (user["id"], file_name)
            )

            image_id = cursor.lastrowid

            connection.execute(
                """
                INSERT INTO generated_captions
                (image_id, user_id, caption)
                VALUES (?, ?, ?)
                """,
                (image_id, user["id"], caption)
            )

        return jsonify(

            success=True,

            caption=caption,

            image_id=image_id,

            image_url=f"/api/images/{file_name}",

            model_type=model_type,

            evaluation=evaluation,

            object_analysis=object_analysis,

            image_evaluation=image_evaluation

        ), 201

    except Exception as error:

        print(
            "CAPTION ERROR:",
            repr(error)
        )

        path.unlink(missing_ok=True)

        abort(
            500,
            "Could not generate or save the caption. "
            "Check the server window."
        )


# --------------------------------------------------
# CAPTION HISTORY
# --------------------------------------------------

@bp.get("/api/captions/history")
def history():

    user = require_user()

    rows = query_all(
        """
        SELECT
            c.caption,
            c.created_at,
            i.file_name
        FROM generated_captions c
        JOIN uploaded_images i
            ON i.id = c.image_id
        WHERE c.user_id = ?
        ORDER BY c.id DESC
        LIMIT 50
        """,
        (user["id"],)
    )

    return jsonify(

        success=True,

        history=[

            {

                "caption": row["caption"],

                "image_url": f"/api/images/{row['file_name']}",

                "created_at": row["created_at"].replace(" ", "T"),

            }

            for row in rows

        ]

    )


# --------------------------------------------------
# IMAGE ACCESS
# --------------------------------------------------

@bp.get("/api/images/<file_name>")
def image(file_name):

    user = require_user()

    row = query_one(
        """
        SELECT user_id
        FROM uploaded_images
        WHERE file_name = ?
        """,
        (file_name,)
    )

    if not row or (
        row["user_id"] != user["id"]
        and user["role"] != "admin"
    ):

        abort(404)

    return send_from_directory(
        UPLOAD_DIR,
        file_name
    )