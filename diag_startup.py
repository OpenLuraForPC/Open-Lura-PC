# -*- coding: utf-8 -*-
"""Діагностика запуску Лури на Windows.

Запуск:  python diag_startup.py
Покаже покроково, де саме падає, і дасть точну команду для виправлення.
"""
import os, sys, subprocess, platform, traceback
from pathlib import Path

APP = Path(__file__).resolve().parent
IS_WIN = os.name == "nt"

ok_all = True


def line(ch="─"):
    print(ch * 66)


def step(n, title):
    print(f"\n[{n}] {title}")
    line()


def check(label, cond, fix=""):
    global ok_all
    mark = "✅" if cond else "❌"
    print(f"   {mark} {label}")
    if not cond:
        ok_all = False
        if fix:
            print(f"      → {fix}")
    return cond


def fix_cmd(text):
    """Показати команду як PowerShell (термінал IDE так зручніше)."""
    if IS_WIN:
        print(f"      → {text}")


print("=" * 66)
print("  ДІАГНОСТИКА ЗАПУСКУ ЛУРИ")
print("=" * 66)

# ───────────────────────────────────────────────────────────── 1
step(1, "Python і середовище")
print(f"   Python      : {sys.version.split()[0]}")
print(f"   Виконуваний : {sys.executable}")
print(f"   Папка       : {APP}")
print(f"   Система     : {platform.platform()}")

if IS_WIN:
    base = Path(sys.executable).resolve().parent.parent
    in_venv = (base / "pyvenv.cfg").exists()
    check("запущено з віртуального середовища (.venv)", in_venv,
          "запусти через .venv\\Scripts\\python.exe — інший Python не матиме PyQt6")
else:
    print("   (не Windows — перевірки Qt-плагінів не застосовуються)")

# ───────────────────────────────────────────────────────────── 2
step(2, "PyQt6 встановлено?")
try:
    import PyQt6
    import PyQt6.QtCore as qcore
    pkg = Path(PyQt6.__file__).resolve().parent
    print(f"   PyQt6       : {getattr(PyQt6, 'PYQT_VERSION_STR', '?')} (Qt {qcore.QT_VERSION_STR})")
    print(f"   Тека        : {pkg}")
    have_pyqt = True
except Exception as exc:
    print(f"   ❌ PyQt6 не імпортується: {exc}")
    fix_cmd(f"{sys.executable} -m pip install --force-reinstall --no-cache-dir PyQt6 PyQt6-WebEngine")
    have_pyqt = False

if have_pyqt:
    # ───────────────────────────────────────────────────────── 3
    step(3, "Файли Qt (DLL та платформний плагін)")
    qt6 = pkg / "Qt6"
    bindir = qt6 / "bin"
    plat = qt6 / "plugins" / "platforms"

    print(f"   Qt6/bin     : {bindir}  {'← є' if bindir.is_dir() else '← НЕМАЄ'}")
    print(f"   platforms   : {plat}  {'← є' if plat.is_dir() else '← НЕМАЇ'}")

    dlls = ["Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll"]
    for d in dlls:
        check(f"{d}", (bindir / d).exists(),
              "PyQt6 встановлено частково — перевстанови: "
              f"{sys.executable} -m pip install --force-reinstall --no-cache-dir PyQt6")
    check("qwindows.dll (платформний плагін Windows)", (plat / "qwindows.dll").exists(),
          "це найчастіша причина коду 0xC0000409 — перевстанови PyQt6 повністю")
    check("QtWebEngineCore.dll", (bindir / "QtWebEngineCore.dll").exists(),
          "без нього браузер Лури не працюватиме")

    # ───────────────────────────────────────────────────────── 4
    step(4, "Змінні оточення Qt")
    for var in ("QT_QPA_PLATFORM_PLUGIN_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM",
                "QT_DEBUG_PLUGINS", "QT_SCALE_FACTOR"):
        val = os.environ.get(var)
        if val is None:
            print(f"   {var:32s} — не задана")
        else:
            bad = ""
            if "PLUGIN" in var and not Path(val).is_dir():
                bad = "  ← шляху НЕ МАЄ — Qt не знайде жодного плагіна, прибирай змінну!"
            print(f"   {var:32s} = {val}{bad}")
            if bad:
                ok_all = False
                fix_cmd(f"[Environment]::SetEnvironmentVariable('{var}', $null, 'User')")

    # ───────────────────────────────────────────────────────── 5
    step(5, "Мінімальний запуск Qt (вікно 1x1)")
    script = (
        "import os,sys\n"
        "from PyQt6.QtWidgets import QApplication, QLabel\n"
        "app=QApplication(sys.argv)\n"
        "w=QLabel('ok'); w.resize(60,20); w.show()\n"
        "print('QT_OK')\n"
    )
    env = dict(os.environ)
    try:
        r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                           timeout=60, env=env)
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        print(f"   Код виходу: {r.returncode}")
        if out:
            print(f"   stdout: {out}")
        if err:
            print(f"   stderr: {err[:900]}")
        check("Qt створює вікно", r.returncode == 0 and "QT_OK" in out,
              "Qt падає — дивись stderr вище; типова причина: qwindows.dll або VC++ redistributable")
        if r.returncode == -1073740791 or r.returncode == 3221226505:
            print("   ⚠ Це той самий код 0xC0000409, що й у Лури → проблема в Qt, не в коді Лури.")
            fix_cmd(f"{sys.executable} -m pip install --force-reinstall --no-cache-dir PyQt6 PyQt6-WebEngine")
            fix_cmd("Якщо не допомогло — встанови Visual C++ Redistributable 2015-2022 (x64)")
    except Exception as exc:
        check("мінімальний запуск Qt", False, str(exc))

    # ───────────────────────────────────────────────────────── 6
    step(6, "Код Лури: імпорт")
    app_file = APP / "lura-1_1.py"
    if not app_file.is_file():
        check("lura-1_1.py знайдено поруч", False, "запусти діагностику з тієї ж папки, де лежить lura-1_1.py")
    else:
        import importlib.util
        try:
            spec = importlib.util.spec_from_file_location("lura_app", app_file)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["lura_app"] = mod
            spec.loader.exec_module(mod)
            check("lura-1_1.py імпортується без помилок", True)
            print(f"   Знайдено налаштування: {getattr(mod, 'CONFIG_PATH', '?')}")
        except Exception:
            print("   ❌ помилка під час імпорту:")
            print(traceback.format_exc()[-1600:])
            ok_all = False

        # ───────────────────────────────────────────────────── 7
        step(7, "Код Лури: створення вікна")
        script = f"""
import importlib.util, sys, os
from pathlib import Path
spec = importlib.util.spec_from_file_location("lura_app", r"{app_file}")
mod = importlib.util.module_from_spec(spec); sys.modules["lura_app"] = mod
spec.loader.exec_module(mod)
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
cfg = mod.load_cfg()
w = mod.Lura(mod.Bridge()); w.show()
print("LURA_OK")
"""
        try:
            r = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                               timeout=90, env=env)
            out = (r.stdout or "").strip()
            err = (r.stderr or "").strip()
            print(f"   Код виходу: {r.returncode}")
            if out:
                print(f"   stdout: {out[:600]}")
            if err:
                print(f"   stderr: {err[:1200]}")
            check("Лура створює головне вікно", r.returncode == 0 and "LURA_OK" in out,
                  "дивись помилку вище — це вже код Лури, а не Qt")
        except Exception as exc:
            check("запуск Лури", False, str(exc))

# ───────────────────────────────────────────────────────────── 8
step(8, "Голос (необов'язково)")
for mod_name in ("numpy", "sounddevice", "faster_whisper"):
    try:
        __import__(mod_name)
        check(f"{mod_name} встановлено", True)
    except Exception as exc:
        check(f"{mod_name} встановлено", False,
              f"{sys.executable} -m pip install -r requirements-voice.txt")

# ───────────────────────────────────────────────────────────── підсумок
line("═")
if ok_all:
    print("✅  УСЕ ПРАЦЮЄ. Якщо Лура все одно падає — запусти її з командного рядка:")
    print(f'      cd /d "{APP}"')
    print(f'      "{sys.executable}" lura-1_1.py')
else:
    print("❌  Є ПРОБЛЕМИ (дивись червоні рядки вище).")
    print()
    print("Найчастіше допомагає:")
    print(f'      "{sys.executable}" -m pip install --force-reinstall --no-cache-dir PyQt6 PyQt6-WebEngine')
    print("Якщо код 0xC0000409 — ще встанови Visual C++ Redistributable 2015-2022 x64")
    print("і перевір, чи не залишилась стара змінна QT_QPA_PLATFORM_PLUGIN_PATH.")
line("═")
sys.exit(0 if ok_all else 1)
