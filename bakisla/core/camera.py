"""Webcam erişimi (OpenCV)."""

import sys
from typing import Optional

import cv2
import numpy as np


class Camera:
    """Webcam'i açar, kare okur ve kapatır."""

    def __init__(self, index: int, width: int, height: int) -> None:
        """Kamera numarasını ve istenen çözünürlüğü saklar."""
        self.index = index
        self.width = width
        self.height = height
        self._capture: Optional[cv2.VideoCapture] = None

    def open(self) -> bool:
        """Kamerayı açar. Açılamazsa False döner."""
        # Windows'ta DirectShow daha hızlı açılıyor, olmazsa varsayılanı dene.
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
        for backend in backends:
            capture = cv2.VideoCapture(self.index, backend)
            if capture.isOpened():
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                ok, _ = capture.read()
                if ok:
                    self._capture = capture
                    return True
            capture.release()
        return False

    def read(self) -> Optional[np.ndarray]:
        """Bir kare okur (BGR). Okunamazsa None döner."""
        if self._capture is None:
            return None
        ok, frame = self._capture.read()
        return frame if ok else None

    def release(self) -> None:
        """Kamerayı serbest bırakır."""
        if self._capture is not None:
            self._capture.release()
            self._capture = None
