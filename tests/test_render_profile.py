#!/usr/bin/env python3
"""Unit & boundary verification suite for Constructivist AI Profile generator."""
from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import render_profile as rp  # noqa: E402


def sample_stats(owner: str = "ada-lovelace") -> dict:
    return {
        "source": "graphql",
        "owner": owner,
        "bio": "Analytical Engines // Symbolic Computation",
        "followers": 1240,
        "own_repos": 18,
        "stars": 4820,
        "total_forks": 310,
        "created_year": "2017",
        "year_contributions": 1492,
        "current_streak": 21,
        "max_day": 19,
        "topics": ["COMPILERS", "GRAPHICS", "SIMULATION", "RUST"],
        "languages": [["Rust", 420000], ["Python", 310000], ["TypeScript", 140000], ["C", 90000], ["GLSL", 40000]],
        "weeks": [{"contributionDays": [{"contributionCount": (w + d) % 7} for d in range(7)]} for w in range(53)],
        "top_repos": [
            {
                "name": owner,  # Same-name profile repo MUST be filtered out of Plate II!
                "stars": 500,
                "forks": 12,
                "pushed_at": "2026-12-25",
                "language": "Markdown",
                "description": "Profile repository",
                "topics": [],
            },
            {
                "name": "analytical-vector-kernel",
                "stars": 3200,
                "forks": 210,
                "pushed_at": "2026-12-20",
                "language": "Rust",
                "description": "High-throughput SIMD analytical geometry kernel.",
                "topics": ["SIMD", "GEOMETRY"],
            },
            {
                "name": "flow-field-polymorphism-ultra-long-repository-identifier-stress-check",
                "stars": 980,
                "forks": 64,
                "pushed_at": "2026-11-12",
                "language": "TypeScript",
                "description": "多尺度各向异性流场纹理与空间矢量符号渲染管线（中文按需转曲测试）。",
                "topics": ["WEBGPU", "GIS"],
            },
        ],
    }


class RenderProfileTests(unittest.TestCase):
    def test_excludes_profile_repo_and_validates_xml(self) -> None:
        st = sample_stats("ada-lovelace")
        svg = rp.build_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 25), rp.ProfileConfig())
        root = ET.fromstring(svg)
        self.assertEqual(root.attrib["viewBox"], "0 0 1040 430")
        self.assertNotIn("???", svg)
        # Global account-centric text invariant: no character meta-titles or repo-topic tag dumps
        self.assertIn("ada-lovelace // GitHub Profile", svg)
        self.assertNotIn("01 · GEMINI", svg)
        self.assertNotIn("IRIDESCENT CONSTRUCTIVISM", svg)

    def test_signature_svg_680x180_tier_b_animated_and_static_modes(self) -> None:
        st = sample_stats("ada-lovelace")
        cfg = rp.ProfileConfig()
        anim_svg = rp.build_signature_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg)
        root = ET.fromstring(anim_svg)
        self.assertEqual(root.attrib["width"], "680")
        self.assertEqual(root.attrib["height"], "180")
        self.assertEqual(root.attrib["viewBox"], "0 0 680 180")
        self.assertLessEqual(int(root.attrib["width"]), 700)
        self.assertLessEqual(int(root.attrib["height"]), 220)
        # Tier-B 3-act Follow-Cam animated SVG + auto/dark theme invariants
        self.assertIn("@keyframes", anim_svg)
        self.assertIn("prefers-reduced-motion", anim_svg)
        self.assertIn("prefers-color-scheme: dark", anim_svg)
        self.assertIn("--sc-bg:#121124", anim_svg)
        self.assertIn("sig_sv1_00", anim_svg)
        self.assertIn("sig_sv2_07", anim_svg)
        self.assertIn("sig_sv3_07", anim_svg)
        self.assertNotIn("01 · GEMINI", anim_svg)
        self.assertNotIn("CAM 0", anim_svg)
        self.assertNotIn("OPERATOR", anim_svg)
        self.assertLess(len(anim_svg.encode("utf-8")), 620_000)

        dark_svg = rp.build_signature_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg, signature_theme="dark")
        ET.fromstring(dark_svg)
        self.assertNotIn("prefers-color-scheme", dark_svg)
        self.assertIn("--sc-bg:#121124", dark_svg)
        with self.assertRaises(ValueError):
            rp.build_signature_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg, signature_theme="neon")

        # Explicit single-act static mode (--signature-pose 1..3) omits transition cels
        for p_idx in (1, 2, 3):
            s_static = rp.build_signature_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg, pose_override=p_idx)
            ET.fromstring(s_static)
            self.assertNotIn("@keyframes", s_static)
            self.assertNotIn("sig_sv1_00", s_static)
            self.assertLess(len(s_static.encode("utf-8")), 120_000)

        # Boundary guard: .gif extension MUST be rejected; .svg and raster snapshots succeed
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                rp.write_signature_output(anim_svg, Path(td) / "bad.gif")
            svg_out = Path(td) / "sig.svg"
            rp.write_signature_output(anim_svg, svg_out)
            self.assertTrue(svg_out.is_file())
            if rp._find_headless_browser() is not None:
                png_out = Path(td) / "sig.png"
                webp_out = Path(td) / "sig.webp"
                rp.write_signature_output(anim_svg, png_out)
                rp.write_signature_output(anim_svg, webp_out)
                self.assertGreater(png_out.stat().st_size, 1000)
                self.assertGreater(webp_out.stat().st_size, 1000)
                # Verify PNG header dimensions == 680 x 180
                hdr = png_out.read_bytes()[:24]
                self.assertEqual(hdr[:8], b"\x89PNG\r\n\x1a\n")
                w_px = int.from_bytes(hdr[16:20], "big")
                h_px = int.from_bytes(hdr[20:24], "big")
                self.assertEqual((w_px, h_px), (680, 180))

    def test_custom_wordmark_token_substitution(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            (td_p / "wm.svg").write_text(
                '<polygon points="0,-60 40,-60 20,0" fill="{{ACCENT}}"/><rect width="20" height="20" fill="{{PRIMARY}}"/>',
                encoding="utf-8",
            )
            (td_p / "profile.toml").write_text(
                'wordmark_svg = "wm.svg"\nribbons = ["CUSTOM ONE", "CUSTOM TWO"]\ncharacter = "01_gemini"\n',
                encoding="utf-8",
            )
            cfg = rp.load_profile_config(td_p / "profile.toml")
            self.assertEqual(cfg.character, "01_gemini")
            svg = rp.build_svg("any-user", "01_gemini", sample_stats("any-user"), dt.date(2026, 12, 25), cfg)
            self.assertIn("#B166FF", svg)
            self.assertNotIn("{{ACCENT}}", svg)

    def test_org_contributed_public_repos_merged_and_unrelated_filtered(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            p_cfg = Path(td) / "profile.toml"
            p_cfg.write_text('orgs = ["world-in-progress"]\n', encoding="utf-8")
            cfg = rp.load_profile_config(p_cfg)
            self.assertEqual(cfg.orgs, ("world-in-progress",))

            bad_cfg = Path(td) / "bad_org.toml"
            bad_cfg.write_text('orgs = ["invalid/org!"]\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                rp.load_profile_config(bad_cfg)

        fake_graphql = {
            "data": {
                "user": {
                    "login": "ada-lovelace",
                    "name": "Ada",
                    "bio": "Analytical Engines",
                    "createdAt": "2018-01-01T00:00:00Z",
                    "followers": {"totalCount": 42},
                    "contributionsCollection": {"contributionCalendar": {"totalContributions": 500, "weeks": []}},
                    "repositories": {
                        "totalCount": 2,
                        "nodes": [
                            {
                                "name": "ada-lovelace",
                                "nameWithOwner": "ada-lovelace/ada-lovelace",
                                "isPrivate": False,
                                "isFork": False,
                                "owner": {"login": "ada-lovelace"},
                                "description": "Profile",
                                "stargazerCount": 1,
                                "forkCount": 0,
                                "pushedAt": "2026-12-26",
                                "primaryLanguage": {"name": "Markdown"},
                                "repositoryTopics": {"nodes": []},
                                "languages": {"edges": []},
                            },
                            {
                                "name": "personal-engine",
                                "nameWithOwner": "ada-lovelace/personal-engine",
                                "isPrivate": False,
                                "isFork": False,
                                "owner": {"login": "ada-lovelace"},
                                "description": "Personal engine",
                                "stargazerCount": 30,
                                "forkCount": 5,
                                "pushedAt": "2026-12-25",
                                "primaryLanguage": {"name": "Python"},
                                "repositoryTopics": {"nodes": []},
                                "languages": {"edges": [{"size": 10000, "node": {"name": "Python"}}]},
                            },
                        ],
                    },
                    "contributedTop": {
                        "nodes": [
                            # Member org contributed repo -> MUST be included as org/repo!
                            {
                                "name": "c-two",
                                "nameWithOwner": "world-in-progress/c-two",
                                "isPrivate": False,
                                "isFork": False,
                                "owner": {"login": "world-in-progress"},
                                "description": "Distributed spatial runtime",
                                "stargazerCount": 6,
                                "forkCount": 1,
                                "pushedAt": "2026-12-25",
                                "primaryLanguage": {"name": "Rust"},
                                "repositoryTopics": {"nodes": []},
                                "languages": {"edges": [{"size": 25000, "node": {"name": "Rust"}}]},
                            },
                            # Non-member external org PR (e.g. torvalds/linux) -> MUST NOT hijack stars/languages!
                            {
                                "name": "linux",
                                "nameWithOwner": "torvalds/linux",
                                "isPrivate": False,
                                "isFork": False,
                                "owner": {"login": "torvalds"},
                                "description": "Kernel",
                                "stargazerCount": 180000,
                                "forkCount": 50000,
                                "pushedAt": "2026-12-26",
                                "primaryLanguage": {"name": "C"},
                                "repositoryTopics": {"nodes": []},
                                "languages": {"edges": [{"size": 9999999, "node": {"name": "C"}}]},
                            },
                            # Private org repo -> MUST NEVER leak onto public profile!
                            {
                                "name": "secret-lab",
                                "nameWithOwner": "world-in-progress/secret-lab",
                                "isPrivate": True,
                                "isFork": False,
                                "owner": {"login": "world-in-progress"},
                                "description": "Secret",
                                "stargazerCount": 99,
                                "forkCount": 9,
                                "pushedAt": "2026-12-26",
                                "primaryLanguage": {"name": "Go"},
                                "repositoryTopics": {"nodes": []},
                                "languages": {"edges": [{"size": 50000, "node": {"name": "Go"}}]},
                            },
                        ]
                    },
                    "contributedRecent": {"nodes": []},
                }
            }
        }

        def fake_http_json(url: str, token: str | None = None, payload: dict | None = None):
            if url.endswith("/graphql"):
                return fake_graphql
            if "/users/ada-lovelace/orgs" in url:
                return [{"login": "world-in-progress"}]
            if "/orgs/world-in-progress/repos" in url:
                return []
            return []

        with (
            mock.patch.object(rp, "_http_json", side_effect=fake_http_json),
            mock.patch.object(rp, "fetch_public_contribution_calendar", return_value=None),
        ):
            st = rp.fetch_github_stats("ada-lovelace", token="ghs_dummy")

        self.assertEqual(st["own_repos"], 3)  # 2 personal + 1 contributed public member-org repo
        self.assertEqual(st["stars"], 37)     # 1 + 30 + 6 (excludes torvalds/linux 180k & secret-lab 99)
        self.assertEqual(st["total_forks"], 6)
        self.assertEqual([r["name"] for r in st["top_repos"]], ["personal-engine", "world-in-progress/c-two"])
        self.assertEqual(st["languages"][0][0], "Rust")
        self.assertNotIn("secret-lab", str(st))
        self.assertNotIn("linux", str(st))

    def test_unknown_config_key_rejected_at_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.toml"
            p.write_text('typo_key = "oops"\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                rp.load_profile_config(p)

    def test_long_39_char_github_username_renders_cleanly(self) -> None:
        long_user = "a" * 39
        svg = rp.build_svg(long_user, "01_gemini", sample_stats(long_user), dt.date(2026, 12, 25), rp.ProfileConfig())
        ET.fromstring(svg)

    def test_shift_svg_path_preserves_cubic_bezier_c_commands(self) -> None:
        shifted = rp.shift_svg_path_x("M10 -20C15 -25 25 -30 30 -20L40 0H50V-10Z", 100.0)
        self.assertEqual(shifted, "M110 -20C115 -25 125 -30 130 -20L140 0H150V-10Z")

    def test_mirrored_plate2_gemini_builds_valid_xml(self) -> None:
        import re
        st = sample_stats("ada-lovelace")
        svg = rp.build_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 25), rp.ProfileConfig())
        root = ET.fromstring(svg)
        self.assertEqual(root.attrib["viewBox"], "0 0 1040 430")
        self.assertNotIn("???", svg)
        self.assertIn("cel_v2_19", svg)  # 60-cel (20x3) high-fluidity pipeline active on 01_gemini!
        self.assertIn("15000ms", svg)    # 2-koma anime rhythm (1.40s/transition, 15.0s cycle)!
        # All 4 repository left accent bars (width="4.5" height="58") on mirrored Plate II MUST share identical x!
        bar_xs = re.findall(r'<rect x="([0-9.]+)" y="[0-9.]+" width="4\.5" height="58"', svg)
        self.assertEqual(len(bar_xs), 4)
        self.assertEqual(len(set(bar_xs)), 1, f"Mirrored Plate II repo bars misaligned: {bar_xs}")

    def test_static_plate_omits_transition_cels(self) -> None:
        st = sample_stats("ada-lovelace")
        svg_sp = rp.build_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 25), rp.ProfileConfig(), static_plate=2)
        ET.fromstring(svg_sp)
        self.assertNotIn("cel_v1_00", svg_sp)

    def test_parse_public_contributions_html_and_1y_cadence_no_24w(self) -> None:
        cells = []
        tips = []
        start = dt.date(2026, 1, 4)  # Sunday
        for w in range(8):
            for r in range(7):
                d = start + dt.timedelta(days=w * 7 + r)
                cnt = (w * 3 + r) % 5
                lv = 0 if cnt == 0 else min(4, cnt)
                cid = f"contribution-day-component-{r}-{w}"
                cells.append(
                    f'<td id="{cid}" data-date="{d.isoformat()}" data-level="{lv}" class="ContributionCalendar-day"></td>'
                )
                tips.append(
                    f'<tool-tip for="{cid}">{"No" if cnt == 0 else f"<strong>{cnt}</strong>"} contributions on {d.isoformat()}.</tool-tip>'
                )
        html = "<h2>123 contributions in the last year</h2>" + "".join(cells) + "".join(tips)
        parsed = rp.parse_public_contributions_html(html)
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(len(parsed["weeks"]), 8)
        expected_total = sum((w * 3 + r) % 5 for w in range(8) for r in range(7))
        self.assertEqual(parsed["year_contributions"], expected_total)

        grid, label, c1, c2, c3 = rp.build_1y_cadence(parsed, dt.date(2026, 12, 25))
        self.assertEqual(len(grid), 53)
        self.assertEqual(label, f"COMMITS // {expected_total:,}")
        self.assertNotIn("24W", label)
        self.assertTrue(c1.startswith("ACTIVE "))
        self.assertTrue(c2.startswith("STREAK "))
        self.assertTrue(c3.startswith("PEAK "))

    def test_constant_zoom_director_camera_stays_locked_when_grounded(self) -> None:
        try:
            import numpy as np
            import extract_2k_transitions as ext
        except ImportError:
            self.skipTest("Optional offline cel-baking dependencies (numpy/cv2) not installed")

        # Synthetic 2560x1440 #00EF00 green stage with character standing at y=460..1380
        f_ground = np.zeros((1440, 2560, 3), dtype=np.uint8)
        f_ground[:, :, 1] = 239
        f_ground[460:1380, 1180:1380] = [60, 75, 200]

        # Mid-air jump frame: character jumps up by 240px -> y=220..1140
        f_air = np.zeros((1440, 2560, 3), dtype=np.uint8)
        f_air[:, :, 1] = 239
        f_air[220:1140, 1180:1380] = [60, 75, 200]

        frames = [f_ground, f_ground, f_air, f_ground, f_ground]
        vys = ext.compute_constant_zoom_cam_y0(frames, [1, 2, 3], cam_y0_rest=450)
        self.assertEqual(len(vys), 3)
        self.assertLess(vys[1], 450)  # Airborne frame smoothly tilts camera upward
        self.assertEqual(vys[0], vys[2])  # Symmetric smooth return to rest


if __name__ == "__main__":
    unittest.main()
