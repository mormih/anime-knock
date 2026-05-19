#!/usr/bin/env python3
"""
Детектор удара через акселерометр MacBook (Apple Silicon) + аниме-звуки
Ударь по ноутбуку или столу — услышишь аниме-эффект!

Источник идеи: https://github.com/olvvier/apple-silicon-accelerometer
"""

import os
# Обходим Python-проверку root в macimu — достаточно Input Monitoring permission
os.geteuid = lambda: 0

import sys
import time
import math
import random
import threading
import collections
import numpy as np
import pygame

# ─── Попытка подключить реальный акселерометр ───────────────────────
_ACCEL_OK = False
_imu = None

try:
    from macimu import IMU
    from macimu.filters import magnitude, high_pass, peak_detect

    if IMU.available():
        _imu = IMU(accel=True, gyro=False, decimation=4)  # ~200 Hz
        _imu.start()
        time.sleep(0.15)  # дать сенсору запуститься
        _ACCEL_OK = True
except Exception as _e:
    print(f"[Акселерометр недоступен: {_e}]")
    _ACCEL_OK = False

# ─── Если акселерометр не работает — используем микрофон ────────────
if not _ACCEL_OK:
    import sounddevice as sd

# ─── Параметры ──────────────────────────────────────────────────────
SAMPLE_RATE  = 44100

# Акселерометр
ACCEL_RATE        = 200          # Гц (после decimation=4 от ~800 Гц)
ACCEL_THRESHOLD   = 0.10         # пиковое динамическое ускорение в g
ACCEL_COOLDOWN    = 0.6          # секунд между срабатываниями
ACCEL_POLL_MS     = 20           # интервал опроса сенсора, мс

# Микрофон (запасной вариант)
MIC_BLOCK_SIZE    = 512
MIC_CHANNELS      = 1
MIC_THRESHOLD     = 0.25         # RMS (0–1)
MIC_COOLDOWN      = 0.8

# ────────────────────────────────────────────────────────────────────
pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1, buffer=512)

_last_hit = 0.0
_lock     = threading.Lock()


# ═══════════════════════════════════════════════════════════════════
#   ГЕНЕРАТОРЫ АНИМЕ-ЗВУКОВ
# ═══════════════════════════════════════════════════════════════════

def make_sound(arr: np.ndarray) -> pygame.mixer.Sound:
    arr = np.clip(arr, -1, 1)
    pcm = (arr * 32767).astype(np.int16)
    return pygame.sndarray.make_sound(pcm)


def env(t, attack=0.005, decay=0.05, sustain=0.6, release=0.2, total=1.0):
    e = np.ones_like(t)
    a_end   = attack * total
    d_end   = (attack + decay) * total
    r_start = total - release * total
    e = np.where(t < a_end, t / (a_end + 1e-9), e)
    e = np.where((t >= a_end) & (t < d_end),
                 1.0 - (1.0 - sustain) * (t - a_end) / (d_end - a_end + 1e-9), e)
    e = np.where(t >= r_start,
                 sustain * (1.0 - (t - r_start) / (release * total + 1e-9)), e)
    return np.clip(e, 0, 1)


# ── 1. NANI?! ──────────────────────────────────────────────────────
def sound_nani() -> pygame.mixer.Sound:
    dur = 0.45
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    freq = 400 + 1800 * (t / dur) ** 2
    wave = 0.7 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE)
    wave *= env(t, attack=0.01, decay=0.0, sustain=1.0, release=0.3, total=dur)
    return make_sound(wave)


# ── 2. BAKA! ───────────────────────────────────────────────────────
def sound_baka() -> pygame.mixer.Sound:
    dur = 0.4
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    noise = np.random.randn(len(t)) * 0.5
    noise *= np.exp(-t * 25)
    ping  = 0.6 * np.sin(2 * np.pi * 900 * t) * np.exp(-t * 18)
    wave  = noise + ping
    wave /= np.max(np.abs(wave) + 1e-9) * 1.1
    return make_sound(wave)


# ── 3. KAWAII ✨ ────────────────────────────────────────────────────
def sound_kawaii() -> pygame.mixer.Sound:
    dur = 0.7
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    freqs = [1047, 1319, 1568, 2093]
    wave = np.zeros(len(t))
    for i, f in enumerate(freqs):
        delay = i * 0.06
        mask = t >= delay
        wave[mask] += 0.25 * np.sin(2 * np.pi * f * (t[mask] - delay)) \
                      * np.exp(-(t[mask] - delay) * 8)
    wave /= np.max(np.abs(wave) + 1e-9) * 1.1
    return make_sound(wave)


# ── 4. POWER UP ────────────────────────────────────────────────────
def sound_powerup() -> pygame.mixer.Sound:
    dur = 0.6
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    base = 300 * (2 ** (t / dur))
    wave = np.sin(2 * np.pi * np.cumsum(base) / SAMPLE_RATE)
    wave += 0.4 * np.sin(2 * np.pi * np.cumsum(base * 1.5) / SAMPLE_RATE)
    wave *= env(t, attack=0.02, decay=0.0, sustain=1.0, release=0.25, total=dur)
    wave /= np.max(np.abs(wave) + 1e-9) * 1.1
    return make_sound(wave)


# ── 5. BEAM! ───────────────────────────────────────────────────────
def sound_beam() -> pygame.mixer.Sound:
    dur = 0.5
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    freq = 1500 * np.exp(-t * 5) + 200
    phase = 2 * np.pi * np.cumsum(freq) / SAMPLE_RATE
    wave = 0.6 * np.sin(phase) + 0.3 * np.sin(2 * phase)
    wave *= env(t, attack=0.005, decay=0.1, sustain=0.5, release=0.4, total=dur)
    return make_sound(wave)


# ── 6. UWU~ ────────────────────────────────────────────────────────
def sound_uwu() -> pygame.mixer.Sound:
    dur = 0.55
    t = np.linspace(0, dur, int(SAMPLE_RATE * dur), False)
    vibrato = 12 * np.sin(2 * np.pi * 6 * t)
    freq = 700 + vibrato + 400 * np.sin(np.pi * t / dur)
    wave = 0.7 * np.sin(2 * np.pi * np.cumsum(freq) / SAMPLE_RATE)
    wave *= env(t, attack=0.05, decay=0.05, sustain=0.8, release=0.35, total=dur)
    return make_sound(wave)


# ═══════════════════════════════════════════════════════════════════

SOUNDS = [
    ("NANI?!  😱", sound_nani),
    ("BAKA!   💢", sound_baka),
    ("KAWAII~ ✨", sound_kawaii),
    ("POWER UP⚡", sound_powerup),
    ("BEAM!   🔴", sound_beam),
    ("UWU~    🐾", sound_uwu),
]

print("Генерирую аниме-звуки... ", end="", flush=True)
COMPILED = [(label, fn()) for label, fn in SOUNDS]
print("готово!\n")


def play_random(amplitude: float = 1.0):
    label, sound = random.choice(COMPILED)
    vol = min(1.0, 0.4 + amplitude * 0.9)  # громкость масштабируется с силой удара
    sound.set_volume(vol)
    print(f"\r  💥 УДАР!  →  {label}  (сила: {amplitude:.2f}g)          ", flush=True)
    sound.play()


# ═══════════════════════════════════════════════════════════════════
#   ДЕТЕКТОР АКСЕЛЕРОМЕТРА
# ═══════════════════════════════════════════════════════════════════

HPF_ALPHA = 0.8   # ВЧ-фильтр: чем меньше — тем агрессивнее срезаем гравитацию

class _HPF:
    """Однополюсный IIR высокочастотный фильтр для 3 осей."""
    def __init__(self, alpha: float = 0.8):
        self.alpha = alpha
        self.prev_raw = [0.0, 0.0, 0.0]
        self.prev_out = [0.0, 0.0, 0.0]
        self._ready = False

    def prime(self, samples):
        """Прогрев: инициализируем состояние фактическими значениями гравитации."""
        if not samples:
            return
        # Усредняем первые сэмплы как оценку гравитации
        avg = [0.0, 0.0, 0.0]
        for s in samples:
            avg[0] += s.x; avg[1] += s.y; avg[2] += s.z
        n = len(samples)
        self.prev_raw = [avg[i] / n for i in range(3)]
        self.prev_out = [0.0, 0.0, 0.0]  # выход = 0 (гравитация убрана)
        self._ready = True

    def process(self, x, y, z):
        """Возвращает (dx, dy, dz) — только динамическое ускорение."""
        out = []
        for i, r in enumerate((x, y, z)):
            o = self.alpha * (self.prev_out[i] + r - self.prev_raw[i])
            self.prev_raw[i] = r
            self.prev_out[i] = o
            out.append(o)
        return tuple(out)


def accel_loop():
    """Поток: непрерывно читает акселерометр, детектирует удары через STA/LTA."""
    global _last_hit

    hpf = _HPF(alpha=HPF_ALPHA)
    poll_interval = ACCEL_POLL_MS / 1000.0

    # ── Прогрев HPF ──────────────────────────────────────────────────
    print("  [IMU] прогрев фильтра...", flush=True)
    time.sleep(0.3)
    hpf.prime(_imu.read_accel())
    warmup_end = time.monotonic() + 0.5
    while time.monotonic() < warmup_end:
        time.sleep(poll_interval)
        for s in (_imu.read_accel() or []):
            hpf.process(s.x, s.y, s.z)
    print("  [IMU] готов. Жду удар!", flush=True)

    # ── STA/LTA детектор ─────────────────────────────────────────────
    # STA = среднее за ~25 мс  (5 сэмплов при 200 Гц)  — кратковременный
    # LTA = среднее за ~3 сек  (600 сэмплов)            — долговременный фон
    # Удар = STA/LTA > STA_LTA_RATIO  AND  sta > MIN_STA
    STA_LTA_RATIO = 6.0    # отношение сигнал/фон
    MIN_STA       = 0.005  # минимальный STA в g (защита от срабатывания на шум)

    sta_buf = collections.deque(maxlen=5)    # 25 мс
    lta_buf = collections.deque(maxlen=600)  # 3 сек (было 500мс — LTA засорялся ударом!)

    _lta_pause_until = 0.0  # после удара не пишем в LTA, чтобы не загрязнять фон

    while True:
        time.sleep(poll_interval)

        try:
            samples = _imu.read_accel()
        except Exception:
            continue
        if not samples:
            continue

        now = time.monotonic()

        # Обновляем буферы STA/LTA
        for s in samples:
            dx, dy, dz = hpf.process(s.x, s.y, s.z)
            mag = math.sqrt(dx*dx + dy*dy + dz*dz)
            sta_buf.append(mag)
            # В LTA не пишем во время кулдауна — удар не "загрязняет" фон
            if now > _lta_pause_until:
                lta_buf.append(mag)

        if len(lta_buf) < 20:   # мало данных — ждём накопления
            continue

        sta = sum(sta_buf) / len(sta_buf)
        lta = sum(lta_buf) / len(lta_buf)

        if sta < MIN_STA or lta < 1e-9:
            continue

        ratio = sta / lta

        with _lock:
            if ratio > STA_LTA_RATIO and (now - _last_hit) > ACCEL_COOLDOWN:
                _last_hit = now
                _lta_pause_until = now + ACCEL_COOLDOWN  # пауза записи в LTA
                threading.Thread(target=play_random, args=(sta,), daemon=True).start()


# ═══════════════════════════════════════════════════════════════════
#   ДЕТЕКТОР МИКРОФОНА (запасной)
# ═══════════════════════════════════════════════════════════════════

def audio_callback(indata, frames, time_info, status):
    global _last_hit
    rms = float(np.sqrt(np.mean(indata ** 2)))
    now = time.monotonic()
    with _lock:
        if rms > MIC_THRESHOLD and (now - _last_hit) > MIC_COOLDOWN:
            _last_hit = now
            threading.Thread(target=play_random, args=(rms * 2,), daemon=True).start()


# ═══════════════════════════════════════════════════════════════════
#   ГЛАВНЫЙ ЦИКЛ
# ═══════════════════════════════════════════════════════════════════

def main():
    print("━" * 52)
    print("  🎌 ANIME KNOCK DETECTOR")
    print("━" * 52)

    if _ACCEL_OK:
        print("  Режим:     АКСЕЛЕРОМЕТР (Apple Silicon IMU)")
        print(f"  Порог:     {ACCEL_THRESHOLD} g  (динамическое ускорение)")
        print(f"  Кулдаун:   {ACCEL_COOLDOWN} с")
        print()
        print("  Ударь по корпусу ноутбука!")
    else:
        print("  Режим:     МИКРОФОН (запасной вариант)")
        print(f"  Порог:     {MIC_THRESHOLD}  (RMS)")
        print(f"  Кулдаун:   {MIC_COOLDOWN} с")
        print()
        print("  Ударь по столу или ноутбуку!")

    print("  Ctrl+C для выхода")
    print("━" * 52)

    try:
        if _ACCEL_OK:
            # Запускаем акселерометр в фоновом потоке
            t = threading.Thread(target=accel_loop, daemon=True)
            t.start()
            while True:
                time.sleep(0.05)
        else:
            with sd.InputStream(
                samplerate=SAMPLE_RATE,
                blocksize=MIC_BLOCK_SIZE,
                channels=MIC_CHANNELS,
                dtype="float32",
                callback=audio_callback,
            ):
                while True:
                    time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n\nСаёнара! 👋")
        if _imu is not None:
            try:
                _imu.stop()
            except Exception:
                pass
    except Exception as e:
        print(f"\nОшибка: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
