"""Cálculo DSP de ganancias de normalización (Pico o EBU R128 LUFS) y balance RMS (L/R).

Fórmula verificada frente a las capturas de Excel y Sound Forge de la especificación:
1. Normalización del canal R (idioma objetivo):
   - Modo Clásico (Pico): right_gain_db = peak_target_db - stats.right_peak_db
   - Modo Loudness (EBU R128): right_gain_db = lufs_target - stats.right_lufs
2. RMS esperado de R tras normalizar:
       right_rms_after_norm_db = stats.right_rms_db + right_gain_db
3. Objetivo RMS del canal L (inglés) a -15 dB respecto a R:
       left_target_rms_db = right_rms_after_norm_db + rms_diff_db
4. Ajuste de volumen a aplicar al canal izquierdo (L):
       left_gain_db = left_target_rms_db - stats.left_rms_db
"""

from __future__ import annotations

import math

from src.config import (
    DEFAULT_CHANNEL_RMS_DIFF_DB,
    DEFAULT_LIMITER_CEILING_DB,
    DEFAULT_LUFS_TARGET,
    DEFAULT_PEAK_TARGET_DB,
)
from src.core.models import ChannelStats, GainPlan, NormalizationMode


def compute_gain_plan(
    stats: ChannelStats,
    peak_target_db: float = DEFAULT_PEAK_TARGET_DB,
    rms_diff_db: float = DEFAULT_CHANNEL_RMS_DIFF_DB,
    limiter_ceiling_db: float = DEFAULT_LIMITER_CEILING_DB,
    mono_mode: bool = False,
    normalization_mode: NormalizationMode = NormalizationMode.PEAK,
    lufs_target: float = DEFAULT_LUFS_TARGET,
    equal_lr: bool = False,
) -> GainPlan:
    """Calcula las ganancias en dB para los canales R (objetivo) y L (inglés o igual a R)."""
    if (
        normalization_mode == NormalizationMode.LUFS
        and stats.right_lufs is not None
        and math.isfinite(stats.right_lufs)
    ):
        right_gain_db = lufs_target - stats.right_lufs
    elif math.isfinite(stats.right_peak_db):
        right_gain_db = peak_target_db - stats.right_peak_db
    else:
        right_gain_db = 0.0

    if math.isfinite(stats.right_rms_db):
        right_rms_after_norm_db = stats.right_rms_db + right_gain_db
    else:
        right_rms_after_norm_db = -120.0

    left_target_rms_db = right_rms_after_norm_db + rms_diff_db

    if mono_mode or stats.left_rms_db is None or not math.isfinite(stats.left_rms_db):
        return GainPlan(
            right_gain_db=round(right_gain_db, 4),
            left_gain_db=0.0,
            right_rms_after_norm_db=round(right_rms_after_norm_db, 4),
            left_target_rms_db=round(left_target_rms_db, 4),
            clipping_risk_left=False,
        )

    if equal_lr:
        if (
            normalization_mode == NormalizationMode.LUFS
            and stats.left_lufs is not None
            and math.isfinite(stats.left_lufs)
        ):
            left_gain_db = lufs_target - stats.left_lufs
        elif stats.left_peak_db is not None and math.isfinite(stats.left_peak_db):
            left_gain_db = peak_target_db - stats.left_peak_db
        else:
            left_gain_db = 0.0
        left_target_rms_db = (
            stats.left_rms_db + left_gain_db
            if math.isfinite(stats.left_rms_db)
            else right_rms_after_norm_db
        )
        return GainPlan(
            right_gain_db=round(right_gain_db, 4),
            left_gain_db=round(left_gain_db, 4),
            right_rms_after_norm_db=round(right_rms_after_norm_db, 4),
            left_target_rms_db=round(left_target_rms_db, 4),
            clipping_risk_left=False,
        )

    left_gain_db = left_target_rms_db - stats.left_rms_db
    clipping_risk_left = (
        stats.left_peak_db is not None
        and math.isfinite(stats.left_peak_db)
        and (stats.left_peak_db + left_gain_db) > limiter_ceiling_db
    )

    return GainPlan(
        right_gain_db=round(right_gain_db, 4),
        left_gain_db=round(left_gain_db, 4),
        right_rms_after_norm_db=round(right_rms_after_norm_db, 4),
        left_target_rms_db=round(left_target_rms_db, 4),
        clipping_risk_left=clipping_risk_left,
    )
