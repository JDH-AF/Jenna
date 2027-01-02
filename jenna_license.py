"""Показ полного текста лицензии Jenna."""
from pathlib import Path
import sys

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout, QTextBrowser


def show_license(parent=None):
    """Открывает локальный LICENSE в отдельном прокручиваемом окне."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Лицензия Jenna Community License 1.0")
    dialog.resize(680, 620)
    layout = QVBoxLayout(dialog)
    browser = QTextBrowser(dialog)
    browser.setOpenExternalLinks(True)
    if getattr(sys, "frozen", False):
        license_path = Path(sys.executable).resolve().parent / "LICENSE"
    else:
        license_path = Path(__file__).resolve().with_name("LICENSE")
    try:
        content = license_path.read_text(encoding="utf-8")
    except OSError:
        content = "Не удалось прочитать LICENSE. Файл должен находиться рядом с Jenna.exe или исходниками."
    browser.setPlainText(content)
    layout.addWidget(browser)
    buttons = QDialogButtonBox(QDialogButtonBox.Close, parent=dialog)
    buttons.rejected.connect(dialog.reject)
    buttons.accepted.connect(dialog.accept)
    layout.addWidget(buttons)
    dialog.exec()
