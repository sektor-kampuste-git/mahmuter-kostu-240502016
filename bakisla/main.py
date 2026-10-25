"""Bakışla - webcam ile göz kontrollü masaüstü uygulaması.

Çalıştırmak için bu klasörde:  python main.py
"""

from app import App
from config import load_settings


def main() -> None:
    """Ayarları yükleyip uygulamayı başlatır."""
    settings = load_settings()
    App(settings).run()


if __name__ == "__main__":
    main()
