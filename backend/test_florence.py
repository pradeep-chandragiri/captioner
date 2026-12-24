import time
import torch
from PIL import Image
from transformers import AutoProcessor, AutoModelForCausalLM

MODEL_PATH = "florence_model"

print("Loading processor...")
processor = AutoProcessor.from_pretrained(
    MODEL_PATH,
    trust_remote_code=True,
    local_files_only=True
)

print("Loading model...")
model = AutoModelForCausalLM.from_pretrained(
    MODEL_PATH,
    trust_remote_code=True,
    local_files_only=True,
    use_safetensors=True,
    torch_dtype=torch.float32
)

model.eval()

image_path = input("Enter image path: ").strip().strip('"')
image = Image.open(image_path).convert("RGB")

prompt = "<MORE_DETAILED_CAPTION>"

inputs = processor(
    text=prompt,
    images=image,
    return_tensors="pt"
)

print("Generating caption...")
start = time.time()

with torch.inference_mode():
    generated_ids = model.generate(
        input_ids=inputs["input_ids"],
        pixel_values=inputs["pixel_values"],
        max_new_tokens=128,
        num_beams=3
    )

caption = processor.batch_decode(
    generated_ids,
    skip_special_tokens=False
)[0]

result = processor.post_process_generation(
    caption,
    task=prompt,
    image_size=(image.width, image.height)
)

print("\nGenerated Caption:")
print(result)

print("\nInference time:", round(time.time() - start, 2), "seconds")