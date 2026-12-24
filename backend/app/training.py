import csv
import random
import threading

from datetime import datetime
from pathlib import Path

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    request
)

from .db import execute, query_all, query_one
from .security import current_user


bp = Blueprint("training", __name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATASET_DIR = BACKEND_DIR / "datasets"

SUPPORTED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp"
}

# One training worker per application process.
training_lock = threading.Lock()

# Conservative initial GPU memory requirement.
MINIMUM_FREE_GPU_MEMORY = 10 * 1024 ** 3


def current_timestamp():
    return datetime.now().isoformat(timespec="seconds")


# --------------------------------------------------
# ADMIN AUTHENTICATION
# --------------------------------------------------

def require_admin():

    user = current_user()

    if not user:
        abort(401, "Please log in as an administrator.")

    if user["role"] != "admin":
        abort(403, "Administrator access required.")

    return user


# --------------------------------------------------
# DATASET LOADING
# --------------------------------------------------

def load_dataset(dataset_id):

    dataset = query_one(
        """
        SELECT id, name, image_count, caption_count
        FROM datasets
        WHERE id = ?
        """,
        (dataset_id,)
    )

    if not dataset:
        raise ValueError("Dataset not found.")

    dataset_path = DATASET_DIR / f"dataset_{dataset_id}"

    images_path = dataset_path / "images"
    captions_path = dataset_path / "captions.csv"

    if not images_path.is_dir():
        raise ValueError("Dataset images directory is missing.")

    if not captions_path.is_file():
        raise ValueError("Dataset captions CSV is missing.")

    records = []

    with captions_path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:
            raise ValueError("Invalid captions CSV.")

        columns = {
            column.strip().lower(): column
            for column in reader.fieldnames
            if column
        }

        if "image" not in columns or "caption" not in columns:
            raise ValueError(
                "CSV must contain image and caption columns."
            )

        for row in reader:

            image_name = (
                row.get(columns["image"]) or ""
            ).strip()

            caption = (
                row.get(columns["caption"]) or ""
            ).strip()

            if not image_name or not caption:
                continue

            image_name = Path(
                image_name.replace("\\", "/")
            ).name

            image_path = images_path / image_name

            if not image_path.is_file():
                raise ValueError(
                    f"Image not found: {image_name}"
                )

            if image_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                raise ValueError(
                    f"Unsupported image format: {image_name}"
                )

            records.append({
                "image": str(image_path),
                "image_name": image_name,
                "caption": caption
            })

    if not records:
        raise ValueError(
            "Dataset contains no valid records."
        )

    return dataset, records


# --------------------------------------------------
# TRAINING AND VALIDATION SPLIT
# --------------------------------------------------

def split_dataset(
    records,
    validation_ratio=0.2,
    seed=42
):

    image_names = sorted({
        record["image_name"]
        for record in records
    })

    if len(image_names) < 2:
        raise ValueError(
            "At least two unique images are required."
        )

    random_generator = random.Random(seed)

    random_generator.shuffle(image_names)

    validation_count = max(
        1,
        round(len(image_names) * validation_ratio)
    )

    validation_images = set(
        image_names[:validation_count]
    )

    training_records = []
    validation_records = []

    for record in records:

        if record["image_name"] in validation_images:
            validation_records.append(record)

        else:
            training_records.append(record)

    return training_records, validation_records


# --------------------------------------------------
# GPU HARDWARE CHECK
# --------------------------------------------------

def check_training_hardware():

    import torch

    if not torch.cuda.is_available():

        return {
            "device": "cpu",
            "cuda_available": False,
            "gpu_name": None,
            "free_memory_gb": None,
            "total_memory_gb": None,
            "ready": False,
            "message": (
                "GPU unavailable. Full BLIP fine-tuning "
                "cannot start on this computer."
            )
        }

    free_memory, total_memory = torch.cuda.mem_get_info(0)

    free_memory_gb = round(
        free_memory / (1024 ** 3), 2
    )

    total_memory_gb = round(
        total_memory / (1024 ** 3), 2
    )

    ready = (
        free_memory >= MINIMUM_FREE_GPU_MEMORY
    )

    if ready:

        message = (
            "GPU and memory checks passed. "
            "Training can be started."
        )

    else:

        message = (
            "At least 10 GB of free GPU memory "
            "is required by this configuration."
        )

    return {
        "device": "cuda",
        "cuda_available": True,
        "gpu_name": torch.cuda.get_device_name(0),
        "free_memory_gb": free_memory_gb,
        "total_memory_gb": total_memory_gb,
        "ready": ready,
        "message": message
    }


# --------------------------------------------------
# JOB FAILURE HANDLING
# --------------------------------------------------

def mark_job_failed(job_id, error):

    execute(
        """
        UPDATE training_jobs
        SET
            status = 'failed',
            error_message = ?,
            finished_at = ?
        WHERE id = ?
        AND status IN ('queued', 'running')
        """,
        (
            str(error)[:1000],
            current_timestamp(),
            job_id
        )
    )


# --------------------------------------------------
# BACKGROUND TRAINING WORKER
# --------------------------------------------------

def training_worker(app, job_id):

    try:

        with app.app_context():

            job = query_one(
                """
                SELECT *
                FROM training_jobs
                WHERE id = ?
                """,
                (job_id,)
            )

            if not job:
                raise ValueError("Training job not found.")

            if job["status"] != "running":
                raise ValueError(
                    "Training job is not in the running state."
                )

            dataset, records = load_dataset(
                job["dataset_id"]
            )

            training_records, validation_records = split_dataset(
                records
            )

            from .training_engine import train_model

            train_model(
                job_id=job_id,
                dataset_id=job["dataset_id"],
                training_records=training_records,
                validation_records=validation_records,
                total_epochs=job["total_epochs"]
            )

    except Exception as error:

        print(
            f"TRAINING WORKER ERROR (Job {job_id}):",
            repr(error)
        )

        try:

            with app.app_context():

                mark_job_failed(job_id, error)

        except Exception as database_error:

            print(
                "Could not update training job:",
                repr(database_error)
            )

    finally:

        if training_lock.locked():
            training_lock.release()


# --------------------------------------------------
# GET TRAINING JOBS
# --------------------------------------------------

@bp.get("/api/admin/training/jobs")
def get_training_jobs():

    require_admin()

    jobs = query_all(
        """
        SELECT
            id,
            dataset_id,
            status,
            current_epoch,
            total_epochs,
            progress,
            training_loss,
            validation_loss,
            model_version,
            error_message,
            started_at,
            finished_at,
            created_at
        FROM training_jobs
        ORDER BY id DESC
        LIMIT 50
        """
    )

    return jsonify(
        success=True,
        jobs=[
            dict(job)
            for job in jobs
        ]
    )


# --------------------------------------------------
# CREATE TRAINING JOB
# --------------------------------------------------

@bp.post("/api/admin/training/jobs")
def create_training_job():

    require_admin()

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    dataset_id = data.get("dataset_id")

    total_epochs = data.get(
        "total_epochs",
        3
    )

    if (
        not isinstance(dataset_id, int)
        or isinstance(dataset_id, bool)
    ):
        abort(400, "A valid dataset ID is required.")

    if (
        not isinstance(total_epochs, int)
        or isinstance(total_epochs, bool)
        or not 1 <= total_epochs <= 20
    ):
        abort(
            400,
            "Epochs must be between 1 and 20."
        )

    try:

        dataset, records = load_dataset(dataset_id)

        training_records, validation_records = split_dataset(
            records
        )

    except (
        ValueError,
        OSError,
        csv.Error
    ) as error:

        abort(400, str(error))

    existing_job = query_one(
        """
        SELECT id
        FROM training_jobs
        WHERE status IN ('queued', 'running')
        LIMIT 1
        """
    )

    if existing_job:
        abort(
            409,
            "Another training job is already queued or running."
        )

    job_id = execute(
        """
        INSERT INTO training_jobs (
            dataset_id,
            status,
            current_epoch,
            total_epochs,
            progress
        )
        VALUES (?, 'queued', 0, ?, 0)
        """,
        (
            dataset_id,
            total_epochs
        )
    )

    unique_images = {
        record["image_name"]
        for record in records
    }

    return jsonify(
        success=True,
        message="Training job created successfully.",
        job={
            "id": job_id,
            "dataset_id": dataset_id,
            "dataset_name": dataset["name"],
            "total_images": len(unique_images),
            "training_records": len(training_records),
            "validation_records": len(validation_records),
            "total_epochs": total_epochs,
            "status": "queued"
        }
    ), 201


# --------------------------------------------------
# START TRAINING JOB
# --------------------------------------------------

@bp.post("/api/admin/training/jobs/<int:job_id>/start")
def start_training_job(job_id):

    require_admin()

    try:

        hardware = check_training_hardware()

    except ImportError:

        abort(
            503,
            "PyTorch is not installed."
        )

    except Exception as error:

        abort(503, str(error))

    if not hardware["ready"]:

        abort(
            503,
            hardware["message"]
        )

    if not training_lock.acquire(blocking=False):

        abort(
            409,
            "Another training worker is already running."
        )

    try:

        execute(
            """
            UPDATE training_jobs
            SET
                status = 'running',
                started_at = ?,
                error_message = NULL
            WHERE id = ?
            AND status = 'queued'
            AND NOT EXISTS (
                SELECT 1
                FROM training_jobs
                WHERE status = 'running'
                AND id != ?
            )
            """,
            (
                current_timestamp(),
                job_id,
                job_id
            )
        )

        job = query_one(
            """
            SELECT id, status
            FROM training_jobs
            WHERE id = ?
            """,
            (job_id,)
        )

        if not job:
            abort(404, "Training job not found.")

        if job["status"] != "running":

            abort(
                409,
                "Job cannot be started. It may already be running, "
                "cancelled, or another job is active."
            )

        app = current_app._get_current_object()

        worker = threading.Thread(
            target=training_worker,
            args=(app, job_id),
            daemon=True
        )

        worker.start()

    except Exception:

        try:
            mark_job_failed(
                job_id,
                "Could not start the training worker."
            )
        finally:
            training_lock.release()

        raise

    return jsonify(
        success=True,
        message="Training worker started.",
        job_id=job_id,
        hardware=hardware
    ), 202


# --------------------------------------------------
# CANCEL QUEUED TRAINING JOB
# --------------------------------------------------

@bp.post("/api/admin/training/jobs/<int:job_id>/cancel")
def cancel_training_job(job_id):

    require_admin()

    execute(
        """
        UPDATE training_jobs
        SET
            status = 'cancelled',
            finished_at = ?
        WHERE id = ?
        AND status = 'queued'
        """,
        (
            current_timestamp(),
            job_id
        )
    )

    job = query_one(
        """
        SELECT id, status
        FROM training_jobs
        WHERE id = ?
        """,
        (job_id,)
    )

    if not job:
        abort(404, "Training job not found.")

    if job["status"] != "cancelled":

        abort(
            409,
            "Only queued training jobs can be cancelled."
        )

    return jsonify(
        success=True,
        message="Training job cancelled successfully.",
        job_id=job_id,
        status="cancelled"
    )


# --------------------------------------------------
# TRAINING HARDWARE PREFLIGHT
# --------------------------------------------------

@bp.get("/api/admin/training/preflight")
def training_preflight():

    require_admin()

    try:

        hardware = check_training_hardware()

        return jsonify(
            success=True,

            hardware={
                "device": hardware["device"],
                "cuda_available": hardware["cuda_available"],
                "gpu_name": hardware["gpu_name"],
                "free_memory_gb": hardware["free_memory_gb"],
                "total_memory_gb": hardware["total_memory_gb"]
            },

            training={
                "ready": hardware["ready"],
                "message": hardware["message"]
            }
        )

    except ImportError:

        abort(
            500,
            "PyTorch is not installed."
        )

    except Exception as error:

        abort(503, str(error))

#training.py