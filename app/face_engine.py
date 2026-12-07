"""One-shot face recognition using OpenCV YuNet (detector) + SFace (recogniser). No dlib, no GPU needed."""
import cv2                                                      # image processing + the two ONNX models
import numpy as np                                              # vector maths
from . import config                                            # settings (model paths, threshold)

class FaceEngine:
    """Finds the nearest face in a picture and turns it into a 128-number fingerprint."""

    def __init__(self):
        """Load both models once at start-up (loading is slow, using them is fast)."""
        # Detector: finds faces. Args: model, config, input size, score thr, nms thr, top-k
        self.detector = cv2.FaceDetectorYN.create(str(config.DETECTOR_MODEL), "", (320, 320), 0.8, 0.3, 5000)
        # Recogniser: converts an aligned face into a feature vector
        self.recognizer = cv2.FaceRecognizerSF.create(str(config.RECOGNIZER_MODEL), "")

    def embed(self, img):
        """Return the fingerprint (np.array) of the LARGEST/nearest face, or None if no face."""
        h, w = img.shape[:2]                                    # image size
        self.detector.setInputSize((w, h))                      # tell detector the size of this image
        _, faces = self.detector.detect(img)                    # run detection
        if faces is None or len(faces) == 0:                    # nobody in the picture
            return None
        nearest = max(faces, key=lambda f: f[2] * f[3])         # biggest box (width*height) = nearest person
        aligned = self.recognizer.alignCrop(img, nearest)       # straighten + crop using eye/nose landmarks
        return self.recognizer.feature(aligned).flatten().astype(np.float32)  # 1-D fingerprint

    @staticmethod
    def match(embedding, known):
        """Compare against {id: (name, vector)}. Return (id, name, score); id=None if nobody is close enough."""
        best_id, best_name, best = None, None, -1.0             # start with 'nothing found'
        a = embedding / (np.linalg.norm(embedding) + 1e-9)      # normalise the probe vector
        for pid, (name, vec) in known.items():                  # check every enrolled person
            b = np.asarray(vec, dtype=np.float32)               # stored vector
            b = b / (np.linalg.norm(b) + 1e-9)                  # normalise it
            score = float(np.dot(a, b))                         # cosine similarity (1 = identical)
            if score > best:                                    # keep the best so far
                best_id, best_name, best = pid, name, score
        if best >= config.FACE_THRESHOLD:                       # good enough -> accept
            return best_id, best_name, best
        return None, None, best                                 # otherwise 'Unknown'
