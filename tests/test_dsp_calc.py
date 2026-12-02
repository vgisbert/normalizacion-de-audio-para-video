"""Pruebas unitarias para el cálculo DSP de ganancias y balance L/R."""

from __future__ import annotations

import unittest

from src.core.dsp_calc import compute_gain_plan
from src.core.models import ChannelStats, NormalizationMode
from src.core.pipeline import (
    parse_astats_stderr,
    parse_ebur128_channels,
    parse_ebur128_integrated,
)


class TestDspCalc(unittest.TestCase):
    """Pruebas del cálculo de pico (-1 dB) y diferencia RMS (-15 dB) sobre canal L."""

    def test_excel_example_from_specification(self) -> None:
        """Verifica el caso real del Excel adjunto: RMS L=-36.175, RMS R=-25.315 -> L=-4.12 dB."""
        stats = ChannelStats(
            left_peak_db=-12.360,
            right_peak_db=-1.020,
            left_rms_db=-36.175,
            right_rms_db=-25.315,
        )
        plan = compute_gain_plan(stats, peak_target_db=-1.0, rms_diff_db=-15.0)
        self.assertAlmostEqual(plan.right_gain_db, 0.02, places=2)
        self.assertAlmostEqual(plan.right_rms_after_norm_db, -25.295, places=3)
        self.assertAlmostEqual(plan.left_target_rms_db, -40.295, places=3)
        self.assertAlmostEqual(plan.left_gain_db, -4.12, places=2)
        self.assertFalse(plan.clipping_risk_left)

    def test_sample_mov_values_and_clipping_flag(self) -> None:
        """Verifica el cálculo para los valores medidos en el .mov y detección de riesgo de clipping."""
        stats = ChannelStats(
            left_peak_db=-16.08,
            right_peak_db=-8.79,
            left_rms_db=-45.38,
            right_rms_db=-30.81,
        )
        plan = compute_gain_plan(stats)
        self.assertAlmostEqual(plan.right_gain_db, 7.79, places=2)
        self.assertAlmostEqual(plan.left_gain_db, 7.36, places=2)
        self.assertFalse(plan.clipping_risk_left)

        hot_left = ChannelStats(
            left_peak_db=-3.0,
            right_peak_db=-10.0,
            left_rms_db=-48.0,
            right_rms_db=-25.0,
        )
        hot_plan = compute_gain_plan(hot_left)
        self.assertTrue(hot_plan.clipping_risk_left)

    def test_mono_and_silence_handling(self) -> None:
        """En modo mono solo ajusta R; ante silencio (-inf) devuelve ganancia segura 0 dB."""
        mono_stats = ChannelStats(
            left_peak_db=None,
            right_peak_db=-4.5,
            left_rms_db=None,
            right_rms_db=-26.0,
        )
        mono_plan = compute_gain_plan(mono_stats, mono_mode=True)
        self.assertAlmostEqual(mono_plan.right_gain_db, 3.5, places=2)
        self.assertEqual(mono_plan.left_gain_db, 0.0)

        silent = ChannelStats(
            left_peak_db=float("-inf"),
            right_peak_db=float("-inf"),
            left_rms_db=float("-inf"),
            right_rms_db=float("-inf"),
        )
        silent_plan = compute_gain_plan(silent)
        self.assertEqual(silent_plan.right_gain_db, 0.0)
        self.assertEqual(silent_plan.left_gain_db, 0.0)

    def test_parse_astats_stderr_ignores_overall(self) -> None:
        """Comprueba que `Overall` no sobrescribe las métricas del canal 2."""
        sample = """
[Parsed_astats_2 @ 000001] Channel: 1
[Parsed_astats_2 @ 000001] Peak level dB: -16.080538
[Parsed_astats_2 @ 000001] RMS level dB: -45.377615
[Parsed_astats_2 @ 000001] Channel: 2
[Parsed_astats_2 @ 000001] Peak level dB: -8.792282
[Parsed_astats_2 @ 000001] RMS level dB: -30.807840
[Parsed_astats_2 @ 000001] Overall
[Parsed_astats_2 @ 000001] Peak level dB: -8.792282
[Parsed_astats_2 @ 000001] RMS level dB: -33.669089
"""
        parsed = parse_astats_stderr(sample)
        self.assertAlmostEqual(parsed.left_peak_db or 0.0, -16.080538, places=4)
        self.assertAlmostEqual(parsed.right_peak_db, -8.792282, places=4)
        self.assertAlmostEqual(parsed.left_rms_db or 0.0, -45.377615, places=4)
        self.assertAlmostEqual(parsed.right_rms_db, -30.807840, places=4)

    def test_lufs_mode_gain_plan_and_ebur128_parser(self) -> None:
        """Verifica el parseo de `ebur128` y el cálculo de ganancia en modo EBU R128."""
        sample_ebu = """
[Parsed_ebur128_3 @ 000001] Summary:

  Integrated loudness:
    I:         -26.8 LUFS
    Threshold: -37.2 LUFS
"""
        lufs = parse_ebur128_integrated(sample_ebu)
        self.assertAlmostEqual(lufs or 0.0, -26.8, places=2)

        stats = ChannelStats(
            left_peak_db=-13.18,
            right_peak_db=-4.61,
            left_rms_db=-39.39,
            right_rms_db=-27.27,
            right_lufs=lufs,
        )
        plan = compute_gain_plan(
            stats,
            normalization_mode=NormalizationMode.LUFS,
            lufs_target=-16.0,
        )
        self.assertAlmostEqual(plan.right_gain_db, 10.8, places=2)
        self.assertAlmostEqual(plan.right_rms_after_norm_db, -16.47, places=2)
        self.assertAlmostEqual(plan.left_target_rms_db, -31.47, places=2)
        self.assertAlmostEqual(plan.left_gain_db, 7.92, places=2)

        custom_diff_plan = compute_gain_plan(stats, rms_diff_db=-12.0)
        self.assertAlmostEqual(custom_diff_plan.left_gain_db, 3.73, places=2)

    def test_equal_lr_processes_left_like_right_in_lufs_and_peak(self) -> None:
        """Con equal_lr=True, L se normaliza igual que R en LUFS y en Pico."""
        stats = ChannelStats(
            left_peak_db=-8.0,
            right_peak_db=-4.0,
            left_rms_db=-32.0,
            right_rms_db=-26.0,
            right_lufs=-24.0,
            left_lufs=-28.0,
        )
        lufs_plan = compute_gain_plan(
            stats,
            normalization_mode=NormalizationMode.LUFS,
            lufs_target=-16.0,
            equal_lr=True,
        )
        self.assertAlmostEqual(lufs_plan.right_gain_db, 8.0, places=2)
        self.assertAlmostEqual(lufs_plan.left_gain_db, 12.0, places=2)
        self.assertAlmostEqual(lufs_plan.left_target_rms_db, -20.0, places=2)
        self.assertFalse(lufs_plan.clipping_risk_left)

        peak_plan = compute_gain_plan(
            stats,
            peak_target_db=-1.0,
            normalization_mode=NormalizationMode.PEAK,
            equal_lr=True,
        )
        self.assertAlmostEqual(peak_plan.right_gain_db, 3.0, places=2)
        self.assertAlmostEqual(peak_plan.left_gain_db, 7.0, places=2)
        self.assertFalse(peak_plan.clipping_risk_left)

    def test_parse_ebur128_channels_independent_order(self) -> None:
        """Verifica extracción de ebur128@lufs_l y ebur128@lufs_r sin depender del orden."""
        stderr = """
[Parsed_astats_1 @ 000001] Channel: 1
[Parsed_astats_1 @ 000001] Peak level dB: -6.0
[Parsed_astats_1 @ 000001] RMS level dB: -22.0
[Parsed_astats_1 @ 000001] Channel: 2
[Parsed_astats_1 @ 000001] Peak level dB: -4.0
[Parsed_astats_1 @ 000001] RMS level dB: -20.0
[Parsed_astats_1 @ 000001] Overall
[ebur128@lufs_r @ 000002] Summary:
  Integrated loudness:
    I:         -21.2 LUFS
[ebur128@lufs_l @ 000003] Summary:
  Integrated loudness:
    I:         -29.7 LUFS
"""
        left_lufs, right_lufs = parse_ebur128_channels(stderr)
        self.assertAlmostEqual(left_lufs or 0.0, -29.7, places=2)
        self.assertAlmostEqual(right_lufs or 0.0, -21.2, places=2)

        parsed = parse_astats_stderr(stderr)
        self.assertAlmostEqual(parsed.left_lufs or 0.0, -29.7, places=2)
        self.assertAlmostEqual(parsed.right_lufs or 0.0, -21.2, places=2)


if __name__ == "__main__":
    unittest.main()
