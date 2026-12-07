"""Downloads the two small ONNX face models (YuNet detector + SFace recogniser) into ./models."""
import os                                   # file-system helpers
import urllib.request                       # simple HTTP downloader (standard library)

BASE = "https://github.com/opencv/opencv_zoo/raw/main/models"   # official OpenCV model zoo
FILES = {                                                       # file name -> download URL
    "face_detection_yunet_2023mar.onnx": f"{BASE}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": f"{BASE}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
os.makedirs("models", exist_ok=True)                            # make sure the folder exists
for name, url in FILES.items():                                 # loop over both models
    dest = os.path.join("models", name)                         # where to save it
    if os.path.exists(dest) and os.path.getsize(dest) > 100_000:  # skip if already downloaded
        print("already have", name); continue
    print("downloading", name, "...")                           # progress message
    urllib.request.urlretrieve(url, dest)                       # download the file
print("done")                                                   # finished
