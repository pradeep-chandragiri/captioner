import io
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForCausalLM


BACKEND_DIR = Path(__file__).resolve().parent
MODEL_PATH = BACKEND_DIR / "florence_model"

CAPTION_TASK = "<MORE_DETAILED_CAPTION>"
DETECTION_TASK = "<OD>"

MAX_BYTES = 5 * 1024 * 1024


print("Loading Florence-2 processor...", flush=True)

processor = AutoProcessor.from_pretrained(
    str(MODEL_PATH),
    trust_remote_code=True,
    local_files_only=True
)

print("Loading Florence-2 model...", flush=True)

model = AutoModelForCausalLM.from_pretrained(
    str(MODEL_PATH),
    trust_remote_code=True,
    local_files_only=True,
    use_safetensors=True,
    torch_dtype=torch.float32
)

model.eval()

print("FLORENCE MODEL READY", flush=True)


def run_florence_task(image, task):
    inputs = processor(
        text=task,
        images=image,
        return_tensors="pt"
    )

    with torch.inference_mode():
        generated_ids = model.generate(
            input_ids=inputs["input_ids"],
            pixel_values=inputs["pixel_values"],
            max_new_tokens=128,
            num_beams=3
        )

    generated_text = processor.batch_decode(
        generated_ids,
        skip_special_tokens=False
    )[0]

    return processor.post_process_generation(
        generated_text,
        task=task,
        image_size=(image.width, image.height)
    )


class CaptionHandler(BaseHTTPRequestHandler):

    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()

        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(
                200,
                {"success": True}
            )
        else:
            self.send_json(
                404,
                {"error": "Not found"}
            )

    def do_POST(self):

        if self.path not in ("/caption", "/detect"):
            self.send_json(
                404,
                {"error": "Not found"}
            )
            return

        try:
            length = int(
                self.headers.get("Content-Length", 0)
            )

            if length <= 0 or length > MAX_BYTES:
                self.send_json(
                    400,
                    {"error": "Invalid image size"}
                )
                return

            data = self.rfile.read(length)

            if len(data) != length:
                self.send_json(
                    400,
                    {"error": "Incomplete image"}
                )
                return

            with Image.open(io.BytesIO(data)) as source:

                image = source.convert("RGB")

                # Caption generation
                if self.path == "/caption":

                    result = run_florence_task(
                        image,
                        CAPTION_TASK
                    )

                    caption = result[CAPTION_TASK]

                    self.send_json(
                        200,
                        {
                            "success": True,
                            "caption": caption
                        }
                    )

                # Object detection
                elif self.path == "/detect":

                    result = run_florence_task(
                        image,
                        DETECTION_TASK
                    )

                    detection = result[DETECTION_TASK]

                    boxes = detection.get("bboxes", [])
                    labels = detection.get("labels", [])

                    objects = []

                    for label, box in zip(labels, boxes):

                        objects.append({
                            "label": str(label),
                            "bbox": [
                                float(value)
                                for value in box
                            ]
                        })

                    self.send_json(
                        200,
                        {
                            "success": True,
                            "object_count": len(objects),
                            "objects": objects,
                            "image_width": image.width,
                            "image_height": image.height
                        }
                    )

        except Exception as error:

            print(
                "FLORENCE ERROR:",
                repr(error),
                flush=True
            )

            self.send_json(
                500,
                {"error": "Florence processing failed"}
            )


server = HTTPServer(
    ("127.0.0.1", 5055),
    CaptionHandler
)

print(
    "Florence service running at http://127.0.0.1:5055",
    flush=True
)

server.serve_forever()