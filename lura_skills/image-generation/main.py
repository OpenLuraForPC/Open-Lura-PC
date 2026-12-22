"""Генерація зображень для Лури: API (OpenAI-сумісне) та ComfyUI.

Лура сама викликає інструмент generate_image і САМА складає промт. Якщо вибрано ComfyUI — промт обов'язково англійською
(українські слова автоматично перекладаються моделлю Лури). Для API промт пишеться мовою користувача.
Налаштування: Налаштування → Плагіни → «Генерація зображень» → «Налаштування».
"""
import base64
import json
import random
import re
import time
import uuid
from pathlib import Path

CYR = re.compile("[А-Яа-яІіЇїЄєҐґЁё]")

# Стандартний txt2img-ланцюжок ComfyUI (формат API). Своє: workflow_path з плейсхолдерами {{prompt}} {{negative}} {{seed}} {{width}} {{height}}.
def default_workflow(ckpt, prompt, negative, width, height, steps, cfg, sampler, seed):
    return {
        "3": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler, "scheduler": "normal", "denoise": 1,
                                                    "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "lura", "images": ["8", 0]}},
    }


def fill_placeholders(obj, vals):
    if isinstance(obj, dict):
        return {k: fill_placeholders(v, vals) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill_placeholders(v, vals) for v in obj]
    if isinstance(obj, str):
        m = re.fullmatch(r"\{\{(\w+)\}\}", obj.strip())
        if m and m.group(1) in vals:
            return vals[m.group(1)]
        return re.sub(r"\{\{(\w+)\}\}", lambda mm: str(vals.get(mm.group(1), mm.group(0))), obj)
    return obj


def register(api):
    cfg = api.config
    out_dir = api.data_dir() / "images"
    out_dir.mkdir(parents=True, exist_ok=True)

    def provider():
        return str(cfg.get("provider", "api"))

    def desc():
        base = ("Намалювати зображення за описом. Викликай, коли користувач просить намалювати/згенерувати картинку, фото, арт чи ілюстрацію. "
                "Склади ДЕТАЛЬНИЙ промт сама (суб'єкт, стиль, світло, композиція, якість).")
        if provider() == "comfyui":
            return base + " ВАЖЛИВО: зараз генератор — ComfyUI, тому prompt і negative_prompt пиши ВИКЛЮЧНО АНГЛІЙСЬКОЮ, навіть якщо користувач пише українською."
        return base + " Промт пиши мовою користувача або англійською — як краще для зображення."

    def save_png(data: bytes) -> Path:
        p = out_dir / f"img_{time.strftime('%Y%m%d_%H%M%S')}_{random.randint(100, 999)}.png"
        p.write_bytes(data)
        return p

    # ── API (OpenAI-сумісне)
    def gen_api(prompt, size):
        base = str(cfg.get("api_base") or "https://api.openai.com/v1").rstrip("/")
        key = str(cfg.get("api_key") or "").strip()
        if not key:
            raise RuntimeError("Не вказано ключ API (Налаштування → Плагіни → Генерація зображень).")
        model = str(cfg.get("model") or "gpt-image-1")
        body = {"model": model, "prompt": prompt, "n": 1, "size": size}
        if model.startswith("dall-e"):
            body["response_format"] = "b64_json"
        res = api.http_json(base + "/images/generations", body, {"Authorization": "Bearer " + key}, timeout=240)
        item = (res.get("data") or [{}])[0]
        if item.get("b64_json"):
            return base64.b64decode(item["b64_json"])
        if item.get("url"):
            return api.http_bytes(item["url"])
        raise RuntimeError("Сервіс не повернув зображення: " + json.dumps(res)[:200])

    # ── ComfyUI
    def comfy_url():
        return str(cfg.get("comfy_url") or "http://127.0.0.1:8188").rstrip("/")

    def comfy_ckpt():
        name = str(cfg.get("checkpoint") or "").strip()
        if name:
            return name
        info = api.http_json(comfy_url() + "/object_info/CheckpointLoaderSimple", timeout=30)
        names = info["CheckpointLoaderSimple"]["input"]["required"]["ckpt_name"][0]
        if not names:
            raise RuntimeError("У ComfyUI немає жодного checkpoint — завантаж модель у папку models/checkpoints.")
        return names[0]

    def gen_comfy(prompt, negative, width, height):
        seed = random.randint(1, 2 ** 31)
        vals = {"prompt": prompt, "negative": negative, "seed": seed, "width": width, "height": height}
        wf_path = str(cfg.get("workflow_path") or "").strip()
        if wf_path and Path(wf_path).is_file():
            wf = fill_placeholders(json.loads(Path(wf_path).read_text("utf-8")), vals)
        else:
            wf = default_workflow(comfy_ckpt(), prompt, negative, width, height, int(cfg.get("steps") or 25), float(cfg.get("cfg") or 7),
                                  str(cfg.get("sampler") or "euler"), seed)
        res = api.http_json(comfy_url() + "/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex}, timeout=60)
        pid = res.get("prompt_id")
        if not pid:
            raise RuntimeError("ComfyUI не прийняв запит: " + json.dumps(res)[:300])
        deadline = time.time() + 600
        while time.time() < deadline:
            hist = api.http_json(f"{comfy_url()}/history/{pid}", timeout=30)
            if pid in hist:
                for node in hist[pid].get("outputs", {}).values():
                    for im in node.get("images", []):
                        q = f"filename={im['filename']}&subfolder={im.get('subfolder', '')}&type={im.get('type', 'output')}"
                        return api.http_bytes(f"{comfy_url()}/view?{q}")
                raise RuntimeError("ComfyUI завершив роботу без зображення")
            time.sleep(1.5)
        raise RuntimeError("ComfyUI не відповів за 10 хвилин")

    def to_english(text):
        """Для ComfyUI промт має бути англійською. Українське/російське — перекладаємо моделлю Лури."""
        if not CYR.search(text):
            return text
        try:
            t = api.complete("Translate this image-generation prompt into natural, detailed English. Reply with the translation only:\n\n" + text,
                             "You translate image prompts into English. Output only the English prompt.")
            return t.strip().strip('"') or text
        except Exception:
            return text

    def generate_image(prompt, negative_prompt="", width=0, height=0):
        prompt = str(prompt or "").strip()
        if not prompt:
            return "ERROR: порожній промт"
        w = int(width or cfg.get("width") or 1024)
        h = int(height or cfg.get("height") or 1024)
        try:
            if provider() == "comfyui":
                prompt, neg = to_english(prompt), to_english(str(negative_prompt or cfg.get("negative") or "")) 
                data = gen_comfy(prompt, neg, w, h)
            else:
                data = gen_api(prompt, str(cfg.get("size") or f"{w}x{h}"))
        except Exception as exc:
            return f"ERROR: {exc}"
        path = save_png(data)
        api.show_image(path, "")
        return f"Зображення створено й показано в чаті ({path.name}). Промт: {prompt[:200]}"

    name = api.add_tool("generate_image", desc(),
                        {"prompt": {"type": "string", "description": "детальний промт для генерації"},
                         "negative_prompt": {"type": "string", "description": "чого НЕ має бути (необов'язково, лише для ComfyUI)"},
                         "width": {"type": "number", "description": "ширина у пікселях (необов'язково)"},
                         "height": {"type": "number", "description": "висота у пікселях (необов'язково)"},
                         "_required": ["prompt"]}, generate_image)
    cfg.on_change(lambda k, v: api.update_tool_description(name, desc()) if k == "provider" else None)

    api.add_command("draw", lambda args: generate_image(args) if args else "Напиши, що намалювати: /draw кіт у космосі",
                    {"uk": "намалювати картинку", "ru": "нарисовать картинку", "en": "draw an image"})
    api.add_settings([
        {"key": "provider", "type": "choice", "label": {"uk": "Чим малювати", "ru": "Чем рисовать", "en": "Generator"}, "default": "api",
         "choices": [("api", {"uk": "API (OpenAI-сумісне)", "ru": "API (OpenAI-совместимое)", "en": "API (OpenAI-compatible)"}),
                     ("comfyui", {"uk": "ComfyUI (локально, промт англійською)", "ru": "ComfyUI (локально, промпт на английском)", "en": "ComfyUI (local, English prompt)"})]},
        {"type": "info", "label": {"uk": "— API —", "ru": "— API —", "en": "— API —"}},
        {"key": "api_base", "type": "text", "label": "API base URL", "default": "https://api.openai.com/v1"},
        {"key": "api_key", "type": "password", "label": "API key", "default": ""},
        {"key": "model", "type": "text", "label": {"uk": "Модель", "ru": "Модель", "en": "Model"}, "default": "gpt-image-1"},
        {"key": "size", "type": "text", "label": {"uk": "Розмір (напр. 1024x1024)", "ru": "Размер (напр. 1024x1024)", "en": "Size (e.g. 1024x1024)"}, "default": "1024x1024"},
        {"type": "info", "label": {"uk": "— ComfyUI —", "ru": "— ComfyUI —", "en": "— ComfyUI —"}},
        {"key": "comfy_url", "type": "text", "label": "ComfyUI URL", "default": "http://127.0.0.1:8188"},
        {"key": "checkpoint", "type": "text", "label": {"uk": "Checkpoint (порожньо = перший доступний)", "ru": "Checkpoint (пусто = первый доступный)", "en": "Checkpoint (empty = first available)"}, "default": ""},
        {"key": "steps", "type": "number", "label": {"uk": "Кроки", "ru": "Шаги", "en": "Steps"}, "default": 25},
        {"key": "cfg", "type": "number", "label": "CFG", "default": 7},
        {"key": "sampler", "type": "text", "label": "Sampler", "default": "euler"},
        {"key": "width", "type": "number", "label": {"uk": "Ширина", "ru": "Ширина", "en": "Width"}, "default": 1024},
        {"key": "height", "type": "number", "label": {"uk": "Висота", "ru": "Высота", "en": "Height"}, "default": 1024},
        {"key": "workflow_path", "type": "path", "label": {"uk": "Свій workflow ComfyUI (JSON, формат API; плейсхолдери {{prompt}} {{negative}} {{seed}} {{width}} {{height}})",
                                                          "ru": "Свой workflow ComfyUI (JSON, формат API; плейсхолдеры {{prompt}} {{negative}} {{seed}} {{width}} {{height}})",
                                                          "en": "Custom ComfyUI workflow (API-format JSON; placeholders {{prompt}} {{negative}} {{seed}} {{width}} {{height}})"}, "default": ""},
    ])
