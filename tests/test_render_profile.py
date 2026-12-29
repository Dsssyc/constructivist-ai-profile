#!/usr/bin/env python3
"""Unit & boundary verification suite for Constructivist AI Profile generator."""
from __future__ import annotations

import datetime as dt
import re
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
        self.assertIn("sig_s1_i0", anim_svg)
        self.assertIn("svis_s2_i2", anim_svg)
        self.assertIn("svis_s3_i2", anim_svg)
        self.assertIn("@keyframes svis_s1_i0", anim_svg)
        self.assertNotIn("01 · GEMINI", anim_svg)
        self.assertNotIn("CAM 0", anim_svg)
        self.assertNotIn("OPERATOR", anim_svg)
        self.assertLess(len(anim_svg.encode("utf-8")), 800_000)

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
            self.assertNotIn("sig_s1_i0", s_static)
            self.assertNotIn("svis_s2_i2", s_static)
            self.assertNotIn("svis_s3_i2", s_static)
            self.assertLess(len(s_static.encode("utf-8")), 150_000)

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

            # A counter, a second letter starting with relative m, a dot over a stem,
            # and three separate elements. Transforms must be applied before clustering.
            cfg.wordmark_svg_content = (
                '<g transform="translate(10 0)" fill="{{PRIMARY}}">'
                '<path fill-rule="evenodd" d="M0 0V-60H50V0ZM10-10H40V-50H10Z m50 10v-60h40V0Z"/>'
                '<g transform="scale(2)"><rect x="55" y="-20" width="7" height="20"/>'
                '<circle cx="58" cy="-26" r="3"/></g></g>'
                '<polygon fill="{{ACCENT}}" points="146,0 158,-60 172,0"/>'
                '<path d="M180 0Q198-70 208 0ZM218 0H240V-50Z"/>'
            )
            identity = rp.build_identity_signature_svg("any-user", "01_gemini", cfg)
            mark = ET.fromstring(identity).find('.//*[@class="mark"]')
            self.assertIsNotNone(mark)
            assert mark is not None
            self.assertEqual(len(mark), 6)
            first = mark[0].find(".//{*}path")
            assert first is not None
            self.assertEqual(first.get("fill-rule"), "evenodd")
            self.assertEqual(first.attrib["d"].count("M"), 2)
            self.assertIn("M60 0v-60", identity)
            self.assertIsNotNone(mark[2].find(".//{*}circle"))
            self.assertIsNotNone(mark[2].find(".//{*}rect"))
            self.assertNotIn("{{", ET.tostring(mark, encoding="unicode"))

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
        handle = "abcdefghijklmnopqrstuvwxyz0123456789xyz"
        compact = rp.build_identity_signature_svg(handle, "01_gemini", rp.ProfileConfig())
        mark = ET.fromstring(compact).find('.//*[@class="mark"]')
        assert mark is not None
        self.assertTrue(6 <= len(mark) <= 10)
        self.assertEqual(len(mark.findall(".//{*}use")), len(handle), "a long handle must not be ellipsized")
        self.assertLessEqual(len(compact.encode()), 200_000)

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
        self.assertLess(len(svg.encode("utf-8")), 9.5 * 1024**2)
        transitions = ((20, 216, 300), (20, 516, 600), (26, 800, 900))
        cels = {el.get("id"): el for el in root.iter("{http://www.w3.org/2000/svg}image")}
        for act, (count, _, _) in enumerate(transitions, 1):
            expected = {f"cel_v{act}_{ci:02d}" for ci in range(count)}
            self.assertEqual({k for k in cels if k and k.startswith(f"cel_v{act}_")}, expected)
            if act == 3:
                for key in expected:
                    self.assertGreaterEqual(int(cels[key].attrib["y"]), 5, key)
        # Read every visibility stop, including the hidden stops between adjacent cels.
        char_kfs = {}
        for m_kf in re.finditer(r"@keyframes\s+(vis_(?:p[123](?:_i\d+)?|v[123]_\d+))\s*\{([^\n]+)\}", svg):
            evs = [(float(p), st) for p, st in re.findall(r"([0-9.]+)%\s*\{\s*visibility:\s*(visible|hidden)", m_kf.group(2))]
            char_kfs[m_kf.group(1)] = evs
        self.assertEqual(len(char_kfs), 3 + 8 + sum(count for count, _, _ in transitions))
        # Mirrored Plate II (`plate2_side == "right"`) MUST sweep wipeP2 Left-to-Right with staged dark-stage pause & star escape chase!
        self.assertIn(".bg-p2 { clip-path: polygon(-28% 0%, -28% 0%, -16% 100%, -16% 100%); }", svg)
        self.assertIn("polygon(-28% 0%, 47.92% 0%, 59.92% 100%, -16% 100%)", svg)
        self.assertIn("polygon(-28% 0%, 118% 0%, 130% 100%, -16% 100%)", svg)
        self.assertIn("translate(-326.00px, 154.00px)", svg)
        timeline = []
        for tick in range(900):
            pct = (tick + 0.5) / 9.0
            active = []
            for k_name, evs in char_kfs.items():
                cur_st = "hidden"
                for ep, est in evs:
                    if ep <= pct:
                        cur_st = est
                    else:
                        break
                if cur_st == "visible":
                    active.append(k_name)
            self.assertEqual(len(active), 1, f"Expected strictly 1 visible character layer at {pct:.3f}%, got {active}")
            timeline.append(active[0])
        for act, (count, start, end) in enumerate(transitions, 1):
            ticks = [i for i, key in enumerate(timeline) if key.startswith(f"vis_v{act}_")]
            self.assertEqual(ticks, list(range(start, end)))
            self.assertEqual(list(dict.fromkeys(timeline[start:end])), [f"vis_v{act}_{i:02d}" for i in range(count)])
        self.assertIn("cel_p1_i0", svg)
        self.assertIn("vis_p2_i2", svg)
        self.assertIn("vis_p3_i2", svg)
        self.assertIn("@keyframes vis_p1_i0", svg)
        # `.p2-reticle` MUST stay steadily visible across the entire Act II hold without blinking on `vis_p2` cel swaps!
        self.assertRegex(svg, r"\.p2-reticle\s*\{\s*animation:\s*vis_p2_hold\s")
        m_ret = re.search(r"@keyframes\s+vis_p2_hold\s*\{(.+?)\}\s*\n", svg)
        self.assertIsNotNone(m_ret)
        assert m_ret is not None
        self.assertEqual(m_ret.group(1).count("visibility: visible"), 1)
        # Landing into Act I MUST NOT stall on p1 longer than 260ms (<= 1.75% of 15,000ms cycle)!
        m_p1_kf = re.search(r"@keyframes\s+vis_p1\s*\{(.+?)\}\s*\n", svg)
        self.assertIsNotNone(m_p1_kf)
        assert m_p1_kf is not None
        p1_evs = [(float(p), st) for p, st in re.findall(r"([0-9.]+)%\s*\{\s*visibility:\s*(visible|hidden)", m_p1_kf.group(1))]
        self.assertEqual(p1_evs[0], (0.0, "visible"))
        self.assertLessEqual(p1_evs[1][0] * 150.0, 260.0, "Act I landing dwell too long (causes visible freeze!)")
        self.assertIn("15000ms", svg)
        # All 4 repository left accent bars (width="4.5" height="58") on mirrored Plate II MUST share identical x!
        bar_xs = re.findall(r'<rect x="([0-9.]+)" y="[0-9.]+" width="4\.5" height="58"', svg)
        self.assertEqual(len(bar_xs), 4)
        self.assertEqual(len(set(bar_xs)), 1, f"Mirrored Plate II repo bars misaligned: {bar_xs}")

    def test_static_plate_omits_transition_cels(self) -> None:
        st = sample_stats("ada-lovelace")
        for plate in (1, 2, 3):
            svg_sp = rp.build_svg(
                "ada-lovelace", "01_gemini", st, dt.date(2026, 12, 25), rp.ProfileConfig(), static_plate=plate
            )
            ET.fromstring(svg_sp)
            self.assertNotIn("cel_v1_00", svg_sp)
            self.assertNotIn("cel_p1_i0", svg_sp)
            self.assertNotIn("vis_p1_i0", svg_sp)
            self.assertNotIn("vis_p2_i2", svg_sp)
            self.assertNotIn("vis_p3_i2", svg_sp)

    def test_expand_hold_idle_ranges_ignores_zero_tail_and_merges_adjacent(self) -> None:
        ranges = rp._expand_hold_idle_ranges(
            [(0.0, 100.0), (300.0, 300.0)],
            "p1",
            [["p1", 1], ["p1_i0", 1], ["p1", 1]],
            2,
        )
        self.assertEqual(set(ranges), {"p1", "p1_i0"})
        self.assertAlmostEqual(ranges["p1"][0][0], 0.0, places=6)
        self.assertAlmostEqual(ranges["p1"][0][1], 100.0 / 6.0, places=6)
        # Adjacent master tails across the two cycles merge into one 33.33..66.67 span.
        self.assertEqual(len(ranges["p1"]), 3)
        self.assertAlmostEqual(ranges["p1"][1][0], 100.0 / 3.0, places=6)
        self.assertAlmostEqual(ranges["p1"][1][1], 200.0 / 3.0, places=6)
        self.assertAlmostEqual(ranges["p1"][2][1], 100.0, places=6)
        self.assertEqual(len(ranges["p1_i0"]), 2)
        mapped = rp._expand_hold_idle_ranges(
            [(0.0, 100.0)],
            "p1",
            [["p1", 1], ["p1_i0", 1]],
            1,
            key_map={"p1": "s1", "p1_i0": "s1_i0"},
        )
        self.assertEqual(set(mapped), {"s1", "s1_i0"})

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

    def test_eof_atomic_animation_boot_and_keyframe_bounds(self) -> None:
        import re

        st = sample_stats("ada-lovelace")
        cfg = rp.ProfileConfig()
        svgs = [
            ("main_banner", rp.build_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg)),
            ("daily_signature", rp.build_signature_svg("ada-lovelace", "01_gemini", st, dt.date(2026, 12, 26), cfg)),
            ("identity_signature", rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg, stats=st)),
        ]
        for label, svg in svgs:
            root = ET.fromstring(svg)
            children = list(root)
            style_indices = [i for i, el in enumerate(children) if el.tag.endswith("style")]
            self.assertEqual(len(style_indices), 2, f"{label}: expected top + EOF <style> blocks")
            # EOF <style> MUST be the very last child of <svg> so all animated <g> nodes exist before animation boot
            self.assertEqual(style_indices[-1], len(children) - 1, f"{label}: boot <style> must be last child of <svg>")

            top_css = children[style_indices[0]].text or ""
            boot_css = children[style_indices[-1]].text or ""
            self.assertNotIn("animation:", top_css, f"{label}: top <style> must not start per-node animations during XML streaming")
            self.assertIn("animation:", boot_css, f"{label}: EOF <style> must bind animations atomically")
            self.assertIn("prefers-reduced-motion", boot_css)

            # Every @keyframes percentage stop MUST lie strictly in [0, 100] and strictly increase within each rule
            for kf_m in re.finditer(r"@keyframes\s+([A-Za-z0-9_-]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", top_css):
                kf_name = kf_m.group(1)
                kf_body = kf_m.group(2)
                # Include both ends of grouped holds, excluding percentages inside declarations.
                selectors = re.sub(r"\{[^{}]*\}", "", kf_body)
                pcts = [float(p) for p in re.findall(r"(-?\d+(?:\.\d+)?)%", selectors)]
                self.assertGreaterEqual(len(pcts), 2, f"{label}/{kf_name}: too few keyframe stops")
                for p in pcts:
                    self.assertGreaterEqual(p, 0.0, f"{label}/{kf_name}: negative keyframe stop {p}%")
                    self.assertLessEqual(p, 100.0, f"{label}/{kf_name}: out-of-range keyframe stop {p}% > 100%")
                for a, b in zip(pcts, pcts[1:]):
                    self.assertLess(a, b, f"{label}/{kf_name}: non-increasing or duplicate keyframe stops {a}% -> {b}%")

    def test_identity_signature_dateless_compact_and_offline(self) -> None:
        import base64
        import subprocess

        # Keep both the outer SVG and the CSS stage inside the direct-upload subset.
        discourse_allowed_svg_tags = {
            "circle", "clipPath", "defs", "ellipse", "g", "line", "path", "polygon",
            "polyline", "rect", "style", "svg", "use",
        }

        def assert_survives_discourse_clean_svg(svg_str: str) -> None:
            r = ET.fromstring(svg_str)
            self.assertNotIn("<image", svg_str, "Discourse clean_svg! strips <image> tags; identity SVG must be 100% pure vector!")
            for el in r.iter():
                local_tag = el.tag.split("}")[-1]
                self.assertIn(local_tag, discourse_allowed_svg_tags, f"Tag <{local_tag}> would be stripped by Discourse clean_svg!")
                for attr_k, attr_v in el.attrib.items():
                    ak = attr_k.split("}")[-1]
                    self.assertFalse(ak.lower().startswith("on"), f"Event attribute {ak} forbidden")
                    if local_tag == "use" and ak in ("href", "xlink:href"):
                        self.assertTrue(attr_v.startswith("#"), f"<use href={attr_v!r}> would be stripped by Discourse clean_svg!")
            for stage in re.findall(r'data:image/svg\+xml;base64,([^"]+)', svg_str):
                assert_survives_discourse_clean_svg(base64.b64decode(stage).decode())

        cfg = rp.ProfileConfig(
            ribbons=("SPATIAL COMPUTING // FLOW VISUALIZATION", "MULTI-AGENT SYSTEMS // GRAPHICS"),
            character="01_gemini",
        )
        # Works with stats=None (zero GitHub API dependency when ribbons are configured!)
        id_svg = rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg)
        root = ET.fromstring(id_svg)
        self.assertEqual((root.attrib["width"], root.attrib["height"]), ("626", "174"))
        self.assertLessEqual(int(root.attrib["width"]), 700)
        self.assertLessEqual(int(root.attrib["height"]), 220)
        assert_survives_discourse_clean_svg(id_svg)
        size_bytes = len(id_svg.encode("utf-8"))
        # Nine unsplit hold/idle tiles and twelve roaming cels share this budget with the type.
        self.assertLessEqual(size_bytes, 200_000, f"Identity signature exceeds 200 KB ceiling: {size_bytes:,} bytes")
        # Full 3-act character animation retained via Discourse-safe root-<svg> multi-layer CSS background strips (zero <image> tags!)
        self.assertEqual(
            rp._round_svg_d("M4.1 -70H19.8V-40.5H49.7Z", 0),
            "M4 -70H20V-40H50Z",
            "ndigits=0 must never strip integer tens-place zeros from rounded path coordinates",
        )
        self.assertIn("@keyframes sig_bg", id_svg)
        self.assertNotIn("sigWing", id_svg)
        bodies = root.findall('.//*[@transform-origin]')
        self.assertTrue(6 <= sum(el.attrib["class"].startswith("g") for el in bodies) <= 10)
        self.assertEqual(sum(el.attrib["class"].startswith("r") for el in bodies), 4)
        self.assertEqual(sum(el.attrib["class"].startswith("t") for el in bodies), 4)
        self.assertTrue(8 <= len(root.findall('.//*[@class="dust"]')) <= 14)
        launches = []
        for body in bodies:
            name = body.attrib["class"]
            motion = re.search(rf"@keyframes {name}\{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}", root[0].text or "")
            self.assertIsNotNone(motion)
            assert motion is not None
            track = motion.group(1)
            self.assertNotIn("opacity", track)
            self.assertIn(f".{name}{{animation:{name} ", root[-1].text or "")
            if name.startswith("g"):
                launches.append(float(track.split("%")[0]))
            matrices = [list(map(float, m.split(","))) for m in re.findall(r"matrix\(([^)]+)\)", track)]
            self.assertTrue(any(abs(b) > .01 and abs(y) > 5 for _, b, _, _, _, y in matrices))
            for a, b, c, d, _, _ in matrices:
                self.assertAlmostEqual(a * d - b * c, 1.0, delta=.02, msg="squash and stretch must conserve area")
            holds = re.findall(r"([\d.]+)%,([\d.]+)%\{transform:translate\([^)]+\)\}", track)
            self.assertEqual(len(holds), 2)
            for start, end in holds:
                self.assertGreaterEqual((float(end) - float(start)) * 90, 2000, "keep two seconds of still reading time")
        self.assertTrue(all(a > b for a, b in zip(launches, launches[1:])), "the incoming pounce reaches the right edge first")
        self.assertIn("@keyframes sigStarEsc", id_svg)
        self.assertIn("@keyframes sigShA", id_svg)
        self.assertIn("@keyframes sigShB", id_svg)
        self.assertIn("@keyframes sigRotA", id_svg)
        self.assertIn("@keyframes sigRetIn", id_svg)
        self.assertNotIn("sigLead2", id_svg, "foreground shutters must not slice across the roaming character")
        self.assertNotIn("sigShut2", id_svg, "stage wipes belong in Layer 4 (--bg-st) behind the character")
        self.assertNotIn("sigAmb", id_svg, "single-group rigid sticker translation must be replaced by multi-DOF choreography")
        self.assertNotIn("svis-s1", id_svg, "act-indicator pips must be removed")
        self.assertIn("data:image/webp;base64,", id_svg)
        self.assertIn("data:image/svg+xml;base64,", id_svg)
        self.assertIn("background-position:", id_svg)
        top_css = list(root)[0].text or ""
        bg_decl = re.search(r"svg\{background-image:(.+?);background-repeat:", top_css, re.S)
        self.assertIsNotNone(bg_decl)
        assert bg_decl is not None
        bg_layers = bg_decl.group(1)
        self.assertEqual(bg_layers.count('url("data:image/webp;base64,'), 3, "expected unsplit crys+holds+cels layers (zero vertical seam!)")
        self.assertTrue(bg_layers.endswith(",var(--bg-st)"), "4th layer must be the vector stage strip")
        self.assertIn("sig_bg 9000ms", id_svg)
        kf_m = re.search(r"@keyframes sig_bg\{((?:[^{}]|\{[^{}]*\})*)\}", top_css)
        self.assertIsNotNone(kf_m)
        assert kf_m is not None
        stops = re.findall(r"(-?\d+(?:\.\d+)?)%\{background-position:([^}]*)\}", kf_m.group(1))
        self.assertGreaterEqual(len(stops), 25, "expected multi-step hold micro-idle background-position keyframes")
        stop_pcts = [float(p) for p, _pos in stops]
        self.assertAlmostEqual(stop_pcts[0], 0.0)
        self.assertAlmostEqual(stop_pcts[-1], 100.0)
        for a, b in zip(stop_pcts, stop_pcts[1:]):
            self.assertGreater(b, a)
            # Act II merged crys/holds time grid keeps adjacent stops >= 20 ms apart (cycle 9,000 ms).
            self.assertGreaterEqual((b - a) / 100.0 * 9000.0, 19.9)
        act_hold_xs: dict[int, float] = {}
        for act_idx, (p_lo, p_hi) in enumerate(((0.0, 27.7), (33.33, 61.0), (66.66, 94.3)), start=1):
            # Extract 2nd layer (`holds_b64`) background-position across each act's hold span
            act_h_pos = {pos.split(",")[1].strip() for pct, pos in stops if p_lo <= float(pct) <= p_hi}
            self.assertGreaterEqual(
                len(act_h_pos), 3, f"Act {act_idx} hold must animate across >=3 smooth unsplit micro-idle poses, got {act_h_pos}"
            )
            sample_x_pct = float(next(iter(act_h_pos)).split()[0].rstrip("%"))
            act_hold_xs[act_idx] = sample_x_pct
        # Full-card 3-station roaming invariant: Act I Far-Right (>=95%), Act II Far-Left (<=5%), Act III Dead-Center (35%..55%)!
        self.assertGreaterEqual(act_hold_xs[1], 95.0)
        self.assertLessEqual(act_hold_xs[2], 5.0)
        self.assertTrue(35.0 <= act_hold_xs[3] <= 55.0, f"Expected Dead-Center spotlight perch for Act III, got {act_hold_xs[3]}%")
        # Zero volatile numbers / dates / telemetry labels / bottom GitHub URL
        for forbidden in ("COMMITS", "1Y CADENCE", "FEATURED REPOSITORIES", "GLOBAL METRICS", "DAILY SYNC", "UTC 20", "GITHUB.COM"):
            self.assertNotIn(forbidden, id_svg)

        id_dark = rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg, signature_theme="dark")
        assert_survives_discourse_clean_svg(id_dark)
        self.assertNotIn("prefers-color-scheme", id_dark)
        self.assertIn("--sc-bg:#121124", id_dark)
        self.assertLessEqual(len(id_dark.encode("utf-8")), 200_000)

        for p_idx in (1, 2, 3):
            id_static = rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg, pose_override=p_idx)
            assert_survives_discourse_clean_svg(id_static)
            self.assertNotIn("@keyframes", id_static)
            self.assertLess(len(id_static.encode("utf-8")), 55_000)

        # CLI offline test: --identity-signature-output with ribbons in profile.toml makes zero network requests
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            toml_p = td_p / "profile.toml"
            toml_p.write_text(
                'ribbons = ["SPATIAL COMPUTING // FLOW VISUALIZATION", "MULTI-AGENT SYSTEMS // GRAPHICS"]\n'
                'character = "01_gemini"\n',
                encoding="utf-8",
            )
            out_lite = td_p / "sig-lite.svg"
            out_lite_dark = td_p / "sig-lite-dark.svg"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts/render_profile.py"),
                    "--owner",
                    "ada-lovelace",
                    "--config",
                    str(toml_p),
                    "--identity-signature-output",
                    str(out_lite),
                    "--identity-signature-dark-output",
                    str(out_lite_dark),
                ],
                check=True,
                env={"PATH": "/usr/bin:/bin:/opt/homebrew/bin"},
            )
            self.assertTrue(out_lite.is_file())
            self.assertTrue(out_lite_dark.is_file())
            self.assertLessEqual(out_lite.stat().st_size, 200_000)
            self.assertLessEqual(out_lite_dark.stat().st_size, 200_000)

    def test_http_json_retries_transient_tls_timeout_and_fails_fast_on_404(self) -> None:
        import io
        import unittest.mock as mock
        import urllib.error

        calls = []

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        def flaky_open(req, timeout=25):
            calls.append(req.full_url)
            if len(calls) == 1:
                raise urllib.error.URLError(TimeoutError("_ssl.c:1129: The handshake operation timed out"))
            return FakeResp(b'{"ok": true}')

        with mock.patch("urllib.request.urlopen", side_effect=flaky_open), mock.patch("time.sleep"):
            self.assertEqual(rp._http_json("https://api.github.com/graphql"), {"ok": True})
        self.assertEqual(len(calls), 2)

        calls_404 = []

        def fail_404(req, timeout=25):
            calls_404.append(req.full_url)
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", hdrs=None, fp=None)  # type: ignore[arg-type]

        with mock.patch("urllib.request.urlopen", side_effect=fail_404), mock.patch("time.sleep"):
            with self.assertRaises(urllib.error.HTTPError):
                rp._http_json("https://api.github.com/users/missing")
        self.assertEqual(len(calls_404), 1)

    def test_readme_lorem_ipsum_examples_valid_and_within_budget(self) -> None:
        import build_readme_examples as bre

        st = bre.lorem_ipsum_stats()
        cfg = bre.lorem_ipsum_config("01_gemini")
        self.assertEqual(st["owner"], "lorem-ipsum")
        self.assertEqual(len(st["top_repos"]), 4)
        self.assertEqual(sum(w for _, w in st["languages"]), 1_000_000)
        self.assertEqual(cfg.character, "01_gemini")

        p_svg_path = REPO_ROOT / "examples/01_gemini_profile.svg"
        s_svg_path = REPO_ROOT / "examples/01_gemini_signature_lite.svg"
        self.assertTrue(p_svg_path.is_file())
        self.assertTrue(s_svg_path.is_file())

        p_bytes = p_svg_path.read_bytes()
        s_bytes = s_svg_path.read_bytes()
        self.assertLessEqual(len(p_bytes), 2_200_000)
        self.assertGreater(len(p_bytes), 1_000_000)
        self.assertLessEqual(len(s_bytes), 200_000)

        p_txt = p_bytes.decode("utf-8")
        s_txt = s_bytes.decode("utf-8")
        p_root = ET.fromstring(p_txt)
        s_root = ET.fromstring(s_txt)
        self.assertEqual(p_root.attrib["viewBox"], "0 0 1040 430")
        self.assertEqual(s_root.attrib["viewBox"], "0 0 626 174")
        self.assertIn("lorem-ipsum // GitHub Profile", p_txt)
        self.assertIn("lorem-ipsum // GitHub Identity Signature", s_txt)
        self.assertNotIn("<image", s_txt)
        home_lc = str(Path.home()).lower()
        for forbidden in ("dsssyc", home_lc):
            self.assertNotIn(forbidden, p_txt.lower())
            self.assertNotIn(forbidden, s_txt.lower())

        for readme_name in ("README.md", "README.en.md"):
            rd = (REPO_ROOT / readme_name).read_text(encoding="utf-8")
            self.assertIn("./examples/01_gemini_profile.svg", rd)
            self.assertIn("./examples/01_gemini_signature_lite.svg", rd)


if __name__ == "__main__":
    unittest.main()
