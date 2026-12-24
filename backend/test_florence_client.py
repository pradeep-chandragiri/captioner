import json
import urllib.request

image_path = input("Enter image path: ").strip().strip('"')

with open(image_path, "rb") as image:
    data = image.read()

request = urllib.request.Request(
    "http://127.0.0.1:5055/caption",
    data=data,
    headers={"Content-Type": "application/octet-stream"},
    method="POST"
)

with urllib.request.urlopen(request, timeout=120) as response:
    result = json.loads(response.read().decode("utf-8"))

print("\nGenerated caption:")
print(result["caption"])