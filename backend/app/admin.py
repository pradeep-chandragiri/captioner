import csv
import io
import shutil
import tempfile
import zipfile

from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, abort, jsonify, request

from .captions import UPLOAD_DIR
from .db import execute, query_all, query_one
from .security import current_user

bp = Blueprint("admin", __name__)

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATASET_DIR = BACKEND_DIR / "datasets"

MAX_DATASET_IMAGES = 10000
MAX_IMAGE_SIZE = 20 * 1024 * 1024
MAX_CSV_SIZE = 10 * 1024 * 1024
MAX_TOTAL_EXTRACTED_SIZE = 1024 * 1024 * 1024


def require_admin():
    user = current_user()

    if not user:
        abort(401, "Please log in as an administrator.")

    if user["role"] != "admin":
        abort(403, "Administrator access required.")

    return user


def validate_dataset_csv(file):
    data = file.read(MAX_CSV_SIZE + 1)

    if len(data) > MAX_CSV_SIZE:
        raise ValueError("CSV file must be smaller than 10 MB.")

    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("CSV file must use UTF-8 encoding.")

    reader = csv.DictReader(io.StringIO(content))

    if not reader.fieldnames:
        raise ValueError("CSV file is empty.")

    columns = {
        column.strip().lower(): column
        for column in reader.fieldnames
        if column
    }

    if "image" not in columns or "caption" not in columns:
        raise ValueError(
            "CSV must contain image and caption columns."
        )

    records = []

    for row in reader:
        image_name = (row.get(columns["image"]) or "").strip()
        caption = (row.get(columns["caption"]) or "").strip()

        if not image_name or not caption:
            raise ValueError(
                "Every CSV row must contain an image name and caption."
            )

        image_name = Path(image_name.replace("\\", "/")).name

        if not image_name:
            raise ValueError("Invalid image filename in CSV.")

        records.append({
            "image": image_name,
            "caption": caption
        })

        if len(records) > 100000:
            raise ValueError("CSV contains too many caption records.")

    if not records:
        raise ValueError("CSV contains no caption records.")

    return records


def extract_dataset_images(upload, destination):
    from PIL import Image

    DATASET_DIR.mkdir(parents=True, exist_ok=True)

    allowed_extensions = {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp"
    }

    extracted = {}
    total_size = 0

    try:
        archive = zipfile.ZipFile(upload)
    except (zipfile.BadZipFile, OSError):
        raise ValueError("The uploaded image archive is not a valid ZIP.")

    with archive:
        for item in archive.infolist():

            if item.is_dir():
                continue

            if item.flag_bits & 0x1:
                raise ValueError("Encrypted ZIP files are not supported.")

            extension = Path(item.filename).suffix.lower()

            if extension not in allowed_extensions:
                continue

            if item.file_size > MAX_IMAGE_SIZE:
                raise ValueError(
                    f"Image {Path(item.filename).name} exceeds the 20 MB limit."
                )

            if item.file_size == 0:
                raise ValueError("The ZIP contains an empty image.")

            total_size += item.file_size

            if total_size > MAX_TOTAL_EXTRACTED_SIZE:
                raise ValueError(
                    "The extracted dataset exceeds the 1 GB limit."
                )

            image_name = Path(
                item.filename.replace("\\", "/")
            ).name

            if not image_name:
                continue

            key = image_name.casefold()

            if key in extracted:
                raise ValueError(
                    f"Duplicate image filename: {image_name}"
                )

            if len(extracted) >= MAX_DATASET_IMAGES:
                raise ValueError(
                    "The dataset exceeds the 10,000 image limit."
                )

            target = destination / image_name

            with archive.open(item) as source:
                with target.open("wb") as output:
                    copied = 0

                    while True:
                        chunk = source.read(1024 * 1024)

                        if not chunk:
                            break

                        copied += len(chunk)

                        if copied > MAX_IMAGE_SIZE:
                            raise ValueError(
                                f"Image {image_name} exceeds the size limit."
                            )

                        output.write(chunk)

            try:
                with Image.open(target) as picture:
                    image_format = picture.format
                    picture.verify()

            except Exception:
                raise ValueError(
                    f"Invalid image file: {image_name}"
                )

            expected_formats = {
                ".jpg": "JPEG",
                ".jpeg": "JPEG",
                ".png": "PNG",
                ".webp": "WEBP"
            }

            if image_format != expected_formats[extension]:
                raise ValueError(
                    f"Image format does not match its extension: {image_name}"
                )

            extracted[key] = image_name

    if not extracted:
        raise ValueError("The ZIP archive contains no supported images.")

    return extracted


@bp.get("/api/admin/overview")
def admin_overview():
    require_admin()

    stats = query_one(
        """
        SELECT
            (SELECT COUNT(*) FROM users WHERE role = 'user') AS users,
            (SELECT COUNT(*) FROM uploaded_images) AS images,
            (SELECT COUNT(*) FROM generated_captions) AS captions
        """
    )

    recent_captions = query_all(
        """
        SELECT
            u.email,
            c.caption,
            c.created_at
        FROM generated_captions c
        JOIN users u ON u.id = c.user_id
        ORDER BY c.id DESC
        LIMIT 10
        """
    )

    return jsonify(
        success=True,
        stats={
            "users": stats["users"],
            "images": stats["images"],
            "captions": stats["captions"]
        },
        recent_captions=[
            {
                "email": item["email"],
                "caption": item["caption"],
                "created_at": item["created_at"]
            }
            for item in recent_captions
        ]
    )


@bp.get("/api/admin/users")
def admin_users():
    require_admin()

    users = query_all(
        """
        SELECT
            u.id,
            u.email,
            u.is_blocked,
            u.created_at,
            (
                SELECT COUNT(*)
                FROM generated_captions c
                WHERE c.user_id = u.id
            ) AS caption_count
        FROM users u
        WHERE u.role = 'user'
        ORDER BY u.id DESC
        """
    )

    return jsonify(
        success=True,
        users=[
            {
                "id": user["id"],
                "email": user["email"],
                "blocked": bool(user["is_blocked"]),
                "caption_count": user["caption_count"],
                "created_at": user["created_at"]
            }
            for user in users
        ]
    )


@bp.patch("/api/admin/users/<int:user_id>")
def update_user(user_id):
    admin = require_admin()

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, "Invalid request.")

    blocked = data.get("blocked")

    if not isinstance(blocked, bool):
        abort(400, "A valid blocked status is required.")

    if user_id == admin["id"]:
        abort(403, "You cannot block your own account.")

    user = query_one(
        "SELECT id FROM users WHERE id = ? AND role = 'user'",
        (user_id,)
    )

    if not user:
        abort(404, "User not found.")

    execute(
        "UPDATE users SET is_blocked = ? WHERE id = ?",
        (int(blocked), user_id)
    )

    return jsonify(
        success=True,
        message="User status updated successfully."
    )


@bp.delete("/api/admin/users/<int:user_id>")
def delete_user(user_id):
    admin = require_admin()

    if user_id == admin["id"]:
        abort(403, "You cannot delete your own account.")

    user = query_one(
        "SELECT id FROM users WHERE id = ? AND role = 'user'",
        (user_id,)
    )

    if not user:
        abort(404, "User not found.")

    execute(
        "DELETE FROM users WHERE id = ?",
        (user_id,)
    )

    return jsonify(
        success=True,
        message="User deleted successfully."
    )


@bp.get("/api/admin/images")
def admin_images():
    require_admin()

    images = query_all(
        """
        SELECT
            i.id,
            i.file_name,
            u.email,
            i.created_at,
            (
                SELECT c.caption
                FROM generated_captions c
                WHERE c.image_id = i.id
                ORDER BY c.id DESC
                LIMIT 1
            ) AS caption
        FROM uploaded_images i
        JOIN users u ON u.id = i.user_id
        ORDER BY i.id DESC
        """
    )

    return jsonify(
        success=True,
        images=[
            {
                "id": image["id"],
                "email": image["email"],
                "caption": image["caption"],
                "created_at": image["created_at"],
                "image_url": f"/api/images/{quote(image['file_name'])}"
            }
            for image in images
        ]
    )


@bp.delete("/api/admin/images/<int:image_id>")
def delete_admin_image(image_id):
    require_admin()

    image = query_one(
        """
        SELECT id, file_name
        FROM uploaded_images
        WHERE id = ?
        """,
        (image_id,)
    )

    if not image:
        abort(404, "Image not found.")

    image_path = Path(UPLOAD_DIR) / image["file_name"]

    if image_path.is_file():
        try:
            image_path.unlink()
        except OSError:
            abort(500, "Unable to delete the uploaded image.")

    execute(
        "DELETE FROM uploaded_images WHERE id = ?",
        (image_id,)
    )

    return jsonify(
        success=True,
        message="Image and related caption records deleted successfully."
    )


@bp.get("/api/admin/history")
def admin_history():
    require_admin()

    history = query_all(
        """
        SELECT
            c.id,
            u.email,
            c.caption,
            c.created_at
        FROM generated_captions c
        JOIN users u ON u.id = c.user_id
        ORDER BY c.id DESC
        """
    )

    return jsonify(
        success=True,
        history=[
            {
                "id": item["id"],
                "email": item["email"],
                "caption": item["caption"],
                "created_at": item["created_at"]
            }
            for item in history
        ]
    )


@bp.get("/api/admin/datasets")
def admin_datasets():
    require_admin()

    datasets = query_all(
        """
        SELECT
            id,
            name,
            image_count,
            caption_count,
            is_active
        FROM datasets
        ORDER BY id DESC
        """
    )

    return jsonify(
        success=True,
        datasets=[
            {
                "id": item["id"],
                "name": item["name"],
                "image_count": item["image_count"],
                "caption_count": item["caption_count"],
                "active": bool(item["is_active"])
            }
            for item in datasets
        ]
    )


@bp.post("/api/admin/datasets")
def upload_dataset():
    require_admin()

    name = request.form.get("name", "").strip()
    images_upload = request.files.get("images")
    captions_upload = request.files.get("captions")

    if not name or len(name) > 80:
        abort(400, "Enter a dataset name between 1 and 80 characters.")

    if not images_upload or not images_upload.filename.lower().endswith(".zip"):
        abort(400, "Upload a valid ZIP image archive.")

    if not captions_upload or not captions_upload.filename.lower().endswith(".csv"):
        abort(400, "Upload a CSV captions file.")

    temporary = None

    try:
        records = validate_dataset_csv(captions_upload)

        DATASET_DIR.mkdir(parents=True, exist_ok=True)

        temporary = Path(
            tempfile.mkdtemp(
                prefix=".dataset-upload-",
                dir=DATASET_DIR
            )
        )

        images_dir = temporary / "images"
        images_dir.mkdir()

        extracted = extract_dataset_images(
            images_upload,
            images_dir
        )

        referenced_images = {
            record["image"].casefold()
            for record in records
        }

        missing = referenced_images - set(extracted)

        if missing:
            examples = ", ".join(sorted(missing)[:5])

            raise ValueError(
                f"CSV references images missing from ZIP: {examples}"
            )

        final_csv = temporary / "captions.csv"

        with final_csv.open(
            "w",
            encoding="utf-8",
            newline=""
        ) as output:

            writer = csv.DictWriter(
                output,
                fieldnames=["image", "caption"]
            )

            writer.writeheader()
            writer.writerows(records)

        dataset_id = execute(
            """
            INSERT INTO datasets
            (name, image_count, caption_count, is_active)
            VALUES (?, ?, ?, 0)
            """,
            (
                name,
                len(referenced_images),
                len(records)
            )
        )

        final_directory = DATASET_DIR / f"dataset_{dataset_id}"

        try:
            temporary.rename(final_directory)

        except OSError:
            execute(
                "DELETE FROM datasets WHERE id = ?",
                (dataset_id,)
            )
            raise ValueError("Unable to store the uploaded dataset.")

        return jsonify(
            success=True,
            message="Dataset uploaded and validated successfully.",
            dataset={
                "id": dataset_id,
                "name": name,
                "image_count": len(referenced_images),
                "caption_count": len(records),
                "active": False
            }
        ), 201

    except ValueError as error:
        abort(400, str(error))

    except Exception as error:
        print("DATASET UPLOAD ERROR:", repr(error))
        abort(500, "Dataset upload failed. Check the server window.")

    finally:
        if temporary and temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)


@bp.patch("/api/admin/datasets/<int:dataset_id>")
def activate_dataset(dataset_id):
    require_admin()

    dataset = query_one(
        "SELECT id, name FROM datasets WHERE id = ?",
        (dataset_id,)
    )

    if not dataset:
        abort(404, "Dataset not found.")

    try:
        from .db import get_db

        connection = get_db()

        with connection:
            connection.execute(
                "UPDATE datasets SET is_active = 0"
            )

            connection.execute(
                "UPDATE datasets SET is_active = 1 WHERE id = ?",
                (dataset_id,)
            )

    except Exception:
        abort(500, "Unable to activate the dataset.")

    return jsonify(
        success=True,
        message="Dataset activated successfully."
    )


@bp.delete("/api/admin/datasets/<int:dataset_id>")
def delete_dataset(dataset_id):
    require_admin()

    dataset = query_one(
        "SELECT id, name FROM datasets WHERE id = ?",
        (dataset_id,)
    )

    if not dataset:
        abort(404, "Dataset not found.")

    directory = DATASET_DIR / f"dataset_{dataset_id}"

    execute(
        "DELETE FROM datasets WHERE id = ?",
        (dataset_id,)
    )

    if directory.exists():
        try:
            shutil.rmtree(directory)
        except OSError:
            print(
                "DATASET CLEANUP WARNING:",
                str(directory)
            )

    return jsonify(
        success=True,
        message="Dataset deleted successfully."
    )


# --------------------------------------------------
# ADMIN PERFORMANCE
# --------------------------------------------------

@bp.get("/api/admin/performance")
def admin_performance():
    require_admin()

    versions = query_all(
        """
        SELECT
            id,
            version,
            bleu1,
            bleu4,
            meteor,
            rouge_l,
            cider,
            sample_count,
            trained_at
        FROM model_metrics
        ORDER BY trained_at DESC, id DESC
        """
    )

    version_data = [
        {
            "version": item["version"],
            "bleu1": item["bleu1"],
            "bleu4": item["bleu4"],
            "meteor": item["meteor"],
            "cider": item["cider"],
            "sample_count": item["sample_count"],
            "trained_at": item["trained_at"]
        }
        for item in versions
    ]

    results = None

    if versions:
        latest = versions[0]

        results = {
            "version": latest["version"],
            "metrics": {
                "bleu1": latest["bleu1"],
                "bleu4": latest["bleu4"],
                "meteor": latest["meteor"],
                "rougeL": latest["rouge_l"],
                "cider": latest["cider"]
            },
            "evaluated_at": latest["trained_at"],
            "sample_count": latest["sample_count"],
            "confusion": None
        }

    return jsonify(
        success=True,
        results=results,
        versions=version_data
    )