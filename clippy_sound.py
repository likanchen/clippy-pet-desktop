# -*- coding: utf-8 -*-
"""提示音 WAV 合成（纯逻辑，无 Tk 依赖）。"""
import logging
import math
import os
import struct
import wave

logger = logging.getLogger("clippy_pet")


def ensure_sound_wav(key, tones, sounds_dir, volume=100):
    """按需合成 WAV 并缓存（文件名含音量版本）；失败返回 None。
    tones: {key: [(freq_hz, dur_s), ...]}，freq<=0 表示静音间隔。"""
    if key not in tones:
        return None
    vol = max(0, min(100, int(volume)))
    try:
        path = os.path.join(sounds_dir, "%s_v3_%d.wav" % (key, vol))
        if os.path.exists(path):
            return path
        rate = 22050
        frames = bytearray()
        gain = 0.6 * (vol / 100.0)
        for freq, dur in tones[key]:
            for i in range(int(round(rate * dur))):
                t = i / rate
                if freq <= 0.0:
                    s = 0.0                     # 静音间隔
                else:
                    # attack(5ms) + 指数衰减 + release(尾端淡出)，消除首尾爆音
                    attack = min(1.0, t / 0.005)
                    release = min(1.0, max(0.0, (dur - t) / 0.01))
                    env = gain * math.exp(-3.0 * t / dur) * attack * release
                    s = env * math.sin(2 * math.pi * freq * t)
                frames += struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767))
        os.makedirs(sounds_dir, exist_ok=True)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
        return path
    except Exception:
        logger.exception("Cannot synthesize sound: %s", key)
        return None
