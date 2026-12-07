"""Number plate reader: OpenCV finds plate-shaped rectangles, Tesseract OCR reads the characters."""
import re                                                       # text cleaning
import cv2                                                      # image processing
import pytesseract                                              # Python wrapper for the Tesseract OCR program
from difflib import SequenceMatcher                             # fuzzy text comparison
from . import config                                            # settings

def normalize(text: str) -> str:
    """Keep only letters/digits (English + Bangla), upper-case them. 'dha-metro 12 3456' -> 'DHAMETRO123456'."""
    return re.sub(r"[^0-9A-Za-z\u0980-\u09FF]", "", text or "").upper()

def similar(a: str, b: str) -> float:
    """0..1 similarity between two normalised plates (1 = identical)."""
    return SequenceMatcher(None, a, b).ratio()

class PlateEngine:
    """Locates and reads a number plate in a camera frame."""

    def _ocr(self, gray):
        """OCR one grayscale crop -> (text, confidence 0-100)."""
        gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)       # enlarge: OCR likes big text
        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)       # black/white
        cfg = "--psm 7"                                                                # psm 7 = 'one line of text'
        if config.PLATE_LANG == "eng":                                                 # whitelist only for English
            cfg += " -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
        d = pytesseract.image_to_data(bw, lang=config.PLATE_LANG, config=cfg,
                                      output_type=pytesseract.Output.DICT)             # words + confidences
        words = [(t, float(c)) for t, c in zip(d["text"], d["conf"]) if t.strip() and float(c) > 0]
        if not words:                                                                  # nothing readable
            return "", 0.0
        text = normalize("".join(t for t, _ in words))                                 # join all words
        return text, sum(c for _, c in words) / len(words)                             # average confidence

    def _candidates(self, gray):
        """Yield crops that look like plates (wide rectangles), biggest first."""
        blur = cv2.bilateralFilter(gray, 11, 17, 17)                                   # smooth noise, keep edges
        edges = cv2.Canny(blur, 30, 200)                                               # edge map
        cnts, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)      # outlines
        for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:15]:                 # 15 biggest outlines
            x, y, w, h = cv2.boundingRect(c)                                           # bounding box
            if h > 0 and 1.5 <= w / h <= 6.5 and w > 60 and h > 15:                    # plate-like shape & size
                yield gray[y:y + h, x:x + w]                                           # the crop

    def read(self, img):
        """Return the best plate text found in the colour image, or None."""
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)                                   # OCR works on gray
        best_text, best_score = None, 0.0                                              # best candidate so far
        try:
            for crop in self._candidates(gray):                                        # try each plate-like box
                text, conf = self._ocr(crop)                                           # read it
                if len(text) >= 4 and conf >= config.PLATE_MIN_CONF:                   # plausible plate?
                    score = conf * len(text)                                           # prefer long + confident
                    if score > best_score:                                             # keep the best
                        best_text, best_score = text, score
        except pytesseract.TesseractNotFoundError:                                     # program not installed
            print("[plate] Tesseract is not installed - see README")
            return None
        return best_text                                                               # may be None
