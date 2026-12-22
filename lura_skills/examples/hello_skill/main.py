"""Minimal Lura skill. Copy this folder directly under lura_skills/ to enable it."""
from PyQt6.QtWidgets import QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget

def register(api):
    labels = {
        "uk": ("Скажи Лурі щось…", "Відповісти", "Я поруч 💜"),
        "ru": ("Скажи Луре что-нибудь…", "Ответить", "Я рядом 💜"),
        "en": ("Tell Lura something…", "Send", "I'm here 💜"),
    }
    placeholder, button_text, idle_text = labels.get(api.language, labels["en"])

    def build(parent):
        root = QWidget(parent)
        layout = QVBoxLayout(root)
        title = QLabel(idle_text, root)
        prompt = QLineEdit(root)
        prompt.setPlaceholderText(placeholder)
        result = QLabel("", root)
        send = QPushButton(button_text, root)
        send.clicked.connect(lambda: result.setText(prompt.text().strip() or idle_text))
        layout.addWidget(title)
        layout.addWidget(prompt)
        layout.addWidget(send)
        layout.addWidget(result)
        layout.addStretch(1)
        return root

    for slot, titles in (
        ("main", {"uk": "Мій скіл", "ru": "Мой скилл", "en": "My skill"}),
        ("left", {"uk": "Мій лівий інструмент", "ru": "Мой левый инструмент", "en": "My left tool"}),
        ("right", {"uk": "Моя бічна панель", "ru": "Моя боковая панель", "en": "My side panel"}),
        ("window", {"uk": "Моє окреме вікно", "ru": "Моё отдельное окно", "en": "My separate window"}),
    ):
        api.add_panel(slot, titles, build)
    api.add_action({"uk": "Показати вітання", "ru": "Показать приветствие", "en": "Show greeting"},
                   lambda: QMessageBox.information(None, "Lura", idle_text))
