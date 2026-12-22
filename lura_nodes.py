# -*- coding: utf-8 -*-
"""
lura_nodes.py — режим «Шаблони»: Лура без ШІ, яку користувач збирає сам із нодів.

  • каталог нод (тригери, дії, логіка, дані, система) — 40+ штук, усе перекладено uk / en / ru;
  • TemplateRunner — виконує граф: реагує на повідомлення, дотики, час, запуск, тишу, настрій користувача;
  • NodeEditor — графічний редактор (QGraphicsView): перетягування нод, з'єднання портів, зум, властивості.

Шаблон = {"id","name","enabled","nodes":[{"id","type","x","y","data":{}}],"links":[{"from","fport","to"}]}
Змінні в текстах: {user_text} {user} {time} {date} {weekday} {i} та будь-які власні {ім'я}.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import math
import operator
import os
import random
import re
import subprocess
import sys
import time
import uuid
import webbrowser
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRegion
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGraphicsItem, QGraphicsObject,
                             QGraphicsPathItem, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QLineEdit,
                             QMenu, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget, QFileDialog)

LANGS = ("uk", "en", "ru")
LANG = "uk"
MAX_STEPS = 400


# Зв'язок із програмою для голосових команд: app підставляє свої функції
VOICE_API = {"names": lambda: [], "record": lambda preset="": None}


def set_lang(lang):
    global LANG
    LANG = lang if lang in LANGS else "uk"


def L(t):
    """(uk, en, ru) → рядок у поточній мові."""
    if isinstance(t, str): return t
    return t[LANGS.index(LANG)] if LANG in LANGS else t[0]


# ═════════════════════════════ КАТАЛОГ НОД ═════════════════════════════
def F(key, kind, default, uk, en, ru, choices=None, hint=None):
    return {"key": key, "kind": kind, "default": default, "label": (uk, en, ru), "choices": choices, "hint": hint}


def C(value, uk, en, ru): return (value, (uk, en, ru))


EMOTION_CHOICES = [C(e, e, e, e) for e in (
    "smile", "happy", "joy", "cheerful", "content", "love", "shy", "sheepish", "flirty", "teasing", "playful", "giggle", "laugh",
    "wink", "excited", "amazed", "surprised", "shocked", "curious", "hopeful", "thinking", "focused", "proud", "sassy", "smug",
    "sarcastic", "mischievous", "touched", "grateful", "tender", "cozy", "relieved", "sleepy", "bored", "yearning", "sad", "crying",
    "hurt", "worried", "nervous", "scared", "confused", "dizzy", "oops", "pout", "irritated", "angry", "calm")]
MODE_CHOICES = [C("contains", "містить", "contains", "содержит"), C("equals", "дорівнює", "equals", "равно"),
                C("starts", "починається з", "starts with", "начинается с"), C("ends", "закінчується на", "ends with", "заканчивается на"),
                C("regex", "регулярний вираз", "regex", "регулярное выражение")]
TOUCH_CHOICES = [C("any", "будь-який", "any", "любое"), C("tap", "тап", "tap", "тап"), C("eye", "по оку", "on the eye", "по глазу"),
                 C("pet", "гладять", "petting", "гладят"), C("tickle", "лоскочуть", "tickle", "щекочут"),
                 C("overpoke", "задовбали тикати", "too many pokes", "заколебали тыкать"), C("dizzy", "голова кружиться", "dizzy", "кружится голова")]
MOODS = [C(m, m, m, m) for m in ("sad", "angry", "irritated", "happy", "joy", "shy", "love", "scared", "curious", "playful")]
OPS = [C("=", "=", "=", "="), C("!=", "≠", "≠", "≠"), C(">", ">", ">", ">"), C("<", "<", "<", "<"), C(">=", "≥", "≥", "≥"),
       C("<=", "≤", "≤", "≤"), C("contains", "містить", "contains", "содержит"), C("empty", "порожня", "is empty", "пустая")]
WEEK = [C("any", "будь-який", "any", "любой"), C("weekdays", "будні", "weekdays", "будни"), C("weekend", "вихідні", "weekend", "выходные"),
        C("0", "понеділок", "Monday", "понедельник"), C("1", "вівторок", "Tuesday", "вторник"), C("2", "середа", "Wednesday", "среда"),
        C("3", "четвер", "Thursday", "четверг"), C("4", "п'ятниця", "Friday", "пятница"), C("5", "субота", "Saturday", "суббота"),
        C("6", "неділя", "Sunday", "воскресенье")]
TEXT_OPS = [C("upper", "ВЕЛИКІ літери", "UPPERCASE", "ЗАГЛАВНЫЕ"), C("lower", "малі літери", "lowercase", "строчные"),
            C("trim", "обрізати пробіли", "trim spaces", "обрезать пробелы"), C("replace", "замінити", "replace", "заменить"),
            C("length", "довжина", "length", "длина"), C("first", "перше слово", "first word", "первое слово"),
            C("last", "останнє слово", "last word", "последнее слово")]

OUT = ("▶", "▶", "▶")
YES_NO = [("yes", ("так", "yes", "да")), ("no", ("ні", "no", "нет"))]

PLUGIN_RUN = {}      # "pl:<плагін>:<нода>" -> run(ctx, data) -> dict


def _loc3(v, fallback=""):
    if isinstance(v, dict):
        base = v.get("uk") or v.get("en") or v.get("ru") or fallback
        return (v.get("uk") or base, v.get("en") or base, v.get("ru") or base)
    return (str(v or fallback),) * 3


def register_plugin_node(key, d, run):
    """Нода, яку додав плагін (api.add_node). Береться з тієї ж палітри, що й вбудовані."""
    fields = []
    for f_ in d.get("fields", []):
        ch = f_.get("choices")
        if ch: ch = [(c if isinstance(c, str) else c[0], _loc3(c if isinstance(c, str) else c[1])) for c in ch]
        fields.append(F(f_["key"], f_.get("kind", "text"), f_.get("default", ""), *_loc3(f_.get("label"), f_["key"]), ch, None))
    NODES["pl:" + key] = dict(cat=d.get("category", "action"), title=_loc3(d.get("title"), key), fields=fields)
    PLUGIN_RUN["pl:" + key] = run


def unregister_plugin_node(key):
    NODES.pop("pl:" + key, None); PLUGIN_RUN.pop("pl:" + key, None)


# type: dict(cat, title, color, inputs(bool), outputs[(port, label)], fields[])
NODES = {
    # ── ТРИГЕРИ
    "t_message": dict(cat="trigger", title=("Користувач написав", "User writes", "Пользователь пишет"), inputs=False,
        fields=[F("mode", "choice", "contains", "Умова", "Condition", "Условие", MODE_CHOICES),
                F("text", "text", "привіт|hello", "Текст (варіанти через |)", "Text (variants separated by |)", "Текст (варианты через |)"),
                F("fallback", "bool", False, "Відповідь за замовчуванням (коли нічого не підійшло)", "Default reply (when nothing else matched)", "Ответ по умолчанию (если ничего не подошло)")]),
    "t_start": dict(cat="trigger", title=("Лура запустилась", "Lura starts", "Лура запустилась"), inputs=False, fields=[]),
    "t_touch": dict(cat="trigger", title=("Дотик до Лури", "Lura is touched", "Прикосновение к Луре"), inputs=False,
        fields=[F("kind", "choice", "any", "Який дотик", "Which touch", "Какое касание", TOUCH_CHOICES)]),
    "t_mood": dict(cat="trigger", title=("Настрій користувача", "User's mood", "Настроение пользователя"), inputs=False,
        fields=[F("mood", "choice", "sad", "Коли в повідомленні відчувається", "When the message feels", "Когда в сообщении чувствуется", MOODS)]),
    "t_idle": dict(cat="trigger", title=("Давно тиша", "Long silence", "Давно тишина"), inputs=False,
        fields=[F("minutes", "number", 30, "Хвилин без дій користувача", "Minutes without user activity", "Минут без действий пользователя")]),
    "t_timer": dict(cat="trigger", title=("Кожні N хвилин", "Every N minutes", "Каждые N минут"), inputs=False,
        fields=[F("minutes", "number", 60, "Інтервал, хвилин", "Interval, minutes", "Интервал, минут")]),
    "t_time": dict(cat="trigger", title=("У вказаний час", "At a given time", "В указанное время"), inputs=False,
        fields=[F("time", "text", "09:00", "Час (ГГ:ХХ)", "Time (HH:MM)", "Время (ЧЧ:ММ)")]),
    # ── ГОЛОС І ЗВУК
    "t_voice": dict(cat="trigger", title=("Голосова команда", "Voice command", "Голосовая команда"), inputs=False, fields=[
        F("mode", "choice", "contains", "Умова", "Condition", "Условие", MODE_CHOICES),
        F("text", "voicecmd", "", "Команда (як записана; варіанти через |)", "Command (as recorded; variants separated by |)", "Команда (как записана; варианты через |)",
          hint=("Натисни «Записати команди», промов слово чи фразу кілька разів. Поки в шаблоні є ця нода, Лура слухає мікрофон.",
                "Press “Record commands” and say the word or phrase a few times. While this node exists, Lura listens to the microphone.",
                "Нажми «Записать команды», произнеси слово или фразу несколько раз. Пока в шаблоне есть эта нода, Лура слушает микрофон."))]),
    "voice_listen": dict(cat="action", title=("Слухати команди: вкл/викл", "Listen for commands: on/off", "Слушать команды: вкл/выкл"), fields=[
        F("op", "choice", "off", "Дія", "Action", "Действие", [C("on", "слухати", "listen", "слушать"), C("off", "не слухати", "stop listening", "не слушать")])]),
    "speak_tts": dict(cat="action", title=("Озвучити голосом", "Speak with voice", "Озвучить голосом"), fields=[
        F("text", "multiline", "Привіт, {user}!", "Що скаже Лура", "What Lura says", "Что скажет Лура", hint=("Кожен рядок — окремий варіант (обирається випадково). Говорить голосом Лури (Fish Audio, потрібен ключ у налаштуваннях).", "Each line is a variant (random). Spoken in Lura's voice (Fish Audio, key needed in settings).", "Каждая строка — отдельный вариант (случайный). Говорит голосом Луры (Fish Audio, нужен ключ в настройках).")),
        F("chat", "bool", False, "Показати текст і в чаті", "Also show the text in chat", "Показать текст и в чате")]),
    "calc": dict(cat="action", title=("Порахувати", "Calculate", "Посчитать"), fields=[
        F("expr", "text", "{user_text}", "Вираз (змінні {…} підставляються)", "Expression ({…} variables are substituted)", "Выражение (переменные {…} подставляются)",
          hint=("Точний калькулятор: 15% від 2400, 2^100, factor(600851475143), solve(x**2-4, x)…", "Exact calculator: 15% of 2400, 2^100, factor(600851475143), solve(x**2-4, x)…", "Точный калькулятор: 15% от 2400, 2^100, factor(600851475143), solve(x**2-4, x)…")),
        F("var", "text", "result", "Зберегти результат у змінну", "Store the result in variable", "Сохранить результат в переменную"),
        F("say", "bool", True, "Сказати результат у чаті", "Say the result in chat", "Сказать результат в чате")]),
    "laugh": dict(cat="action", title=("Засміятися", "Laugh", "Засмеяться"), fields=[
        F("kind", "choice", "laugh", "Як сміється", "How", "Как смеётся", [C("laugh", "ха-ха-ха", "ha ha ha", "ха-ха-ха"), C("giggle", "хі-хі", "giggle", "хи-хи"), C("belly", "до сліз", "till tears", "до слёз")]),
        F("voice", "bool", True, "Сміятися голосом (потрібне озвучення)", "Laugh out loud (voice-over needed)", "Смеяться голосом (нужна озвучка)")]),
    "play_audio": dict(cat="action", title=("Свій звук (озвучка від користувача)", "Own sound (user's voice-over)", "Свой звук (озвучка пользователя)"), fields=[
        F("path", "file", "", "Аудіофайл (wav / mp3 / ogg)", "Audio file (wav / mp3 / ogg)", "Аудиофайл (wav / mp3 / ogg)"),
        F("volume", "number", 100, "Гучність, %", "Volume, %", "Громкость, %"),
        F("text", "text", "", "Текст у чат (необов'язково)", "Chat text (optional)", "Текст в чат (необязательно)")]),
    "music": dict(cat="action", title=("Музика", "Music", "Музыка"), fields=[
        F("op", "choice", "play", "Дія", "Action", "Действие", [
            C("play", "увімкнути (за назвою)", "play (by name)", "включить (по названию)"), C("pause", "пауза", "pause", "пауза"),
            C("toggle", "грати / пауза", "play / pause", "играть / пауза"), C("next", "наступний трек", "next track", "следующий трек"),
            C("prev", "попередній трек", "previous track", "предыдущий трек"), C("stop", "зупинити", "stop", "остановить"),
            C("volume", "гучність", "volume", "громкость"), C("add", "додати файл у плейлист", "add file to playlist", "добавить файл в плейлист"),
            C("open", "відкрити плеєр", "open player", "открыть плеер"),
            C("sys_toggle", "зовнішній плеєр: грати / пауза", "external player: play / pause", "внешний плеер: играть / пауза"),
            C("sys_next", "зовнішній плеєр: наступний", "external player: next", "внешний плеер: следующий"),
            C("sys_prev", "зовнішній плеєр: попередній", "external player: previous", "внешний плеер: предыдущий"),
            C("stream", "стрімінг: знайти й відкрити (YouTube Music)", "streaming: search and open (YouTube Music)", "стриминг: найти и открыть (YouTube Music)")]),
        F("query", "text", "", "Назва треку / шлях до файлу / гучність 0–100", "Track name / file path / volume 0–100", "Название трека / путь к файлу / громкость 0–100",
          hint=("«Стрімінг»: назва пісні; можна з сервісом: «spotify: queen». Порожньо для «увімкнути» = поточний трек. Змінні: {user_text}", "“Streaming”: a song name, optionally with a service: “spotify: queen”. Empty for “play” = current track. Variables: {user_text}", "«Стриминг»: название песни; можно с сервисом: «spotify: queen». Пусто для «включить» = текущий трек. Переменные: {user_text}"))]),
    # ── ДІЇ
    "say": dict(cat="action", title=("Сказати", "Say", "Сказать"), fields=[
        F("text", "multiline", "Привіт, {user}!", "Текст", "Text", "Текст", hint=("Кожен рядок — окремий варіант (обирається випадково). Змінні: {user_text} {user} {time}", "Each line is a variant (picked randomly). Variables: {user_text} {user} {time}", "Каждая строка — отдельный вариант (случайный). Переменные: {user_text} {user} {time}")),
        F("random", "bool", True, "Обирати випадковий рядок", "Pick a random line", "Выбирать случайную строку"),
        F("voice", "bool", True, "Озвучити голосом (якщо озвучення увімкнено в налаштуваннях)", "Speak aloud (if voice-over is on in settings)", "Озвучить голосом (если озвучка включена в настройках)")]),
    "speak": dict(cat="action", title=("Говорити (без чату)", "Speak (no chat)", "Говорить (без чата)"), fields=[
        F("text", "text", "Мррр", "Що вимовити мордашкою", "What the face mouths", "Что произнести мордашкой")]),
    "emotion": dict(cat="action", title=("Емоція", "Emotion", "Эмоция"), fields=[
        F("name", "choice", "happy", "Емоція", "Emotion", "Эмоция", EMOTION_CHOICES),
        F("seconds", "number", 4, "Скільки секунд (0 — лишити)", "For how many seconds (0 — keep)", "Сколько секунд (0 — оставить)")]),
    "notify": dict(cat="action", title=("Спливаюче повідомлення", "Pop-up message", "Всплывающее сообщение"), fields=[
        F("text", "text", "{user_text}", "Текст", "Text", "Текст")]),
    "open_url": dict(cat="action", title=("Відкрити сайт", "Open website", "Открыть сайт"), fields=[
        F("url", "text", "https://", "Адреса", "URL", "Адрес")]),
    "open_path": dict(cat="action", title=("Відкрити файл / програму / папку", "Open file / app / folder", "Открыть файл / программу / папку"), fields=[
        F("path", "text", "", "Шлях", "Path", "Путь")]),
    "run_cmd": dict(cat="action", title=("Виконати команду", "Run command", "Выполнить команду"), fields=[
        F("cmd", "text", "", "Команда", "Command", "Команда"),
        F("var", "text", "", "Зберегти вивід у змінну (необов'язково)", "Save output to variable (optional)", "Сохранить вывод в переменную (необязательно)")]),
    "copy": dict(cat="action", title=("Скопіювати в буфер", "Copy to clipboard", "Скопировать в буфер"), fields=[
        F("text", "text", "{user_text}", "Текст", "Text", "Текст")]),
    "window": dict(cat="action", title=("Вікно Лури", "Lura window", "Окно Луры"), fields=[
        F("op", "choice", "expand", "Дія", "Action", "Действие", [C("expand", "розгорнути", "expand", "развернуть"), C("collapse", "згорнути в кружечок", "collapse to orb", "свернуть в кружок")])]),
    "beep": dict(cat="action", title=("Звук", "Beep", "Звук"), fields=[]),
    "wait": dict(cat="action", title=("Чекати", "Wait", "Ждать"), fields=[
        F("amount", "number", 2, "Скільки", "How much", "Сколько"),
        F("unit", "choice", "s", "Одиниця", "Unit", "Единица", [C("s", "секунд", "seconds", "секунд"), C("m", "хвилин", "minutes", "минут")])]),
    "stop": dict(cat="action", title=("Зупинити", "Stop", "Остановить"), outputs=[], fields=[]),
    "choice": dict(cat="action", title=("Кнопки в чаті", "Chat buttons", "Кнопки в чате"),
        outputs=[("b1", ("Кнопка 1", "Button 1", "Кнопка 1")), ("b2", ("Кнопка 2", "Button 2", "Кнопка 2")), ("b3", ("Кнопка 3", "Button 3", "Кнопка 3"))], fields=[
        F("text", "text", "Що робимо далі?", "Питання в чаті", "Question in chat", "Вопрос в чате"),
        F("b1", "text", "Так", "Кнопка 1", "Button 1", "Кнопка 1"), F("b2", "text", "Ні", "Кнопка 2", "Button 2", "Кнопка 2"),
        F("b3", "text", "", "Кнопка 3 (порожньо — немає)", "Button 3 (empty — none)", "Кнопка 3 (пусто — нет)",
          hint=("Лура покаже питання з кнопками в чаті; потік іде далі тим виходом, на яку кнопку ти натиснеш.", "Lura shows a question with buttons in the chat; the flow continues from the output of the button you press.", "Лура покажет вопрос с кнопками в чате; поток пойдёт дальше тем выходом, на какую кнопку нажмёшь."))]),
    # ── ЛОГІКА
    "if_text": dict(cat="logic", title=("Якщо текст…", "If text…", "Если текст…"), outputs=YES_NO, fields=[
        F("source", "text", "{user_text}", "Що перевіряти", "What to check", "Что проверять"),
        F("mode", "choice", "contains", "Умова", "Condition", "Условие", MODE_CHOICES),
        F("value", "text", "", "Значення (варіанти через |)", "Value (variants separated by |)", "Значение (варианты через |)")]),
    "if_var": dict(cat="logic", title=("Якщо змінна…", "If variable…", "Если переменная…"), outputs=YES_NO, fields=[
        F("name", "text", "", "Змінна", "Variable", "Переменная"), F("op", "choice", "=", "Порівняння", "Comparison", "Сравнение", OPS),
        F("value", "text", "", "Значення", "Value", "Значение")]),
    "chance": dict(cat="logic", title=("Шанс", "Chance", "Шанс"), outputs=YES_NO, fields=[
        F("percent", "number", 50, "Відсотків", "Percent", "Процентов")]),
    "random": dict(cat="logic", title=("Випадковий вибір", "Random choice", "Случайный выбор"),
        outputs=[("a", ("A", "A", "A")), ("b", ("B", "B", "B")), ("c", ("C", "C", "C"))], fields=[]),
    "between": dict(cat="logic", title=("Якщо час між", "If time between", "Если время между"), outputs=YES_NO, fields=[
        F("from", "text", "22:00", "З", "From", "С"), F("to", "text", "07:00", "До", "To", "До")]),
    "weekday": dict(cat="logic", title=("Якщо день тижня", "If weekday", "Если день недели"), outputs=YES_NO, fields=[
        F("day", "choice", "weekdays", "День", "Day", "День", WEEK)]),
    "cooldown": dict(cat="logic", title=("Не частіше ніж…", "No more often than…", "Не чаще чем…"), outputs=YES_NO, fields=[
        F("minutes", "number", 5, "Хвилин між спрацюваннями", "Minutes between runs", "Минут между срабатываниями")]),
    "loop": dict(cat="logic", title=("Повторити N разів", "Repeat N times", "Повторить N раз"),
        outputs=[("body", ("тіло", "body", "тело")), ("done", ("далі", "then", "дальше"))], fields=[
        F("count", "number", 3, "Скільки разів", "How many times", "Сколько раз")]),
    # ── ДАНІ
    "set_var": dict(cat="data", title=("Змінна = значення", "Variable = value", "Переменная = значение"), fields=[
        F("name", "text", "лічильник", "Ім'я змінної", "Variable name", "Имя переменной"), F("value", "text", "", "Значення", "Value", "Значение"),
        F("persist", "bool", False, "Пам'ятати назавжди (між запусками)", "Remember forever (between launches)", "Помнить всегда (между запусками)")]),
    "add_var": dict(cat="data", title=("Змінна += число", "Variable += number", "Переменная += число"), fields=[
        F("name", "text", "лічильник", "Ім'я змінної", "Variable name", "Имя переменной"), F("amount", "number", 1, "Додати", "Add", "Добавить"),
        F("persist", "bool", False, "Пам'ятати назавжди", "Remember forever", "Помнить всегда")]),
    "math": dict(cat="data", title=("Обчислити", "Calculate", "Вычислить"), fields=[
        F("expr", "text", "{лічильник} * 2 + 1", "Вираз", "Expression", "Выражение"), F("name", "text", "результат", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "text_op": dict(cat="data", title=("Текст: перетворити", "Text: transform", "Текст: преобразовать"), fields=[
        F("source", "text", "{user_text}", "Текст", "Text", "Текст"), F("op", "choice", "lower", "Дія", "Operation", "Действие", TEXT_OPS),
        F("arg", "text", "", "Параметр (для «замінити»: що→чим)", "Parameter (for replace: what→with)", "Параметр (для «заменить»: что→чем)"),
        F("name", "text", "текст", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "extract": dict(cat="data", title=("Витягнути з тексту", "Extract from text", "Извлечь из текста"), outputs=YES_NO, fields=[
        F("source", "text", "{user_text}", "Текст", "Text", "Текст"), F("pattern", "text", r"(\d+)", "Регулярний вираз (перша група)", "Regex (first group)", "Регулярное выражение (первая группа)"),
        F("name", "text", "число", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "read_file": dict(cat="data", title=("Прочитати файл", "Read file", "Прочитать файл"), outputs=YES_NO, fields=[
        F("path", "text", "", "Шлях", "Path", "Путь"), F("name", "text", "вміст", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "write_file": dict(cat="data", title=("Записати у файл", "Write to file", "Записать в файл"), fields=[
        F("path", "text", "", "Шлях", "Path", "Путь"), F("text", "multiline", "{user_text}", "Текст", "Text", "Текст"),
        F("append", "bool", True, "Дописати в кінець", "Append", "Дописать в конец")]),
    "http_get": dict(cat="data", title=("Запит до сайту (GET)", "Web request (GET)", "Запрос к сайту (GET)"), outputs=YES_NO, fields=[
        F("url", "text", "https://", "Адреса", "URL", "Адрес"), F("name", "text", "відповідь", "Зберегти текст у змінну", "Save text to variable", "Сохранить текст в переменную")]),
    "json_get": dict(cat="data", title=("Достати з JSON", "Get from JSON", "Достать из JSON"), outputs=YES_NO, fields=[
        F("source", "text", "{відповідь}", "JSON-текст", "JSON text", "JSON-текст"), F("path", "text", "data.0.name", "Шлях (через крапку)", "Path (dotted)", "Путь (через точку)"),
        F("name", "text", "поле", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    # ── додаткові тригери
    "t_clipboard": dict(cat="trigger", title=("Скопійовано текст", "Text copied", "Скопирован текст"), inputs=False, fields=[
        F("value", "text", "", "Містить (необов'язково, варіанти через |)", "Contains (optional, variants separated by |)", "Содержит (необязательно, варианты через |)")]),
    "t_file": dict(cat="trigger", title=("Файл змінився", "File changed", "Файл изменился"), inputs=False, fields=[
        F("path", "text", "", "Шлях до файлу", "File path", "Путь к файлу")]),
    # ── додаткові дії
    "ask_yesno": dict(cat="action", title=("Спитати «так / ні»", "Ask yes / no", "Спросить «да / нет»"), outputs=YES_NO, fields=[
        F("text", "text", "Продовжуємо?", "Питання", "Question", "Вопрос")]),
    "ask_input": dict(cat="action", title=("Спитати текст", "Ask for text", "Спросить текст"), outputs=YES_NO, fields=[
        F("text", "text", "Як тебе звати?", "Питання", "Question", "Вопрос"), F("name", "text", "відповідь", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "fill_input": dict(cat="action", title=("Вписати в поле вводу", "Fill the input box", "Вписать в поле ввода"), fields=[
        F("text", "text", "{user_text}", "Текст", "Text", "Текст")]),
    "new_chat": dict(cat="action", title=("Новий чат", "New chat", "Новый чат"), fields=[]),
    "ping": dict(cat="action", title=("Звук сповіщення", "Notification sound", "Звук уведомления"), fields=[]),
    "set_base": dict(cat="action", title=("Базова емоція", "Base emotion", "Базовая эмоция"), fields=[
        F("name", "choice", "smile", "Яка емоція за замовчуванням", "Default emotion", "Какая эмоция по умолчанию", EMOTION_CHOICES)]),
    "random_emotion": dict(cat="action", title=("Випадкова емоція", "Random emotion", "Случайная эмоция"), fields=[
        F("names", "text", "happy,giggle,wink,playful", "Список через кому", "Comma-separated list", "Список через запятую"),
        F("seconds", "number", 4, "Скільки секунд", "For how many seconds", "Сколько секунд")]),
    "look": dict(cat="action", title=("Подивитись убік", "Look aside", "Посмотреть в сторону"), fields=[
        F("x", "number", 1, "Вбік (-1 ліворуч … 1 праворуч)", "Sideways (-1 left … 1 right)", "В сторону (-1 влево … 1 вправо)"),
        F("y", "number", 0, "Вгору/вниз (-1 … 1)", "Up/down (-1 … 1)", "Вверх/вниз (-1 … 1)")]),
    # ── додаткова логіка
    "switch": dict(cat="logic", title=("Вибір за значенням", "Switch by value", "Выбор по значению"),
        outputs=[("c1", ("1", "1", "1")), ("c2", ("2", "2", "2")), ("c3", ("3", "3", "3")), ("else", ("інакше", "else", "иначе"))], fields=[
        F("source", "text", "{user_text}", "Що порівнювати", "What to compare", "Что сравнивать"),
        F("v1", "text", "", "Значення 1", "Value 1", "Значение 1"), F("v2", "text", "", "Значення 2", "Value 2", "Значение 2"), F("v3", "text", "", "Значення 3", "Value 3", "Значение 3")]),
    # ── додаткові дані
    "random_number": dict(cat="data", title=("Випадкове число", "Random number", "Случайное число"), fields=[
        F("min", "number", 1, "Від", "From", "От"), F("max", "number", 10, "До", "To", "До"), F("name", "text", "число", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "split_text": dict(cat="data", title=("Розбити текст", "Split text", "Разбить текст"), fields=[
        F("source", "text", "{user_text}", "Текст", "Text", "Текст"), F("sep", "text", " ", "Роздільник", "Separator", "Разделитель"),
        F("index", "number", 1, "Яка частина (1, 2, 3… ; 0 — остання)", "Which part (1, 2, 3… ; 0 — last)", "Какая часть (1, 2, 3… ; 0 — последняя)"),
        F("name", "text", "частина", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "pick_line": dict(cat="data", title=("Випадковий рядок із файлу", "Random line from file", "Случайная строка из файла"), outputs=YES_NO, fields=[
        F("path", "text", "", "Шлях до .txt", "Path to .txt", "Путь к .txt"), F("name", "text", "рядок", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "list_dir": dict(cat="data", title=("Список файлів папки", "List folder files", "Список файлов папки"), outputs=YES_NO, fields=[
        F("path", "text", "~", "Папка", "Folder", "Папка"), F("name", "text", "файли", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "date_fmt": dict(cat="data", title=("Дата й час", "Date & time", "Дата и время"), fields=[
        F("fmt", "text", "%d.%m.%Y %H:%M", "Формат (strftime)", "Format (strftime)", "Формат (strftime)"), F("days", "number", 0, "Зсув у днях (+/−)", "Offset in days (+/−)", "Сдвиг в днях (+/−)"),
        F("name", "text", "дата", "Зберегти в змінну", "Save to variable", "Сохранить в переменную")]),
    "system_info": dict(cat="data", title=("Інформація про ПК", "System info", "Информация о ПК"), fields=[]),
}
CATS = [("trigger", ("Тригери (коли)", "Triggers (when)", "Триггеры (когда)"), "#ef8fb0"),
        ("action", ("Дії (що зробити)", "Actions (do)", "Действия (что сделать)"), "#7fb2f0"),
        ("logic", ("Логіка", "Logic", "Логика"), "#f0b872"),
        ("data", ("Дані та змінні", "Data & variables", "Данные и переменные"), "#7fc9a0")]
CAT_COLOR = {c: col for c, _t, col in CATS}


def node_def(t): return NODES.get(t) or NODES["say"]
def node_outputs(t):
    d = node_def(t); return d["outputs"] if "outputs" in d else [("out", OUT)]
def default_data(t): return {f["key"]: f["default"] for f in node_def(t)["fields"]}
def new_id(): return uuid.uuid4().hex[:8]


def example_template(name=None):
    a, b, c, d = new_id(), new_id(), new_id(), new_id()
    return {"id": new_id(), "name": name or L(("Новий шаблон", "New template", "Новый шаблон")), "enabled": True, "nodes": [
        {"id": a, "type": "t_message", "x": 20, "y": 20, "data": dict(default_data("t_message"), text="привіт|hello|хай")},
        {"id": b, "type": "emotion", "x": 270, "y": 10, "data": dict(default_data("emotion"), name="happy")},
        {"id": c, "type": "say", "x": 520, "y": 20, "data": dict(default_data("say"), text="Привіт, {user}! 😊\nО, хтось прийшов! 💫\nРада тебе бачити!")}],
        "links": [{"from": a, "fport": "out", "to": b}, {"from": b, "fport": "out", "to": c}]}


# ═════════════════════════════ ДВИГУН ═════════════════════════════
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def safe_eval(expr):
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)): return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
            r = ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(r) > 12: raise ValueError("pow")
            return _BIN[type(n.op)](ev(n.left), r)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)): return -ev(n.operand) if isinstance(n.op, ast.USub) else ev(n.operand)
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("min", "max", "abs", "round"):
            return {"min": min, "max": max, "abs": abs, "round": round}[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("bad expression")
    return ev(ast.parse(str(expr).strip(), mode="eval").body)


def to_num(v, default=0.0):
    try: return float(str(v).replace(",", ".").strip())
    except Exception: return default


def num_text(x):
    return str(int(x)) if float(x) == int(x) else f"{x:.6g}"


class TemplateRunner:
    """Зберігає шаблони й виконує їх. `app` — вікно Лури (потрібні: templ_say, set_face_emotion, ...)."""

    def __init__(self, app, path):
        self.app, self.path = app, Path(path)
        self.templates, self.vars = [], {}
        self.cool, self.fired, self.timers = {}, {}, {}
        self.started = time.time(); self.running = 0; self.voice_off = False
        self.load()
        self.timer = QTimer(); self.timer.timeout.connect(self.tick); self.timer.start(1000)

    # ── зберігання
    def load(self):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            self.templates = [t for t in d.get("templates", []) if isinstance(t, dict) and t.get("id")]
            self.vars = d.get("vars", {}) if isinstance(d.get("vars"), dict) else {}
        except Exception:
            self.templates, self.vars = [], {}

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"templates": self.templates, "vars": self.vars}, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception: pass

    def get(self, tid): return next((t for t in self.templates if t["id"] == tid), None)

    def upsert(self, tpl):
        for i, t in enumerate(self.templates):
            if t["id"] == tpl["id"]: self.templates[i] = tpl; break
        else: self.templates.append(tpl)
        self.save()

    def remove(self, tid):
        self.templates = [t for t in self.templates if t["id"] != tid]; self.save()

    # ── контекст і підстановка
    def context(self, **extra):
        now = dt.datetime.now()
        ctx = dict(self.vars)
        ctx.update(user=os.environ.get("USERNAME") or os.environ.get("USER") or "", time=now.strftime("%H:%M"),
                   date=now.strftime("%d.%m.%Y"), weekday=str(now.weekday()), user_text="")
        ctx.update(extra); return ctx

    @staticmethod
    def fmt(s, ctx):
        return re.sub(r"\{([^{}\s]+)\}", lambda m: str(ctx.get(m.group(1), "")), str(s or ""))

    # ── пошук тригерів
    @staticmethod
    def match_text(mode, value, text):
        text = str(text or "").strip().lower(); parts = [p.strip().lower() for p in re.split(r"\|", str(value or "")) if p.strip()]
        if mode == "regex":
            try: return bool(re.search(str(value or ""), text, re.I))
            except re.error: return False
        if not parts: return mode == "contains" and False
        fn = {"contains": lambda p: p in text, "equals": lambda p: text == p, "starts": text.startswith, "ends": text.endswith}.get(mode, lambda p: p in text)
        return any(fn(p) for p in parts)

    def triggers(self, ttype):
        for tpl in self.templates:
            if not tpl.get("enabled", True): continue
            for n in tpl["nodes"]:
                if n["type"] == ttype: yield tpl, n

    def handle_message(self, text, detect_mood=None):
        """True — якщо хоч один шаблон відреагував."""
        ctx = self.context(user_text=text); hits, fallback = [], []
        mood = detect_mood(text) if detect_mood else None
        for tpl, n in self.triggers("t_message"):
            d = n.get("data", {})
            if d.get("fallback"): fallback.append((tpl, n)); continue
            if self.match_text(d.get("mode", "contains"), d.get("text", ""), text): hits.append((tpl, n))
        for tpl, n in self.triggers("t_mood"):
            if mood and n.get("data", {}).get("mood") == mood: hits.append((tpl, n))
        for tpl, n in (hits or fallback): self.run_from(tpl, n["id"], dict(ctx))
        return bool(hits or fallback)

    def want_voice(self):
        """Чи треба слухати мікрофон: є увімкнений шаблон із нодою «Голосова команда»."""
        if self.voice_off or not getattr(self.app, "templates_mode", lambda: True)(): return False
        return any(True for _ in self.triggers("t_voice"))

    def handle_voice(self, text):
        """Фраза з мікрофона: спершу «Голосова команда», далі звичайні тригери-повідомлення (без відповіді за замовчуванням)."""
        ctx = self.context(user_text=text, voice_cmd=text)
        hits = [(tpl, n) for tpl, n in self.triggers("t_voice") if self.match_text(n.get("data", {}).get("mode", "contains"), n.get("data", {}).get("text", ""), text)]
        if not hits:
            hits = [(tpl, n) for tpl, n in self.triggers("t_message")
                    if not n.get("data", {}).get("fallback") and self.match_text(n.get("data", {}).get("mode", "contains"), n.get("data", {}).get("text", ""), text)]
        for tpl, n in hits: self.run_from(tpl, n["id"], dict(ctx))
        return bool(hits)

    def handle_event(self, kind, payload=""):
        ok = False
        if kind == "touch":
            for tpl, n in self.triggers("t_touch"):
                k = n.get("data", {}).get("kind", "any")
                if k == "any" or k == payload: self.run_from(tpl, n["id"], self.context(touch=payload)); ok = True
        elif kind == "start":
            for tpl, n in self.triggers("t_start"): self.run_from(tpl, n["id"], self.context()); ok = True
        return ok

    def tick(self):
        try: self.app.templ_voice_sync(self.want_voice())          # мікрофон вмикаємо лише коли є голосова нода
        except Exception: pass
        if not self.templates or not getattr(self.app, "templates_mode", lambda: True)(): return      # без шаблонів / не в режимі «Шаблони» — нічого не робимо
        try:
            now = time.time(); hm = dt.datetime.now().strftime("%H:%M"); today = dt.date.today().isoformat()
            last_touch = float(getattr(self.app, "last_touch", now) or now)
            for tpl, n in list(self.triggers("t_time")):
                key = (tpl["id"], n["id"])
                if str(n["data"].get("time", "")).strip() == hm and self.fired.get(key) != today + hm:
                    self.fired[key] = today + hm; self.run_from(tpl, n["id"], self.context())
            for tpl, n in list(self.triggers("t_timer")):
                key = (tpl["id"], n["id"]); every = max(.1, to_num(n["data"].get("minutes"), 60)) * 60
                due = self.timers.setdefault(key, self.started + every)
                if now >= due: self.timers[key] = now + every; self.run_from(tpl, n["id"], self.context())
            for tpl, n in list(self.triggers("t_file")):
                key = (tpl["id"], n["id"], "f"); fp = Path(os.path.expanduser(str(n["data"].get("path", "")).strip().strip('"')))
                mt = fp.stat().st_mtime if fp.is_file() else None
                if key in self.fired and mt is not None and mt != self.fired[key]: self.fired[key] = mt; self.run_from(tpl, n["id"], self.context(file=str(fp)))
                else: self.fired[key] = mt
            trig = list(self.triggers("t_clipboard"))
            if trig:
                from PyQt6.QtWidgets import QApplication
                clip = QApplication.clipboard().text() or ""
                if clip and clip != getattr(self, "_clip", None):
                    first = getattr(self, "_clip", None) is None; self._clip = clip
                    if not first:
                        for tpl, n in trig:
                            if not str(n["data"].get("value", "")).strip() or self.match_text("contains", n["data"].get("value"), clip): self.run_from(tpl, n["id"], self.context(clip=clip, user_text=clip))
                elif getattr(self, "_clip", None) is None: self._clip = clip
            for tpl, n in list(self.triggers("t_idle")):
                key = (tpl["id"], n["id"]); need = max(.1, to_num(n["data"].get("minutes"), 30)) * 60
                if now - last_touch >= need and self.fired.get(key) != last_touch:
                    self.fired[key] = last_touch; self.run_from(tpl, n["id"], self.context())
        except Exception: pass

    # ── виконання графа
    def run_from(self, tpl, node_id, ctx, steps=None):
        steps = steps if steps is not None else [0]
        nodes = {n["id"]: n for n in tpl["nodes"]}
        while node_id in nodes:
            steps[0] += 1
            if steps[0] > MAX_STEPS: return
            node = nodes[node_id]
            try: ports, delay = self.exec_node(tpl, node, ctx, steps)
            except Exception as ex:
                self.app_say_error(L(("Помилка в ноді «{n}»: {e}", "Error in node “{n}”: {e}", "Ошибка в ноде «{n}»: {e}")).replace("{n}", L(node_def(node["type"])["title"])).replace("{e}", str(ex))); return
            targets = [l["to"] for l in tpl["links"] if l["from"] == node_id and l.get("fport", "out") in ports]
            if not targets: return
            if delay:
                for t in targets: QTimer.singleShot(int(delay), lambda t=t: self.run_from(tpl, t, ctx, steps))
                return
            for t in targets[1:]: self.run_from(tpl, t, ctx, steps)
            node_id = targets[0]

    def app_say_error(self, msg):
        try: self.app.templ_say("⚠ " + msg)
        except Exception: pass

    def exec_node(self, tpl, node, ctx, steps):
        t, d, f = node["type"], node.get("data", {}), self.fmt
        a = self.app
        if t.startswith("t_"): return ["out"], 0
        if t in PLUGIN_RUN:                                  # нода з плагіна
            data = {k: (f(v, ctx) if isinstance(v, str) else v) for k, v in d.items()}
            res = PLUGIN_RUN[t](ctx, data)
            if isinstance(res, dict): ctx.update(res)
            return ["out"], 0
        if t == "choice":                                    # питання з кнопками: далі йдемо після натискання, а не відразу
            labels, ports = [], []
            for i, k in enumerate(("b1", "b2", "b3")):
                v = f(str(d.get(k, "")), ctx).strip()
                if v: labels.append(v); ports.append(f"b{i + 1}")
            if not labels: return [], 0
            def pick(i, tpl=tpl, nid=node["id"], ctx=ctx, ports=ports):
                for l in tpl["links"]:
                    if l["from"] == nid and l.get("fport", "out") == ports[i]: self.run_from(tpl, l["to"], ctx)
            a.ask_choice(f(str(d.get("text", "")), ctx), labels, pick); return [], 0
        if t == "say":
            lines = [x for x in str(d.get("text", "")).split("\n") if x.strip()] or [""]
            a.templ_say(f(random.choice(lines) if d.get("random", True) else "\n".join(lines), ctx), voice=bool(d.get("voice", True))); return ["out"], 0
        if t == "voice_listen": a.templ_voice_enable(d.get("op") == "on"); return ["out"], 0
        if t == "calc":
            from lura_v3.calculator import safe_calculate
            res = safe_calculate(f(d.get("expr"), ctx)); ctx[str(d.get("var") or "result").strip() or "result"] = res
            if d.get("say", True): a.templ_say(res, voice=False)
            return ["out"], 0
        if t == "laugh": a.templ_laugh(str(d.get("kind", "laugh")), bool(d.get("voice", True))); return ["out"], 0
        if t == "speak_tts":
            lines = [x for x in str(d.get("text", "")).split("\n") if x.strip()] or [""]
            txt = f(random.choice(lines), ctx)
            if d.get("chat"): a.templ_say(txt, voice=False)
            a.templ_speak(txt); return ["out"], 0
        if t == "play_audio":
            if str(d.get("text") or "").strip(): a.templ_say(f(d.get("text"), ctx), voice=False)
            a.templ_play_audio(os.path.expanduser(f(d.get("path"), ctx).strip().strip('"')), to_num(d.get("volume"), 100)); return ["out"], 0
        if t == "music": a.templ_music(str(d.get("op", "play")), f(d.get("query"), ctx).strip()); return ["out"], 0
        if t == "speak": a._fv("window.luraSpeak(%s)" % json.dumps(f(d.get("text"), ctx))); return ["out"], 0
        if t == "emotion": a.set_face_emotion(str(d.get("name", "happy")), to_num(d.get("seconds"), 4)); return ["out"], 0
        if t == "notify": a.toast.pop(f(d.get("text"), ctx), a.geometry()); return ["out"], 0
        if t == "open_url":
            u = f(d.get("url"), ctx).strip()
            if u and not re.match(r"^[a-z]+://", u, re.I): u = "https://" + u
            webbrowser.open(u); return ["out"], 0
        if t == "open_path":
            p = os.path.expanduser(f(d.get("path"), ctx).strip().strip('"'))
            if hasattr(os, "startfile"): os.startfile(p)         # Windows
            else: subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", p])
            return ["out"], 0
        if t == "run_cmd":
            cmd = f(d.get("cmd"), ctx).strip()
            if not cmd: return ["out"], 0
            if not a.templ_confirm(cmd): return ["out"], 0
            var = str(d.get("var") or "").strip()
            if var:
                r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20); ctx[var] = (r.stdout or r.stderr).strip()[:4000]
            else: subprocess.Popen(cmd, shell=True)
            return ["out"], 0
        if t == "copy":
            from PyQt6.QtWidgets import QApplication
            QApplication.clipboard().setText(f(d.get("text"), ctx)); return ["out"], 0
        if t == "window":
            (a.expand if d.get("op") == "expand" else a.collapse)(); return ["out"], 0
        if t == "beep":
            from PyQt6.QtWidgets import QApplication
            QApplication.beep(); return ["out"], 0
        if t == "wait": return ["out"], to_num(d.get("amount"), 1) * (60000 if d.get("unit") == "m" else 1000)
        if t == "stop": return [], 0
        if t == "if_text": return (["yes"] if self.match_text(d.get("mode"), f(d.get("value"), ctx), f(d.get("source"), ctx)) else ["no"]), 0
        if t == "if_var":
            v, w, op = ctx.get(str(d.get("name", "")), ""), f(d.get("value"), ctx), d.get("op", "=")
            if op == "empty": ok = str(v).strip() == ""
            elif op == "contains": ok = w.lower() in str(v).lower()
            elif op in ("=", "!="):
                ok = (to_num(v, None) == to_num(w, None)) if to_num(v, None) is not None and to_num(w, None) is not None else str(v) == w
                ok = ok if op == "=" else not ok
            else:
                x, y = to_num(v), to_num(w); ok = {">": x > y, "<": x < y, ">=": x >= y, "<=": x <= y}[op]
            return (["yes"] if ok else ["no"]), 0
        if t == "chance": return (["yes"] if random.random() * 100 < to_num(d.get("percent"), 50) else ["no"]), 0
        if t == "random":
            outs = [p for p in ("a", "b", "c") if any(l["from"] == node["id"] and l.get("fport") == p for l in tpl["links"])]
            return ([random.choice(outs)] if outs else []), 0
        if t == "between":
            def mins(s):
                m = re.match(r"^\s*(\d{1,2}):(\d{2})", str(s)); return int(m.group(1)) * 60 + int(m.group(2)) if m else 0
            n_ = dt.datetime.now(); cur = n_.hour * 60 + n_.minute; lo, hi = mins(d.get("from")), mins(d.get("to"))
            ok = (lo <= cur < hi) if lo <= hi else (cur >= lo or cur < hi); return (["yes"] if ok else ["no"]), 0
        if t == "weekday":
            w = dt.datetime.now().weekday(); day = str(d.get("day", "any"))
            ok = day == "any" or (day == "weekdays" and w < 5) or (day == "weekend" and w >= 5) or (day.isdigit() and int(day) == w)
            return (["yes"] if ok else ["no"]), 0
        if t == "cooldown":
            key = (tpl["id"], node["id"]); now = time.time()
            if now - self.cool.get(key, 0) >= to_num(d.get("minutes"), 5) * 60: self.cool[key] = now; return ["yes"], 0
            return ["no"], 0
        if t == "loop":
            n = int(clamp_(to_num(d.get("count"), 1), 0, 50))
            body = [l["to"] for l in tpl["links"] if l["from"] == node["id"] and l.get("fport") == "body"]
            for i in range(n):
                ctx["i"] = str(i + 1)
                for b in body: self.run_from(tpl, b, ctx, steps)
            return ["done"], 0
        if t in ("set_var", "add_var"):
            name = str(d.get("name", "")).strip()
            if t == "set_var": val = f(d.get("value"), ctx)
            else: val = num_text(to_num(ctx.get(name), 0) + to_num(d.get("amount"), 1))
            ctx[name] = val
            if d.get("persist"): self.vars[name] = val; self.save()
            return ["out"], 0
        if t == "math":
            ctx[str(d.get("name", "результат"))] = num_text(safe_eval(f(d.get("expr"), ctx))); return ["out"], 0
        if t == "text_op":
            s, op, arg = f(d.get("source"), ctx), d.get("op"), f(d.get("arg"), ctx)
            if op == "upper": r = s.upper()
            elif op == "lower": r = s.lower()
            elif op == "trim": r = s.strip()
            elif op == "replace": x, _, y = arg.partition("→") if "→" in arg else arg.partition("->"); r = s.replace(x.strip(), y.strip())
            elif op == "length": r = str(len(s))
            elif op == "first": r = (s.split() or [""])[0]
            else: r = (s.split() or [""])[-1]
            ctx[str(d.get("name", "текст"))] = r; return ["out"], 0
        if t == "extract":
            m = re.search(f(d.get("pattern"), ctx) if "{" not in str(d.get("pattern")) else str(d.get("pattern")), f(d.get("source"), ctx), re.I)
            if m: ctx[str(d.get("name", "число"))] = m.group(1) if m.groups() else m.group(0)
            return (["yes"] if m else ["no"]), 0
        if t == "read_file":
            p = Path(os.path.expanduser(f(d.get("path"), ctx).strip().strip('"')))
            if not p.is_file(): return ["no"], 0
            ctx[str(d.get("name", "вміст"))] = p.read_text(encoding="utf-8", errors="replace")[:20000]; return ["yes"], 0
        if t == "write_file":
            p = Path(os.path.expanduser(f(d.get("path"), ctx).strip().strip('"'))); p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a" if d.get("append", True) else "w", encoding="utf-8") as fh: fh.write(f(d.get("text"), ctx) + ("\n" if d.get("append", True) else ""))
            return ["out"], 0
        if t == "http_get":
            import requests
            try:
                r = requests.get(f(d.get("url"), ctx), timeout=8, headers={"User-Agent": "Lura"}); ctx[str(d.get("name", "відповідь"))] = r.text[:20000]
                return (["yes"] if r.ok else ["no"]), 0
            except Exception: return ["no"], 0
        if t == "json_get":
            try:
                cur = json.loads(f(d.get("source"), ctx))
                for part in [x for x in str(d.get("path", "")).split(".") if x != ""]:
                    cur = cur[int(part)] if isinstance(cur, list) else cur[part]
                ctx[str(d.get("name", "поле"))] = cur if isinstance(cur, str) else json.dumps(cur, ensure_ascii=False); return ["yes"], 0
            except Exception: return ["no"], 0
        if t == "ask_yesno": return (["yes"] if a.templ_ask(f(d.get("text"), ctx)) else ["no"]), 0
        if t == "ask_input":
            r = a.templ_input(f(d.get("text"), ctx))
            if r is None: return ["no"], 0
            ctx[str(d.get("name", "відповідь"))] = r; return ["yes"], 0
        if t == "fill_input": a.inp.setPlainText(f(d.get("text"), ctx)); return ["out"], 0
        if t == "new_chat": a.new_chat(); return ["out"], 0
        if t == "ping": a.play_ping(); return ["out"], 0
        if t == "set_base": a.templ_base(str(d.get("name", "smile"))); return ["out"], 0
        if t == "random_emotion":
            names = [x.strip() for x in str(d.get("names", "")).split(",") if x.strip()] or ["happy"]
            a.set_face_emotion(random.choice(names), to_num(d.get("seconds"), 4)); return ["out"], 0
        if t == "look": a._fv("window.luraLook(%s,%s,2)" % (to_num(d.get("x")), to_num(d.get("y")))); return ["out"], 0
        if t == "switch":
            src = f(d.get("source"), ctx).strip().lower()
            for i in (1, 2, 3):
                v = f(d.get("v%d" % i), ctx).strip().lower()
                if v and src == v: return ["c%d" % i], 0
            return ["else"], 0
        if t == "random_number":
            lo, hi = int(to_num(d.get("min"), 1)), int(to_num(d.get("max"), 10)); ctx[str(d.get("name", "число"))] = str(random.randint(min(lo, hi), max(lo, hi))); return ["out"], 0
        if t == "split_text":
            parts = f(d.get("source"), ctx).split(f(d.get("sep"), ctx) or " "); i = int(to_num(d.get("index"), 1))
            ctx[str(d.get("name", "частина"))] = (parts[-1] if i == 0 else (parts[i - 1] if 0 < i <= len(parts) else "")).strip(); return ["out"], 0
        if t == "pick_line":
            p = Path(os.path.expanduser(f(d.get("path"), ctx).strip().strip('"')))
            lines = [x.strip() for x in p.read_text(encoding="utf-8", errors="replace").split("\n") if x.strip()] if p.is_file() else []
            if not lines: return ["no"], 0
            ctx[str(d.get("name", "рядок"))] = random.choice(lines); return ["yes"], 0
        if t == "list_dir":
            p = Path(os.path.expanduser(f(d.get("path"), ctx).strip().strip('"') or "~"))
            if not p.is_dir(): return ["no"], 0
            ctx[str(d.get("name", "файли"))] = ", ".join(sorted(x.name for x in p.iterdir())[:60]); return ["yes"], 0
        if t == "date_fmt":
            ctx[str(d.get("name", "дата"))] = (dt.datetime.now() + dt.timedelta(days=to_num(d.get("days"), 0))).strftime(str(d.get("fmt") or "%d.%m.%Y")); return ["out"], 0
        if t == "system_info":
            import platform, shutil
            ctx.update(sys_os=platform.system() + " " + platform.release(), sys_cpu=str(os.cpu_count() or ""), sys_user=ctx.get("user", ""),
                       sys_disk=f"{shutil.disk_usage(Path.home()).free / 2**30:.0f}")
            try:
                import psutil
                ctx["sys_ram"] = f"{psutil.virtual_memory().percent:.0f}"; b = psutil.sensors_battery(); ctx["sys_battery"] = f"{b.percent:.0f}" if b else ""
            except Exception: ctx.setdefault("sys_ram", ""); ctx.setdefault("sys_battery", "")
            return ["out"], 0
        return ["out"], 0


def clamp_(v, lo, hi): return max(lo, min(hi, v))


# ═════════════════════════════ РЕДАКТОР ═════════════════════════════
UI = {
    "name": ("Назва шаблону", "Template name", "Название шаблона"),
    "add": ("+ Нода", "+ Node", "+ Нода"),
    "done": ("Готово", "Done", "Готово"),
    "example": ("Приклад", "Example", "Пример"),
    "del": ("Видалити", "Delete", "Удалить"),
    "props": ("Властивості ноди (виберіть ноду)", "Node properties (select a node)", "Свойства ноды (выберите ноду)"),
    "help": ("Тягни полотно мишею, щоб рухатись. Від ● справа до ● зліва — з'єднати. Права кнопка — додати ноду. Delete — видалити. Колесо — зум. Ctrl+тягнути — рамка виділення.",
             "Drag the canvas to move around. Drag from ● on the right to ● on the left to connect. Right-click adds a node. Delete removes. Wheel zooms. Ctrl+drag selects.",
             "Двигай холст мышью. От ● справа к ● слева — соединить. Правая кнопка — добавить ноду. Delete — удалить. Колесо — зум. Ctrl+тянуть — рамка выделения."),
}
THEME = {"bg": "#2b2030", "panel": "#3a2c42", "fg": "#f6edf5", "fg2": "#c6b3cc", "acc": "#f08ab5", "line": "#8a7494"}


def set_theme(d): THEME.update({k: v for k, v in d.items() if v})


class PortItem(QGraphicsObject):
    R = 7

    def __init__(self, node, name, is_out, label=""):
        super().__init__(node); self.node, self.name, self.is_out, self.label = node, name, is_out, label
        self.setAcceptHoverEvents(True); self.hover = False; self.setZValue(3)

    def boundingRect(self): return QRectF(-self.R - 3, -self.R - 3, 2 * self.R + 6, 2 * self.R + 6)

    def paint(self, p, *_):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = QColor(CAT_COLOR.get(self.node.cat, THEME["fg2"])); r = self.R + (1.5 if self.hover else 0)
        if self.hover: g = QColor(base); g.setAlpha(70); p.setPen(Qt.PenStyle.NoPen); p.setBrush(g); p.drawEllipse(QPointF(0, 0), r + 4, r + 4)
        p.setPen(QPen(QColor(THEME["panel"]), 2.4)); p.setBrush(base); p.drawEllipse(QPointF(0, 0), r - 1, r - 1)

    def hoverEnterEvent(self, e): self.hover = True; self.update()
    def hoverLeaveEvent(self, e): self.hover = False; self.update()
    def scene_pos(self): return self.mapToScene(QPointF(0, 0))


class LinkItem(QGraphicsPathItem):
    def __init__(self, src, dst=None):
        super().__init__(); self.src, self.dst = src, dst; self.setZValue(1)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable); self.setAcceptHoverEvents(True); self.end = None
        self.refresh()

    def refresh(self, end=None):
        a = self.src.scene_pos(); b = self.dst.scene_pos() if self.dst else (end or a)
        dx = max(40, abs(b.x() - a.x()) * .5); path = QPainterPath(a); path.cubicTo(a.x() + dx, a.y(), b.x() - dx, b.y(), b.x(), b.y())
        self.setPath(path); self.update()

    def paint(self, p, *a):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(THEME["acc"] if self.isSelected() else CAT_COLOR.get(self.src.node.cat, THEME["fg2"]))
        col.setAlpha(255 if self.isSelected() else 215)
        p.setPen(QPen(col, 3.4 if self.isSelected() else 2.7, Qt.PenStyle.SolidLine if self.dst else Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(self.path())

    def shape(self):
        from PyQt6.QtGui import QPainterPathStroker
        s = QPainterPathStroker(); s.setWidth(14); return s.createStroke(self.path())


class NodeItem(QGraphicsObject):
    W = 216; HEAD = 32

    def __init__(self, data):
        super().__init__(); self.data = data; self.links = []; self.setZValue(2); self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable | QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        d = node_def(data["type"]); self.cat = d["cat"]; self.ports_out = {}; self.port_in = None
        outs = node_outputs(data["type"]); self.H = self.HEAD + 18 + max(1, len(outs)) * 24 + 6
        if d.get("inputs", True) and not data["type"].startswith("t_"):
            self.port_in = PortItem(self, "in", False); self.port_in.setPos(0, self.HEAD + 20)
        for i, (name, lab) in enumerate(outs):
            pi = PortItem(self, name, True, L(lab)); pi.setPos(self.W, self.HEAD + 20 + i * 24); self.ports_out[name] = pi
        self.setPos(data.get("x", 0), data.get("y", 0))

    def boundingRect(self): return QRectF(-4, -4, self.W + 8, self.H + 8)

    def summary(self):
        d = self.data.get("data", {}); fields = node_def(self.data["type"])["fields"]
        for f in fields:
            v = d.get(f["key"])
            if f["kind"] in ("text", "multiline", "voicecmd", "file") and str(v or "").strip(): return str(v).strip().split("\n")[0]
            if f["kind"] == "choice" and v: return str(dict((c[0], L(c[1])) for c in (f["choices"] or [])).get(v, v))
            if f["kind"] == "number": return str(v)
        return ""

    def paint(self, p, *_):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(CAT_COLOR.get(self.cat, "#888")); r = QRectF(0, 0, self.W, self.H)
        path = QPainterPath(); path.addRoundedRect(r, 16, 16)
        if self.isSelected():                                   # м'який ореол навколо вибраної ноди
            halo = QColor(THEME["acc"]); halo.setAlpha(55); p.setPen(Qt.PenStyle.NoPen); p.setBrush(halo); p.drawRoundedRect(r.adjusted(-5, -5, 5, 5), 20, 20)
        p.setPen(QPen(QColor(THEME["acc"]) if self.isSelected() else QColor(255, 255, 255, 26), 2.0 if self.isSelected() else 1)); p.setBrush(QColor(THEME["panel"])); p.drawPath(path)
        p.save(); p.setClipPath(path)
        g = QLinearGradient(0, 0, 0, self.HEAD); g.setColorAt(0, col.lighter(112)); g.setColorAt(1, col)
        p.fillRect(QRectF(0, 0, self.W, self.HEAD), QBrush(g)); p.restore()
        f = QFont(); f.setPixelSize(13); f.setBold(True); p.setFont(f); p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(14, 0, self.W - 28, self.HEAD), Qt.AlignmentFlag.AlignVCenter, L(node_def(self.data["type"])["title"]))
        f.setBold(False); f.setPixelSize(12); p.setFont(f); p.setPen(QColor(THEME["fg2"]))
        p.drawText(QRectF(14, self.HEAD + 4, self.W - 28, 16), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(self.summary(), Qt.TextElideMode.ElideRight, int(self.W - 30)))
        if len(self.ports_out) > 1 or any(k not in ("out",) for k in self.ports_out):
            p.setPen(QColor(THEME["fg"]))
            for name, port in self.ports_out.items():
                p.drawText(QRectF(self.W - 90, port.pos().y() - 9, 78, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, port.label)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self.data["x"], self.data["y"] = self.pos().x(), self.pos().y()
            for l in list(self.links): l.refresh()
        return super().itemChange(change, value)


class GraphView(QGraphicsView):
    changed = pyqtSignal()
    selected = pyqtSignal(object)

    def __init__(self, editor):
        super().__init__(); self.ed = editor; self.scene_ = QGraphicsScene(self); self.setScene(self.scene_)
        self.setRenderHints(QPainter.RenderHint.Antialiasing); self.setDragMode(QGraphicsView.DragMode.NoDrag); self._moved = 0
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame); self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setSceneRect(-4000, -4000, 8000, 8000); self.temp = None; self.pan = None
        self.scene_.selectionChanged.connect(self._sel)

    def _sel(self):
        try: items = [i for i in self.scene_.selectedItems() if isinstance(i, NodeItem)]
        except RuntimeError: return
        self.selected.emit(items[0] if len(items) == 1 else None)

    def drawBackground(self, p, rect):
        top = QColor(THEME["bg"]); bot = top.darker(112); g = QLinearGradient(0, rect.top(), 0, rect.bottom()); g.setColorAt(0, top.lighter(106)); g.setColorAt(1, bot)
        p.fillRect(rect, QBrush(g)); dot = QColor(THEME["line"]); dot.setAlpha(70); p.setPen(QPen(dot, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)); step = 30
        x = math.floor(rect.left() / step) * step
        while x < rect.right():
            y = math.floor(rect.top() / step) * step
            while y < rect.bottom(): p.drawPoint(QPointF(x, y)); y += step
            x += step

    def resizeEvent(self, e):
        super().resizeEvent(e); path = QPainterPath(); path.addRoundedRect(QRectF(self.viewport().rect()), 16, 16)
        self.viewport().setMask(QRegion(path.toFillPolygon().toPolygon()))      # заокруглені кути полотна

    def wheelEvent(self, e):
        k = 1.12 if e.angleDelta().y() > 0 else 1 / 1.12; cur = self.transform().m11()
        if .3 < cur * k < 2.2: self.scale(k, k)

    def mousePressEvent(self, e):
        it = self.itemAt(e.pos())
        if e.button() == Qt.MouseButton.MiddleButton or (e.button() == Qt.MouseButton.LeftButton and it is None and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            self.pan = e.pos(); self._moved = 0; self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor); return      # тягнемо полотно мишею
        if e.button() == Qt.MouseButton.LeftButton and it is None:
            self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)                                                   # Ctrl + тягнути — рамка виділення
        if e.button() == Qt.MouseButton.LeftButton and isinstance(it, PortItem) and it.is_out:
            self.temp = LinkItem(it); self.scene_.addItem(self.temp); self.temp.refresh(self.mapToScene(e.pos())); return
        if e.button() == Qt.MouseButton.RightButton:
            self.ed.menu_at(self.mapToScene(e.pos()), e.globalPosition().toPoint()); return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.pan is not None:
            d = e.pos() - self.pan; self.pan = e.pos(); self._moved += abs(d.x()) + abs(d.y())
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x()); self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y()); return
        if self.temp is not None: self.temp.refresh(self.mapToScene(e.pos())); return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.pan is not None:
            self.pan = None; self.viewport().unsetCursor()
            if self._moved < 4: self.scene_.clearSelection()            # простий клік по порожньому місцю знімає виділення
            return
        if self.dragMode() == QGraphicsView.DragMode.RubberBandDrag: super().mouseReleaseEvent(e); self.setDragMode(QGraphicsView.DragMode.NoDrag); return
        if self.temp is not None:
            tmp, self.temp = self.temp, None; target = None
            for it in self.items(e.pos()):
                if isinstance(it, PortItem) and not it.is_out and it.node is not tmp.src.node: target = it; break
            if target is None:                           # відпустили над самою нодою — з'єднуємо з її входом
                for it in self.items(e.pos()):
                    if isinstance(it, NodeItem) and it.port_in and it is not tmp.src.node: target = it.port_in; break
            src = tmp.src; self.scene_.removeItem(tmp)
            if target is not None: self.ed.connect_ports(src, target)
            return
        super().mouseReleaseEvent(e); self.changed.emit()

    def mouseDoubleClickEvent(self, e):
        it = self.itemAt(e.pos())
        if isinstance(it, LinkItem): self.ed.remove_link(it); return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and not isinstance(self.ed.focusWidget(), (QLineEdit, QPlainTextEdit)):
            self.ed.delete_selected(); return
        super().keyPressEvent(e)


class NodeEditor(QWidget):
    """Сторінка редактора: назва, +Нода, полотно, властивості вибраної ноди."""
    finished = pyqtSignal(dict)          # шаблон збережено (кнопка «Готово» / «назад»)

    def __init__(self, parent=None):
        super().__init__(parent); self.tpl = example_template(); self.items = {}; self.links = []; self.fields = {}; self.cur = None
        v = QVBoxLayout(self); v.setContentsMargins(8, 6, 8, 8); v.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(6)
        self.name = QLineEdit(); self.name.textChanged.connect(lambda t: self.tpl.__setitem__("name", t))
        self.btn_add = QPushButton(); self.btn_add.clicked.connect(lambda: self.menu_at(self.view.mapToScene(self.view.viewport().rect().center()), self.btn_add.mapToGlobal(self.btn_add.rect().bottomLeft())))
        self.btn_ex = QPushButton(); self.btn_ex.clicked.connect(self.load_example)
        self.btn_done = QPushButton(); self.btn_done.setObjectName("done"); self.btn_done.clicked.connect(lambda: self.finished.emit(self.to_dict()))
        for b in (self.btn_add, self.btn_ex, self.btn_done): b.setCursor(Qt.CursorShape.PointingHandCursor)
        top.addWidget(self.name, 1); top.addWidget(self.btn_add); top.addWidget(self.btn_ex); top.addWidget(self.btn_done); v.addLayout(top)
        self.view = GraphView(self); v.addWidget(self.view, 1)
        self.help = QLabel(); self.help.setWordWrap(True); v.addWidget(self.help)
        self.props_title = QLabel(); v.addWidget(self.props_title)
        self.props = QScrollArea(); self.props.setWidgetResizable(True); self.props.setFixedHeight(160); self.props.setFrameShape(QFrame.Shape.NoFrame)
        self.form_host = QWidget(); self.form = QVBoxLayout(self.form_host); self.form.setContentsMargins(4, 4, 4, 4); self.form.setSpacing(6)
        self.props.setWidget(self.form_host); v.addWidget(self.props)
        self.view.selected.connect(self.show_props); self.retranslate(); self.restyle()

    # ── стиль / переклад
    def retranslate(self):
        self.name.setPlaceholderText(L(UI["name"])); self.btn_add.setText(L(UI["add"])); self.btn_ex.setText(L(UI["example"]))
        self.btn_done.setText(L(UI["done"])); self.help.setText(L(UI["help"])); self.props_title.setText(L(UI["props"]))
        for it in self.items.values(): it.update()

    def restyle(self):
        t = THEME
        self.setStyleSheet(f"""QLabel{{color:{t['fg2']};font-size:12px}}
            QLineEdit,QPlainTextEdit,QComboBox,QDoubleSpinBox{{background:{t['panel']};color:{t['fg']};border:1px solid {t['line']};border-radius:12px;padding:6px 10px}}
            QPushButton{{background:{t['panel']};color:{t['fg']};border:1px solid {t['line']};border-radius:15px;padding:8px 16px}}
            QPushButton:hover{{border-color:{t['acc']}}}
            QPushButton#done{{background:{t['acc']};color:white;border:none;font-weight:700}}
            QCheckBox{{color:{t['fg']}}} QScrollArea,QScrollArea>QWidget,QScrollArea>QWidget>QWidget{{background:transparent}}""")
        self.props.viewport().setAutoFillBackground(False); self.form_host.setAutoFillBackground(False)
        self.props_title.setStyleSheet(f"color:{t['fg']};font-weight:700"); self.view.viewport().update()
        for it in self.items.values(): it.update()

    # ── граф
    def clear(self):
        self.view.scene_.clear(); self.items, self.links = {}, []; self.cur = None; self.show_props(None)

    def load(self, tpl):
        self.clear(); self.tpl = json.loads(json.dumps(tpl)); self.name.blockSignals(True); self.name.setText(self.tpl.get("name", "")); self.name.blockSignals(False)
        for n in self.tpl["nodes"]: self._add_item(n)
        for l in self.tpl["links"]:
            a, b = self.items.get(l["from"]), self.items.get(l["to"])
            if a and b and l.get("fport", "out") in a.ports_out and b.port_in: self._add_link(a.ports_out[l["fport"]], b.port_in)
        self.view.resetTransform()
        if self.items:
            rect = self.view.scene_.itemsBoundingRect().adjusted(-30, -30, 30, 30)
            self.view.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
            if self.view.transform().m11() > 1: self.view.resetTransform(); self.view.centerOn(rect.center())
        else: self.view.centerOn(QPointF(0, 0))

    def load_example(self):
        keep = self.tpl.get("id"), self.tpl.get("name"); ex = example_template(keep[1]); ex["id"] = keep[0]; self.load(ex)

    def _add_item(self, n):
        it = NodeItem(n); self.view.scene_.addItem(it); self.items[n["id"]] = it; return it

    def _add_link(self, a, b):
        l = LinkItem(a, b); self.view.scene_.addItem(l); a.node.links.append(l); b.node.links.append(l); self.links.append(l); return l

    def add_node(self, ttype, pos):
        n = {"id": new_id(), "type": ttype, "x": pos.x() - 100, "y": pos.y() - 20, "data": default_data(ttype)}
        self.tpl["nodes"].append(n); it = self._add_item(n); self.view.scene_.clearSelection(); it.setSelected(True)
        try:
            from PyQt6.QtCore import QPropertyAnimation
            it.setOpacity(0.0); an = QPropertyAnimation(it, b"opacity", it); an.setDuration(220); an.setStartValue(0.0); an.setEndValue(1.0); an.start(); it._an = an
        except Exception: pass
        return it

    def connect_ports(self, out_port, in_port):
        if any(l.src is out_port and l.dst is in_port for l in self.links): return
        for l in [l for l in self.links if l.src is out_port and l.src.name != "out"]:      # у розгалуження кожен вихід — один шлях, крім «out»
            pass
        self._add_link(out_port, in_port)

    def remove_link(self, l):
        if l in self.links: self.links.remove(l)
        for n in (l.src.node, l.dst.node if l.dst else None):
            if n and l in n.links: n.links.remove(l)
        if l.scene(): self.view.scene_.removeItem(l)

    def delete_selected(self):
        for it in list(self.view.scene_.selectedItems()):
            if isinstance(it, LinkItem): self.remove_link(it)
        for it in list(self.view.scene_.selectedItems()):
            if isinstance(it, NodeItem):
                for l in list(it.links): self.remove_link(l)
                self.tpl["nodes"] = [n for n in self.tpl["nodes"] if n["id"] != it.data["id"]]; self.items.pop(it.data["id"], None); self.view.scene_.removeItem(it)
        self.show_props(None)

    def menu_at(self, scene_pos, global_pos):
        m = QMenu(self)
        for cat, title, col in CATS:
            sub = m.addMenu(L(title))
            for t, d in NODES.items():
                if d["cat"] == cat: sub.addAction(L(d["title"]), lambda t=t: self.add_node(t, scene_pos))
        sel = [i for i in self.view.scene_.selectedItems()]
        if sel: m.addSeparator(); m.addAction(L(UI["del"]), self.delete_selected)
        m.exec(global_pos)

    def to_dict(self):
        ids = {n["id"] for n in self.tpl["nodes"]}
        self.tpl["links"] = [{"from": l.src.node.data["id"], "fport": l.src.name, "to": l.dst.node.data["id"]} for l in self.links
                             if l.dst and l.src.node.data["id"] in ids and l.dst.node.data["id"] in ids]
        self.tpl["name"] = self.name.text().strip() or L(("Шаблон", "Template", "Шаблон")); return json.loads(json.dumps(self.tpl))

    # ── властивості
    def show_props(self, item):
        while self.form.count():
            w = self.form.takeAt(0).widget()
            if w: w.deleteLater()
        self.fields = {}; self.cur = item
        if item is None: self.props_title.setText(L(UI["props"])); return
        d = node_def(item.data["type"]); self.props_title.setText(L(d["title"]))
        if not d["fields"]:
            lab = QLabel("—"); self.form.addWidget(lab); return
        for f in d["fields"]:
            lab = QLabel(L(f["label"])); lab.setWordWrap(True); val = item.data["data"].get(f["key"], f["default"]); k = f["kind"]
            if k == "bool":
                w = QCheckBox(L(f["label"])); w.setChecked(bool(val)); w.toggled.connect(lambda v, key=f["key"]: self._set(key, v)); self.form.addWidget(w)
            else:
                self.form.addWidget(lab)
                if k == "choice":
                    w = QComboBox()
                    for cv, cl in f["choices"]: w.addItem(L(cl), cv)
                    w.setCurrentIndex(max(0, w.findData(val))); w.currentIndexChanged.connect(lambda _i, key=f["key"], w=w: self._set(key, w.currentData()))
                elif k == "number":
                    w = QDoubleSpinBox(); w.setRange(0, 100000); w.setDecimals(2); w.setValue(to_num(val)); w.valueChanged.connect(lambda v, key=f["key"]: self._set(key, v))
                elif k == "voicecmd":
                    w = QComboBox(); w.setEditable(True)
                    names = list(VOICE_API["names"]())
                    w.addItems(names); w.setEditText(str(val))
                    w.editTextChanged.connect(lambda v, key=f["key"]: self._set(key, v))
                    self.form.addWidget(w)
                    b = QPushButton(L(("Записати команди…", "Record commands…", "Записать команды…")))
                    def _rec(_=False, w=w, key=f["key"]):
                        VOICE_API["record"](w.currentText().strip())
                        cur = w.currentText(); w.clear(); w.addItems(list(VOICE_API["names"]())); w.setEditText(cur)
                    b.clicked.connect(_rec); w = b
                elif k == "file":
                    row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
                    e = QLineEdit(str(val)); e.textChanged.connect(lambda v, key=f["key"]: self._set(key, v))
                    bb = QPushButton("…"); bb.setFixedWidth(34)
                    def _pick(_=False, e=e):
                        fn, _f = QFileDialog.getOpenFileName(self, "", e.text() or str(Path.home()), "Audio (*.wav *.mp3 *.ogg *.flac *.m4a *.opus);;All (*.*)")
                        if fn: e.setText(fn)
                    bb.clicked.connect(_pick); hl.addWidget(e, 1); hl.addWidget(bb); w = row
                elif k == "multiline":
                    w = QPlainTextEdit(str(val)); w.setFixedHeight(64); w.textChanged.connect(lambda key=f["key"], w=w: self._set(key, w.toPlainText()))
                else:
                    w = QLineEdit(str(val)); w.textChanged.connect(lambda v, key=f["key"]: self._set(key, v))
                self.form.addWidget(w)
            if f.get("hint"):
                h = QLabel(L(f["hint"])); h.setWordWrap(True); self.form.addWidget(h)
        self.form.addStretch(1)

    def _set(self, key, value):
        if self.cur is None: return
        self.cur.data["data"][key] = value; self.cur.update()
