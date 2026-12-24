import gc
import shutil
import uuid

from datetime import datetime
from pathlib import Path

import torch

from PIL import Image
from torch.utils.data import Dataset, DataLoader

from transformers import (
    BlipForConditionalGeneration,
    BlipProcessor
)

from .db import execute, get_db


BACKEND_DIR = Path(__file__).resolve().parents[1]

MODEL_DIR = BACKEND_DIR / "models"
TRAINED_MODEL_DIR = BACKEND_DIR / "trained_models"

MODEL_NAME = "Salesforce/blip-image-captioning-base"

BATCH_SIZE = 1
GRADIENT_ACCUMULATION = 4
LEARNING_RATE = 5e-6
MAX_CAPTION_LENGTH = 40


def current_timestamp():
    return datetime.now().isoformat(timespec="seconds")


# --------------------------------------------------
# DATASET
# --------------------------------------------------

class CaptionDataset(Dataset):

    def __init__(self, records):
        self.records = records

    def __len__(self):
        return len(self.records)

    def __getitem__(self, index):

        record = self.records[index]

        with Image.open(record["image"]) as image:
            image = image.convert("RGB")

        return {
            "image": image,
            "caption": record["caption"]
        }


# --------------------------------------------------
# BATCH PREPARATION
# --------------------------------------------------

def collate_batch(batch, processor):

    images = [
        item["image"]
        for item in batch
    ]

    captions = [
        item["caption"]
        for item in batch
    ]

    inputs = processor(
        images=images,
        text=captions,
        padding="max_length",
        truncation=True,
        max_length=MAX_CAPTION_LENGTH,
        return_tensors="pt"
    )

    labels = inputs["input_ids"].clone()

    labels[
        labels == processor.tokenizer.pad_token_id
    ] = -100

    inputs["labels"] = labels

    return inputs


# --------------------------------------------------
# JOB UPDATES
# --------------------------------------------------

def update_job(job_id, **values):

    allowed_columns = {
        "status",
        "current_epoch",
        "progress",
        "training_loss",
        "validation_loss",
        "model_version",
        "error_message",
        "started_at",
        "finished_at"
    }

    if not values:
        return

    if not set(values).issubset(allowed_columns):
        raise ValueError("Invalid training job update.")

    assignments = ", ".join(
        f"{column} = ?"
        for column in values
    )

    params = list(values.values())
    params.append(job_id)

    execute(
        f"""
        UPDATE training_jobs
        SET {assignments}
        WHERE id = ?
        """,
        tuple(params)
    )


# --------------------------------------------------
# TRAINING / VALIDATION EPOCH
# --------------------------------------------------

def run_epoch(
    model,
    loader,
    optimizer,
    device,
    training=True
):

    model.train(training)

    total_loss = 0.0
    batches = len(loader)

    if batches == 0:
        raise ValueError(
            "Training or validation loader is empty."
        )

    if training:
        optimizer.zero_grad(set_to_none=True)

    context = (
        torch.enable_grad
        if training
        else torch.no_grad
    )

    with context():

        for step, inputs in enumerate(loader):

            inputs = {
                key: value.to(device)
                for key, value in inputs.items()
            }

            with torch.autocast(
                device_type="cuda",
                dtype=torch.float16,
                enabled=(device.type == "cuda")
            ):

                outputs = model(**inputs)
                loss = outputs.loss

            if training:

                group_start = (
                    step // GRADIENT_ACCUMULATION
                ) * GRADIENT_ACCUMULATION

                group_size = min(
                    GRADIENT_ACCUMULATION,
                    batches - group_start
                )

                scaled_loss = loss / group_size

                scaled_loss.backward()

                if (
                    (step + 1) % GRADIENT_ACCUMULATION == 0
                    or step + 1 == batches
                ):

                    torch.nn.utils.clip_grad_norm_(
                        model.parameters(),
                        max_norm=1.0
                    )

                    optimizer.step()

                    optimizer.zero_grad(
                        set_to_none=True
                    )

            total_loss += loss.detach().item()

    return total_loss / batches


# --------------------------------------------------
# MODEL REGISTRATION
# --------------------------------------------------

def register_trained_model(
    job_id,
    dataset_id,
    model_version,
    checkpoint_path
):

    connection = get_db()

    with connection:

        connection.execute(
            """
            UPDATE model_versions
            SET is_active = 0
            """
        )

        connection.execute(
            """
            INSERT INTO model_versions (
                version,
                base_model,
                checkpoint_path,
                dataset_id,
                training_job_id,
                is_active
            )
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (
                model_version,
                MODEL_NAME,
                str(checkpoint_path),
                dataset_id,
                job_id
            )
        )

        connection.execute(
            """
            UPDATE training_jobs
            SET
                status = 'completed',
                model_version = ?,
                progress = 100,
                finished_at = ?,
                error_message = NULL
            WHERE id = ?
            """,
            (
                model_version,
                current_timestamp(),
                job_id
            )
        )


# --------------------------------------------------
# TRAIN MODEL
# --------------------------------------------------

def train_model(
    job_id,
    dataset_id,
    training_records,
    validation_records,
    total_epochs=3
):

    model = None
    processor = None
    optimizer = None

    checkpoint_path = None
    model_version = None

    training_completed = False

    try:

        if not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA GPU is required for this training worker."
            )

        if not training_records:
            raise ValueError(
                "Training dataset is empty."
            )

        if not validation_records:
            raise ValueError(
                "Validation dataset is empty."
            )

        if total_epochs < 1:
            raise ValueError(
                "At least one training epoch is required."
            )

        device = torch.device("cuda")

        model_version = (
            f"blip_{uuid.uuid4().hex[:8]}"
        )

        checkpoint_path = (
            TRAINED_MODEL_DIR / model_version
        )

        TRAINED_MODEL_DIR.mkdir(
            parents=True,
            exist_ok=True
        )

        # Load original BLIP model.

        processor = BlipProcessor.from_pretrained(
            MODEL_NAME,
            cache_dir=MODEL_DIR,
            local_files_only=True
        )

        model = BlipForConditionalGeneration.from_pretrained(
            MODEL_NAME,
            cache_dir=MODEL_DIR,
            local_files_only=True
        )

        model.to(device)

        optimizer = torch.optim.AdamW(
            model.parameters(),
            lr=LEARNING_RATE
        )

        # Prepare datasets.

        training_dataset = CaptionDataset(
            training_records
        )

        validation_dataset = CaptionDataset(
            validation_records
        )

        training_loader = DataLoader(
            training_dataset,
            batch_size=BATCH_SIZE,
            shuffle=True,
            num_workers=0,
            collate_fn=lambda batch: collate_batch(
                batch,
                processor
            )
        )

        validation_loader = DataLoader(
            validation_dataset,
            batch_size=BATCH_SIZE,
            shuffle=False,
            num_workers=0,
            collate_fn=lambda batch: collate_batch(
                batch,
                processor
            )
        )

        update_job(
            job_id,
            status="running",
            started_at=current_timestamp(),
            error_message=None
        )

        # Training loop.

        for epoch in range(total_epochs):

            training_loss = run_epoch(
                model,
                training_loader,
                optimizer,
                device,
                training=True
            )

            validation_loss = run_epoch(
                model,
                validation_loader,
                optimizer,
                device,
                training=False
            )

            progress = int(
                ((epoch + 1) / total_epochs) * 100
            )

            # Save checkpoint.

            model.save_pretrained(
                checkpoint_path
            )

            processor.save_pretrained(
                checkpoint_path
            )

            update_job(
                job_id,
                current_epoch=epoch + 1,
                progress=progress,
                training_loss=training_loss,
                validation_loss=validation_loss
            )

        # Register model and complete job atomically.

        register_trained_model(
            job_id,
            dataset_id,
            model_version,
            checkpoint_path
        )

        training_completed = True

        return model_version

    except Exception as error:

        update_job(
            job_id,
            status="failed",
            error_message=str(error)[:1000],
            finished_at=current_timestamp()
        )

        raise

    finally:

        if optimizer is not None:
            del optimizer

        if model is not None:
            del model

        if processor is not None:
            del processor

        gc.collect()

        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        # Remove incomplete checkpoints.

        if (
            not training_completed
            and checkpoint_path is not None
            and checkpoint_path.exists()
        ):

            shutil.rmtree(
                checkpoint_path,
                ignore_errors=True
            )