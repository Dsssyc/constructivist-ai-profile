#!/usr/bin/env python3
"""Unit & boundary verification suite for Constructivist AI Profile generator."""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import math
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import render_profile as rp  # noqa: E402


# A counter, a second letter starting with relative m, a dot over a stem,
# and three separate elements. Transforms must be applied before clustering.
SIX_GLYPH_MARK = (
    '<g transform="translate(10 0)" fill="{{PRIMARY}}">'
    '<path fill-rule="evenodd" d="M0 0V-60H50V0ZM10-10H40V-50H10Z m50 10v-60h40V0Z"/>'
    '<g transform="scale(2)"><rect x="55" y="-20" width="7" height="20"/>'
    '<circle cx="58" cy="-26" r="3"/></g></g>'
    '<polygon fill="{{ACCENT}}" points="146,0 158,-60 172,0"/>'
    '<path d="M180 0Q198-70 208 0ZM218 0H240V-50Z"/>'
)


def identity_cases():
    import build_readme_examples as bre

    verbose_prose = (
        "Open source developer, designer and technical writer",
        "I build tools for the web and write about them on my blog",
    )
    for owner, mark in ((bre.LOREM_OWNER, None), ("ada-lovelace", None),
                        ("abcdefghijklmnopqrstuvwxyz0123456789xyz", None), ("custom", SIX_GLYPH_MARK)):
        for ribbons in (bre.LOREM_RIBBONS, None):
            yield owner, rp.ProfileConfig(ribbons=ribbons, wordmark_svg_content=mark)
    yield "ada-lovelace", rp.ProfileConfig(ribbons=verbose_prose)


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
                "name": "symbolic-tensor-algebra-ultra-long-repository-identifier-stress-check",
                "stars": 980,
                "forks": 64,
                "pushed_at": "2026-11-12",
                "language": "TypeScript",
                "description": "多后端符号张量代数与中间表示优化编译管线（中文按需转曲测试）。",
                "topics": ["SIMD", "COMPILERS"],
            },
        ],
    }


def keyframe_tracks(css: str) -> dict[str, str]:
    return dict(re.findall(r"@keyframes\s+([\w-]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}", css))


def webp_coverage(data: bytes) -> tuple[int, int, tuple[int, int, int, int]]:
    """Measure the outer edges of every nonzero alpha sample, even without Pillow."""
    try:
        from PIL import Image
    except ImportError:
        pgm = subprocess.check_output(["dwebp", "-quiet", "-alpha", "-o", "-", "--", "-"], input=data)
        magic, size, level, alpha = pgm.split(b"\n", 3)
        w, h = map(int, size.split())
        assert magic == b"P5" and level == b"255" and len(alpha) == w * h
        rows = [(i, row) for i in range(h) if (row := alpha[i * w:(i + 1) * w]).strip(b"\0")]
        left = w - max(len(row.lstrip(b"\0")) for _, row in rows)
        right = max(len(row.rstrip(b"\0")) for _, row in rows)
        return w, h, (left, rows[0][0], right, rows[-1][0] + 1)
    with Image.open(io.BytesIO(data)) as im:
        bounds = im.getchannel("A").getbbox()
        assert bounds, "empty WebP layer"
        return im.width, im.height, bounds


def travel_range(stops: list[tuple[float, float]], start: float, end: float) -> tuple[float, float]:
    """Each sigTravel segment is monotone. Include both exposure edges and every interior knot."""
    def position(t: float) -> float:
        (a, x), (b, y) = next(pair for pair in zip(stops, stops[1:]) if pair[0][0] <= t <= pair[1][0])
        # Invert the serialized cubic-bezier(.33333,0,.66667,1), including its rounded x controls.
        lo, hi = 0., 1.
        for _ in range(25):
            u = (lo + hi) / 2
            if 3 * u * (1 - u) * ((1 - u) * .33333 + u * .66667) + u ** 3 < (t - a) / (b - a):
                lo = u
            else:
                hi = u
        return x + (y - x) * u * u * (3 - 2 * u)

    values = [position(start), position(end), *(v for t, v in stops if start < t < end)]
    return min(values), max(values)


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
        # 3-act full-card roaming animated SVG + auto/dark theme invariants
        self.assertIn("@keyframes", anim_svg)
        self.assertIn("prefers-reduced-motion", anim_svg)
        self.assertIn("prefers-color-scheme: dark", anim_svg)
        self.assertIn("--sc-bg:#121124", anim_svg)
        self.assertIn("sig_sv1_00", anim_svg)
        self.assertIn("sig_sv2_11", anim_svg)
        self.assertIn("sig_sv3_11", anim_svg)
        self.assertIn("sig_s1_i0", anim_svg)
        self.assertIn("svis_s2_i2", anim_svg)
        self.assertIn("svis_s3_i2", anim_svg)
        self.assertIn("@keyframes svis_s1_i0", anim_svg)
        self.assertNotIn("01 · GEMINI", anim_svg)
        self.assertNotIn("CAM 0", anim_svg)
        self.assertNotIn("OPERATOR", anim_svg)
        self.assertLess(len(anim_svg.encode("utf-8")), 950 * 1024)
        # Only the lower edge of the pop-out clip coincides with the card.
        self.assertIn('<rect x="24" y="20" width="586" height="158.5" rx="3"/>', anim_svg)
        self.assertIn('<clipPath id="sigPopClip"><rect x="0" y="0" width="680" height="178.5"/></clipPath>', anim_svg)
        self.assertNotIn("sigStageClip", anim_svg)
        self.assertNotIn("sigD1", anim_svg, "legacy right-bay drawer slide must be removed")
        origin_nodes = root.findall('.//*[@transform-origin]')
        self.assertTrue(55 <= len(origin_nodes) <= 85, f"particle/data node count {len(origin_nodes)} outside 55..85")
        bobjs = ET.fromstring(anim_svg)
        h_ids = sorted({m.group(1) for el in bobjs.iter() if (m := re.match(r"^h(\d+)$", el.get("class") or ""))})
        b_ids = sorted({m.group(1) for el in bobjs.iter() if (m := re.match(r"^b(\d+)$", el.get("class") or ""))})
        # The two bio lines have no internal // separator. Each gets one slash and two words.
        self.assertEqual(len(h_ids), 18, "12 wordmark letters, 2 slashes and 4 words")
        self.assertEqual(len(b_ids), 42, "Act I 19 + Act II 11 + Act III 12 modular blocks")
        self.assertEqual(len(root.findall('.//*[@class="dust"]')), 6)
        style_els = [el for el in bobjs if el.tag.endswith("style")]
        top_css_stage = style_els[0].text or ""
        boot_css_stage = style_els[-1].text or ""
        self.assertNotIn("animation:", top_css_stage)
        kf_tracks = keyframe_tracks(top_css_stage)
        # A pose swap must neither double-expose the character nor leave a blank frame.
        events = {}
        for nm, track in kf_tracks.items():
            if nm.startswith("svis_"):
                for pct, state in re.findall(r"([0-9.]+)%\s*\{\s*visibility: (visible|hidden)", track):
                    events.setdefault(float(pct), []).append((nm, state))
        visible = set()
        sequence = []
        times = sorted(events)
        for t, end in zip(times, times[1:] + [100.]):
            for name, state in events[t]:
                if state == "visible":
                    visible.add(name)
                else:
                    visible.discard(name)
            self.assertEqual(len(visible), 1, f"character exposure at {t}%")
            pose = next(iter(visible))
            if pose.startswith("svis_sv"):
                self.assertTrue(40 <= (end - t) * 135 <= 45)
                sequence.append(pose)
        self.assertEqual(sequence, [f"svis_sv{act}_{i:02d}" for act in (1, 2, 3) for i in range(12)])
        self.assertIn("sigTravel", boot_css_stage)
        self.assertEqual(len(root.findall('.//*[@class="sig-travel"]/{*}use')), 36)
        for nm in [f"h{i}" for i in h_ids] + [f"b{i}" for i in b_ids]:
            self.assertIn(nm, kf_tracks)
            track = kf_tracks[nm]
            if nm.startswith("h"):
                self.assertNotIn("opacity", track, "persistent top header must never fade with opacity")
            mats = [list(map(float, x.split(","))) for x in re.findall(r"matrix\(([^)]+)\)", track)]
            if nm.startswith("h"):
                self.assertTrue(any(abs(m[1]) > .01 and abs(m[5]) > 5 for m in mats), f"{nm}: missing bank")
            else:
                # Short rail travel with a much smaller return stroke. A wide rule near
                # the centreline can travel almost horizontally, with very little roll.
                offsets = [m[4] for m in mats]
                self.assertLess(min(offsets), 0)
                self.assertGreater(max(offsets), 0)
                self.assertLessEqual(max(math.hypot(m[4], m[5]) for m in mats), 48)
                self.assertLess(max(abs(m[1]) for m in mats), .07)
            self.assertRegex(boot_css_stage, rf"\.{nm}\{{animation:{nm} \d+ms cubic-bezier\([.\d]+,0,[.\d]+,1\)")
            for a, b, c, d, _e, _f in mats:
                self.assertAlmostEqual(a * d - b * c, 1.0, delta=.005, msg=f"{nm}: non area-preserving matrix")
        # Header remains opacity-1 and dust never fades.
        self.assertIn(".sig-char-popout", top_css_stage)
        self.assertNotIn("opacity", kf_tracks["sigDust"])
        # Persistent header rides the pop-out clip ABOVE the frame line (card < header < character), so
        # skyline crossings are 2.5D fly-overs instead of glyphs cut by the inner card frame.
        self.assertIn('<g class="sig-header-popout" clip-path="url(#sigPopClip)">', anim_svg)
        groups = [el for el in root.iter() if el.get("clip-path") in ("url(#sigPopClip)", "url(#sigCardClip)")]
        self.assertEqual([g.get("class") for g in groups], [None, "sig-header-popout", "sig-char-popout"])
        g_tag = "{http://www.w3.org/2000/svg}g"
        self.assertEqual(len(groups[1].findall(g_tag)), len(h_ids))
        card_cls = [el.get("class") or "" for el in groups[0].iter(g_tag)]
        self.assertFalse(any(c.startswith("h") for c in card_cls), "header ink must leave the card clip")
        self.assertEqual(sum(c.startswith("b") for c in card_cls), 42, "all 42 modular data blocks stay inside the card clip")
        # The first stage shares its outer edge with the inset frame.
        self.assertIn('<polygon points="386,20 392,20 370,178.5 364,178.5" fill="' + rp.THEMES["01_gemini"].accent + '"/>', anim_svg)
        self.assertIn('<polygon points="390,20 610,20 610,178.5 368,178.5"', anim_svg)
        # Act I data blocks visible/rest at cycle start/end; Act II/III hidden at loop seam.
        for i in range(0, 19):
            tr = kf_tracks[f"b{i}"]
            self.assertIn("0%", tr.split("{", 1)[0])
            self.assertIn("translate(0px);opacity:1", tr)
            self.assertTrue(tr.rstrip().endswith("transform:translate(0px);opacity:1}"))
        for i in range(19, 42):
            tr = kf_tracks[f"b{i}"]
            self.assertTrue(tr.startswith("0%{transform:translate(0px);opacity:0}"))
            self.assertTrue(tr.rstrip().endswith("transform:translate(0px);opacity:0}"))
        def first_matrix_pct(track: str) -> float:
            for stop_m in re.finditer(r"([\d.,%]+)\{([^}]*)\}", track):
                if "matrix(" in stop_m.group(2):
                    return float(stop_m.group(1).split(",")[0].rstrip("%"))
            raise AssertionError("no matrix stop")
        # The pounce reaches the right edge of each line before the left edge.
        self.assertLess(first_matrix_pct(kf_tracks["h11"]), first_matrix_pct(kf_tracks["h0"]))
        self.assertLess(first_matrix_pct(kf_tracks["h14"]), first_matrix_pct(kf_tracks["h12"]))
        self.assertLess(first_matrix_pct(kf_tracks["b13"]), first_matrix_pct(kf_tracks["b2"]))
        self.assertLess(first_matrix_pct(kf_tracks["b16"]), first_matrix_pct(kf_tracks["b2"]))
        # Act II modular blocks hold seamlessly >= 2.7 s (20% of 13.5 s cycle) at exact 0 px.
        for i in range(19, 30):
            tr = kf_tracks[f"b{i}"]
            found = False
            for stop_m in re.finditer(r"([\d.,%]+)\{transform:translate\(0px\);opacity:1\}", tr):
                pcts = [float(x.rstrip("%")) for x in stop_m.group(1).split(",")]
                if len(pcts) >= 2 and (pcts[-1] - pcts[0]) * 13500.0 / 100.0 >= 2700.0:
                    found = True
                    break
            self.assertTrue(found, f"b{i}: Act II dwell shorter than 2.7 s")
        # Stage backgrounds wipe between acts; crystal only present in Act II.
        for nm in ("sigBgWipe1", "sigBgWipe2", "sigBgWipe3", "sigCrystal2"):
            self.assertIn(nm, kf_tracks)
        self.assertIn(".sig-bg2", boot_css_stage)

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
            self.assertNotIn("sigD1", s_static)
            self.assertLess(len(s_static.encode("utf-8")), 150_000)
            st_root = ET.fromstring(s_static)
            self.assertEqual(len(st_root.findall('.//*[@transform-origin]')), 0)
            st_h = sum(1 for el in st_root.iter() if re.match(r"^h\d+$", el.get("class") or ""))
            st_b = sum(1 for el in st_root.iter() if re.match(r"^b\d+$", el.get("class") or ""))
            self.assertEqual(st_h, len(h_ids))
            self.assertEqual(st_b, {1: 19, 2: 11, 3: 12}[p_idx])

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

            cfg.wordmark_svg_content = SIX_GLYPH_MARK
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

            # Four narrow letters precede a wider accent and its neighbour.
            # A midpoint split would strand the fourth letter on the right.
            cfg.wordmark_svg_content = (
                '<path d="M0 0h24v40H0ZM28 0h24v40H28ZM56 0h24v40H56ZM84 0h24v40H84Z"/>'
                '<rect x="112" width="38" height="40" fill="{{ACCENT}}"/>'
                '<rect x="154" width="30" height="40"/>'
            )
            ge = rp.GlyphEngine(rp.ATLAS_PATH)
            theme = rp.THEMES[cfg.character]
            lite = rp._identity_parts("any-user", cfg, theme, ge, {}, cfg.ribbons)
            daily, _, _ = rp._sig_build_header("any-user", cfg, theme, ge, {}, cfg.ribbons,
                                              theme.ink_primary, theme.ink_secondary, theme.ink_muted)
            for parts, centre in ((lite, 248), (daily, 317)):
                sides = [p.x + p.dock3 < centre for p in parts if p.kind == "g"]
                self.assertEqual(sides, [True] * 4 + [False] * 2)

    def test_org_contributed_public_repos_merged_and_unrelated_filtered(self) -> None:
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            p_cfg = Path(td) / "profile.toml"
            p_cfg.write_text('orgs = ["acme-open-source"]\n', encoding="utf-8")
            cfg = rp.load_profile_config(p_cfg)
            self.assertEqual(cfg.orgs, ("acme-open-source",))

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
                                "name": "vector-runtime",
                                "nameWithOwner": "acme-open-source/vector-runtime",
                                "isPrivate": False,
                                "isFork": False,
                                "owner": {"login": "acme-open-source"},
                                "description": "Distributed compiler runtime",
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
                                "nameWithOwner": "acme-open-source/secret-lab",
                                "isPrivate": True,
                                "isFork": False,
                                "owner": {"login": "acme-open-source"},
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
                return [{"login": "acme-open-source"}]
            if "/orgs/acme-open-source/repos" in url:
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
        self.assertEqual([r["name"] for r in st["top_repos"]], ["personal-engine", "acme-open-source/vector-runtime"])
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
        self.assertTrue(6 <= len(mark) <= 12)
        self.assertEqual(len(mark.findall(".//{*}use")), len(handle), "a long handle must not be ellipsized")
        self.assertLessEqual(len(compact.encode()), 197_500)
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

    def test_signature_boot_skew_and_jelly_in_chrome(self) -> None:
        import time

        browser = rp._find_headless_browser()
        if not browser:
            self.skipTest("Chrome/Chromium required for the animation clock audit")
        # Instrument only temporary copies. Wait for the first real compositor commit
        # before reading the clocks, since pending animations have null start times.
        probe = """<script><![CDATA[
        addEventListener('load', async () => {
          const tracks = document.getAnimations();
          await Promise.all(tracks.map(a => a.ready));
          const starts = tracks.map(a => a.startTime);
          const skew = starts.includes(null) ? null : Math.max(...starts) - Math.min(...starts);
          tracks.forEach(a => a.pause());
          const ink = document.querySelectorAll('.sig-header-popout>g,.mark>g,.terms>g');
          const cycle = Math.max(...tracks.map(a => a.effect.getTiming().duration));
          const impact = cycle * 2 / 3;
          const canvas = document.documentElement.getBoundingClientRect();
          let inside = true;
          function scales(ms) {
            tracks.forEach(a => a.currentTime = ms);
            return Array.from(ink, el => {
              if (ms >= impact && ms <= impact + 341) {
                const b = el.getBoundingClientRect();
                inside &&= b.left >= canvas.left && b.top >= canvas.top &&
                           b.right <= canvas.right && b.bottom <= canvas.bottom;
              }
              const m = el.getCTM();
              return [+Math.hypot(m.a, m.b).toFixed(4), +Math.hypot(m.c, m.d).toFixed(4)];
            });
          }
          const landing = [-32, 12, 102, 194, 272, 341, 2550].map(t => impact + t);
          const frames = [0, cycle / 3 + 500, ...landing, cycle - 1].map(scales);
          const peaks = Array(ink.length).fill(0);
          for (let t = cycle - 550; t < cycle - 80; t += 10) {
            scales(t).forEach(([x], i) => peaks[i] = Math.max(x, peaks[i]));
          }
          console.info('signature-clock=' + JSON.stringify([skew, frames, peaks, inside]));
        });
        ]]></script></svg>"""
        for name in ("signature", "signature_lite"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as td:
                svg = (REPO_ROOT / f"examples/01_gemini_{name}.svg").read_text(encoding="utf-8")
                page = Path(td) / "probe.svg"
                page.write_text(svg.replace("</svg>", probe), encoding="utf-8")
                log = Path(td) / "chrome.log"
                cmd = [browser, *rp._HEADLESS_FLAGS, f"--user-data-dir={td}/profile", "--enable-logging=stderr", page.as_uri()]
                with log.open("wb") as stream, subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=stream) as proc:
                    try:
                        deadline = time.monotonic() + 15
                        while not (result := re.search(rb'signature-clock=(\[.*\])"', log.read_bytes())):
                            if proc.poll() is not None or time.monotonic() > deadline:
                                self.fail("Chrome did not report the animation clocks")
                            time.sleep(.05)
                    finally:
                        proc.terminate()
                        proc.wait(timeout=5)
                boot_skew, frames, peaks, inside = json.loads(result[1])
                self.assertEqual(boot_skew, 0)
                self.assertTrue(inside, "landing pulse leaves the canvas")
                self.assertGreater(len(frames[0]), 10)
                self.assertTrue(all(1.05 < x < 1.07 for x in peaks))
                for first, second, before, impact, bounce, dip, echo, rest, held, home in zip(*frames):
                    self.assertEqual(first, [1, 1])
                    self.assertEqual(first, second)
                    self.assertEqual(first, home)
                    self.assertEqual(rest, held)
                    self.assertAlmostEqual(before[0], rest[0], delta=.001)
                    self.assertTrue(impact[0] < dip[0] < rest[0] < echo[0] < bounce[0])
                    self.assertTrue(impact[1] > dip[1] > rest[1] > echo[1] > bounce[1])
                    if name == "signature_lite":
                        self.assertLess(rest[0], .79)
                        self.assertTrue(.83 <= impact[0] / rest[0] <= .85)
                        self.assertTrue(1.09 <= impact[1] / rest[1] <= 1.11)
                        self.assertTrue(1.07 <= bounce[0] / rest[0] <= 1.09)
                        self.assertTrue(.94 <= bounce[1] / rest[1] <= .95)
                    else:
                        self.assertLess(rest[0], 1)
                        self.assertAlmostEqual(impact[0] / rest[0], .926, delta=.01)
                        self.assertAlmostEqual(bounce[0] / rest[0], 1.084, delta=.01)

    def test_identity_signature_dateless_compact_and_offline(self) -> None:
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
            ribbons=("DISTRIBUTED SYSTEMS // COMPILERS", "OPEN SOURCE // ARCHITECTURE"),
            character="01_gemini",
        )
        # Works with stats=None (zero GitHub API dependency when ribbons are configured!)
        id_svg = rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg)
        root = ET.fromstring(id_svg)
        self.assertEqual((root.attrib["width"], root.attrib["height"]), ("548", "142"))
        self.assertLessEqual(int(root.attrib["width"]), 700)
        self.assertLessEqual(int(root.attrib["height"]), 220)
        assert_survives_discourse_clean_svg(id_svg)
        size_bytes = len(id_svg.encode("utf-8"))
        # Six hold/idle tiles and the roaming cels share this budget with the type.
        self.assertLessEqual(size_bytes, 197_500, f"Identity signature exceeds raw 197.5 KB ceiling: {size_bytes:,} bytes")
        self.assertLessEqual(size_bytes, 200_000)
        # Full 3-act character animation retained via Discourse-safe root-<svg> multi-layer CSS background strips (zero <image> tags!)
        self.assertEqual(
            rp._round_svg_d("M4.1 -70H19.8V-40.5H49.7Z", 0),
            "M4 -70H20V-40H50Z",
            "ndigits=0 must never strip integer tens-place zeros from rounded path coordinates",
        )
        self.assertIn("@keyframes sig_bg", id_svg)
        self.assertNotIn("sigWing", id_svg)
        bodies = root.findall('.//*[@transform-origin]')
        g_bodies = [el for el in bodies if el.attrib["class"].startswith("g")]
        r_bodies = [el for el in bodies if el.attrib["class"].startswith("r")]
        self.assertEqual(len(g_bodies), len("ada-lovelace"), "<=12 char handle -> one particle block per character")
        self.assertEqual(len(r_bodies), 10, "4 phrase markers and 6 individual words")
        self.assertFalse(any(el.attrib["class"].startswith("t") for el in bodies))
        self.assertTrue(8 <= len(root.findall('.//*[@class="dust"]')) <= 14)
        mark_el = root.find('.//*[@class="mark"]')
        assert mark_el is not None
        self.assertEqual(len(mark_el), 12)
        self.assertEqual(len(mark_el.findall(".//{*}use")), len("ada-lovelace"))
        unique_mats = set()
        launches = {}
        for body in bodies:
            name = body.attrib["class"]
            motion = re.search(rf"@keyframes {name}\{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}", root[0].text or "")
            self.assertIsNotNone(motion)
            assert motion is not None
            track = motion.group(1)
            self.assertNotIn("opacity", track)
            self.assertIn(f".{name}{{animation-name:{name},jelly}}", root[-1].text or "")
            stops = re.findall(r"([\d.,%]+)\{transform:([^}]+)\}", track)
            self.assertGreaterEqual(len(stops), 8)
            first_pcts, first_tf = stops[0]
            last_pcts, last_tf = stops[-1]
            self.assertEqual(first_pcts.split(",")[0], "0%")
            self.assertEqual(first_tf, "none;translate:0px", "both components must start at home")
            self.assertEqual(last_pcts.split(",")[-1], "100%")
            self.assertEqual(last_tf, first_tf, "both components must close exactly at the loop seam")
            matrices = [list(map(float, m.split(","))) for m in re.findall(r"matrix\(([^)]+)\)", track)]
            self.assertTrue(any(abs(b) > .01 and abs(y) > 5 for _, b, _, _, _, y in matrices))
            self.assertGreaterEqual(len({tuple(round(v, 2) for v in m[:4]) for m in matrices}), 2,
                                    "different heights/lanes must receive distinct 2D streamline deformations")
            for a, b, c, d, _, _ in matrices:
                self.assertAlmostEqual(a * d - b * c, 1.0, delta=.005, msg="squash and stretch must conserve area")
                unique_mats.add((round(a, 3), round(b, 3), round(c, 3), round(d, 3)))
            # The hold is quiet through both idle cycles. The next pressure wave launches
            # from the cat-facing edge, and bank and horizontal throw peak at different times.
            holds = []
            for selectors, tf in stops:
                times = [float(p.rstrip("%")) for p in selectors.split(",")]
                if ";translate:" in tf and len(times) > 1 and times[-1] - times[0] >= 25:
                    holds.append(times[-1])
            self.assertEqual(len(holds), 3, "each act needs a completely still reading window")
            launches[name] = holds
            self.assertRegex(root[-1].text or "", r"animation-duration:9s;animation-timing-function:cubic-bezier\([.\d]+,0,[.\d]+,1\)")
            self.assertIn("{translate:", track)
        self.assertGreaterEqual(len(unique_mats), 12, "the wave should vary across the two lanes")
        self.assertLess(launches["g11"][0], launches["g0"][0])
        self.assertLess(launches["g0"][1], launches["g5"][1])
        self.assertLess(launches["g6"][2], launches["g11"][2])
        self.assertLess(launches["g11"][2], launches["g0"][2], "the receiving wing yields on impact")
        self.assertIn("sigPan 9000ms", root[-1].text or "")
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
            poses = []
            for pct, pos in stops:
                hold = pos.split(",")[1].strip()
                if p_lo <= float(pct) <= p_hi and (not poses or poses[-1] != hold):
                    poses.append(hold)
            self.assertEqual(len(set(poses)), 2)
            self.assertEqual(poses, [poses[0], poses[1], poses[0], poses[1], poses[0]],
                             f"Act {act_idx} must make two full round trips to the master")
            sample_x_pct = float(poses[0].split()[0].rstrip("%"))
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
        self.assertLessEqual(len(id_dark.encode("utf-8")), 197_500)

        for p_idx in (1, 2, 3):
            id_static = rp.build_identity_signature_svg("ada-lovelace", "01_gemini", cfg, pose_override=p_idx)
            assert_survives_discourse_clean_svg(id_static)
            self.assertEqual(ET.fromstring(id_static).get("viewBox"), "0 0 548 142")
            self.assertNotIn("@keyframes", id_static)
            self.assertLess(len(id_static.encode("utf-8")), 55_000)

        # CLI offline test: --identity-signature-output with ribbons in profile.toml makes zero network requests
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            toml_p = td_p / "profile.toml"
            toml_p.write_text(
                'ribbons = ["DISTRIBUTED SYSTEMS // COMPILERS", "OPEN SOURCE // ARCHITECTURE"]\n'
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
            self.assertLessEqual(out_lite.stat().st_size, 197_500)
            self.assertLessEqual(out_lite_dark.stat().st_size, 197_500)

    # ---- particle geometry regression helpers (docked boxes, keyframe matrices, alpha masks) ----

    @staticmethod
    def _landing_scales(svg: str) -> list[tuple[float, float]]:
        track = re.search(r"@keyframes jelly\{((?:[^{}]|\{[^{}]*\})*)\}", svg)
        assert track is not None
        return [(float(x), float(y)) for x, y in re.findall(r"scale:([\d.]+) ([\d.]+)", track[1])]

    @staticmethod
    def _docked_boxes(
        parts: list, act: int, pulse: tuple[float, float] = (1., 1.),
    ) -> list[tuple[str, tuple[float, float, float, float]]]:
        boxes = []
        for p in parts:
            # SVG applies the local scale about the serialized transform-origin, then translates.
            x, y = round(p.x, 1), round(p.y, 1)
            sx, sy = p.squish if act == 3 else (1., 1.)
            sx, sy = sx * pulse[0], sy * pulse[1]
            dx = p.docks[act - 1]
            l, t, r, b = p.box
            boxes.append((p.kind, (x + dx + (l - x) * sx, y + (t - y) * sy,
                                   x + dx + (r - x) * sx, y + (b - y) * sy)))
        return boxes

    def _assert_boxes_disjoint(self, boxes: list, label: str) -> None:
        for i, (ka, a) in enumerate(boxes):
            for kb, b in boxes[i + 1:]:
                ox = min(a[2], b[2]) - max(a[0], b[0])
                oy = min(a[3], b[3]) - max(a[1], b[1])
                self.assertFalse(ox > 0 and oy > 0, f"{label}: block {ka}{i} {a} overlaps {kb} {b}")

    def _assert_boxes_inside(self, boxes: list, limits: tuple[float, float, float, float], label: str) -> None:
        for kind, b in boxes:
            self.assertGreaterEqual(b[0], limits[0] - 1e-6, f"{label}: {kind} left {b}")
            self.assertGreaterEqual(b[1], limits[1] - 1e-6, f"{label}: {kind} top {b}")
            self.assertLessEqual(b[2], limits[2] + 1e-6, f"{label}: {kind} right {b}")
            self.assertLessEqual(b[3], limits[3] + 1e-6, f"{label}: {kind} bottom {b}")

    @staticmethod
    def _track_matrices(svg: str, name: str) -> list[list[float]]:
        m = re.search(rf"@keyframes {name}{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}", svg)
        assert m is not None, name
        track = m.group(1)
        # Independent CSS translation interpolates monotonically between its extrema.
        # Check both bounding positions for each local deformation, including overshoot.
        shifts = [(float(t), float(x)) for times, x in re.findall(r"([\d.,%]+)\{[^}]*translate:([-\d.]+)px", track)
                  for t in re.findall(r"([\d.]+)%", times)]
        combined = []
        for t, mat in re.findall(r"([\d.]+)%\{transform:matrix\(([^)]+)\)", track):
            a, b, c, d, e, f = map(float, mat.split(","))
            before = max(pair for pair in shifts if pair[0] <= float(t))
            after = min(pair for pair in shifts if pair[0] >= float(t))
            combined.extend([a, b, c, d, e + x, f] for _, x in (before, after))
        return combined

    def _assert_flight_inside(
        self, svg: str, parts: list, bounds: tuple[float, float, float, float], label: str, track_of=None,
    ) -> None:
        """Every matrix stop of every roaming block keeps its rotated box inside the soft flight bounds."""
        track_of = track_of or (lambda p, i: f"{p.kind}{i}")
        for i, part in enumerate(parts):
            mats = self._track_matrices(svg, track_of(part, i))
            self.assertTrue(mats, f"{label}: {track_of(part, i)} has no matrix stop")
            ox, oy = part.x, part.y  # CSS applies the matrix about transform-origin (the block pivot)
            for a, b, c, d, e, f in mats:
                for px in (part.box[0], part.box[2]):
                    for py in (part.box[1], part.box[3]):
                        x, y = ox + a * (px - ox) + c * (py - oy) + e, oy + b * (px - ox) + d * (py - oy) + f
                        self.assertGreaterEqual(x, bounds[0] - 0.6, f"{label}: {track_of(part, i)} matrix cuts the left edge")
                        self.assertGreaterEqual(y, bounds[1] - 0.6, f"{label}: {track_of(part, i)} matrix cuts the top edge")
                        self.assertLessEqual(x, bounds[2] + 0.6, f"{label}: {track_of(part, i)} matrix cuts the right edge")
                        self.assertLessEqual(y, bounds[3] + 0.6, f"{label}: {track_of(part, i)} matrix cuts the bottom edge")

    def _assert_ribbon_ink(self, parts: list, ribbons: tuple[str, str], theme: rp.ThemeSpec) -> None:
        """Read the actual glyph references. A word must have its own pivot and no backing path."""
        particles = iter(p for p in parts if p.kind == "r")
        for row, line in enumerate(ribbons):
            for phrase in line.split("//"):
                marker = next(particles)
                slash = ET.fromstring(f"<g>{marker.svg}</g>").find("path")
                self.assertIsNotNone(slash)
                assert slash is not None
                self.assertEqual(slash.get("fill"), theme.accent_alt if row else theme.accent)
                self.assertLess(marker.box[2] - marker.box[0], marker.box[3] - marker.box[1])
                previous = None
                for word in phrase.upper().split():
                    part = next(particles)
                    body = ET.fromstring(f"<g>{part.svg}</g>")
                    self.assertFalse([p for p in body.iter("path") if p.get("class") != "dust"])
                    self.assertEqual(body[0].get("fill"), "var(--sc-rib2)" if row else "var(--sc-ink1)")
                    glyphs = "".join(chr(int(u.attrib["href"][2:], 16)) for u in body.iter("use"))
                    self.assertEqual(glyphs, word)
                    self.assertEqual(part.dock2, marker.dock2)
                    self.assertEqual(part.x + part.dock3 < 280, marker.x + marker.dock3 < 280)
                    if previous:
                        gap = part.box[0] - previous.box[2]
                        self.assertGreater(gap, 0)
                        self.assertLess(gap, .65 * (marker.box[3] - marker.box[1]), "excessive word spacing")
                    previous = part
        self.assertIsNone(next(particles, None))

    def test_signature_header_docks_gaps_and_flight_bounds(self) -> None:
        import build_readme_examples as bre

        theme = rp.THEMES["01_gemini"]
        ge = rp.GlyphEngine(rp.ATLAS_PATH)
        glyph_defs: dict[str, str] = {}
        cases = (
            ("ada-lovelace", rp.ProfileConfig(), sample_stats("ada-lovelace"), dt.date(2026, 12, 26)),
            (bre.LOREM_OWNER, bre.lorem_ipsum_config(), bre.lorem_ipsum_stats(), bre.LOREM_SYNC_DATE),
            ("a" * 39, rp.ProfileConfig(), sample_stats("a" * 39), dt.date(2026, 12, 26)),
        )
        for owner, cfg, st, sync in cases:
            ribbons = rp.derive_ribbons(cfg, st, ge)
            parts, _, _ = rp._sig_build_header(owner, cfg, theme, ge, glyph_defs, ribbons, "var(--sc-ink1)", "var(--sc-ink2)", "var(--sc-muted)")
            with self.subTest(owner=owner):
                for act, limits in ((1, (36, 22, 354, 56)), (2, (314, 22, 598, 56))):
                    boxes = self._docked_boxes(parts, act)
                    self._assert_boxes_inside(boxes, limits, f"Act {act}")
                    self._assert_boxes_disjoint(boxes, f"Act {act}")
                    wm_right = max(b[2] for k, b in boxes if k == "g")
                    rb_left = min(b[0] for k, b in boxes if k == "r")
                    self.assertGreaterEqual(rb_left - wm_right, rp._SIG_WING_GAP - 1e-6, f"Act {act}: wordmark-to-ribbon gap {rb_left - wm_right:.2f}")
                # Act III wings: each wing = one wordmark half + gap + its ribbon groups; blocks never straddle the stage.
                boxes3 = self._docked_boxes(parts, 3)
                for kind, b in boxes3:
                    inside = (rp._SIG_WINGS[0][0] - 0.02 <= b[0] and b[2] <= rp._SIG_WINGS[0][1] + 0.02) or (rp._SIG_WINGS[1][0] - 0.02 <= b[0] and b[2] <= rp._SIG_WINGS[1][1] + 0.02)
                    self.assertTrue(inside, f"Act III: {kind} block {b} leaves the wings")
                self._assert_boxes_disjoint(boxes3, "Act III")
                for lo, hi in rp._SIG_WINGS:
                    wing = [kb for kb in boxes3 if lo <= kb[1][0] and kb[1][2] <= hi]
                    wm_right = max(b[2] for k, b in wing if k == "g")
                    rb_left = min(b[0] for k, b in wing if k == "r")
                    self.assertGreaterEqual(rb_left - wm_right, rp._SIG_WING_GAP - 0.02, f"Act III wing {lo}: gap {rb_left - wm_right:.2f}")
                    self.assertLessEqual(max(b[2] for _, b in wing), hi + 0.02)
                self._assert_ribbon_ink(parts, ribbons, theme)
                # Dense flight: every matrix stop of every header block stays inside the pop-out skyline.
                svg = rp.build_signature_svg(owner, "01_gemini", st, sync, cfg)
                self._assert_flight_inside(svg, parts, rp._SIG_POP_BOUNDS, owner, track_of=lambda p, i: f"h{i}")
                for pulse in self._landing_scales(svg):
                    landing = self._docked_boxes(parts, 3, pulse)
                    self._assert_boxes_disjoint(landing, f"Act III landing {pulse}")
                    for _, (left, _, right, _) in landing:
                        self.assertTrue(34 <= left < right <= 164 or 470 <= left < right <= 598)
                # The entire depth of each module clears the slanted divider.
                blocks = [b for b in rp._sig_build_data_blocks(
                    owner, st, sync, theme, ge, glyph_defs, "var(--sc-bg)", "var(--sc-alt)", "var(--sc-ink1)", "var(--sc-ink2)",
                    "var(--sc-muted)", "var(--sc-lv1)", "var(--sc-strip-bg)", "var(--sc-strip-fg)", "var(--sc-streak-fg)",
                ) if b.act == 1]
                self.assertEqual(len(blocks), 19)
                for b in blocks:
                    self.assertLessEqual(b.x1, rp._SIG_BAY1[1] + 1e-6, f"{b.side} block right edge {b.x1}")
                    divider_left = 386 - 22 * (b.y1 - 20) / 158.5
                    self.assertGreaterEqual(divider_left - b.x1, 10.0, f"Act I block x1={b.x1} y1={b.y1} only {divider_left - b.x1:.1f}px before the divider")

    def test_identity_signature_docks_margins_and_flight_bounds(self) -> None:
        import build_readme_examples as bre

        theme = rp.THEMES["01_gemini"]
        ge = rp.GlyphEngine(rp.ATLAS_PATH)
        glyph_defs: dict[str, str] = {}
        cfg = bre.lorem_ipsum_config()
        parts = rp._identity_parts(bre.LOREM_OWNER, cfg, theme, ge, glyph_defs, bre.LOREM_RIBBONS)
        for act in (1, 2):
            boxes = self._docked_boxes(parts, act)
            mark = [b for k, b in boxes if k == "g"]
            self.assertAlmostEqual(mark[-1][2] - mark[0][0], 202)
            for cy in rp._ID_RIBBON_CENTERS:
                line = [b for k, b in boxes if k == "r" and b[1] < cy < b[3]]
                self.assertEqual(line[0][0], mark[0][0])
            self.assertAlmostEqual(line[-1][2], mark[-1][2])
        # Three words on the first left wing and two on the second, each with one slash.
        left3 = [b for k, b in self._docked_boxes(parts, 3) if k == "r" and b[2] < 300.0]
        self.assertEqual(len(left3), 7)
        self.assertLessEqual(max(b[2] for b in left3), 106.1)
        self._assert_ribbon_ink(parts, bre.LOREM_RIBBONS, theme)
        svg = rp.build_identity_signature_svg(bre.LOREM_OWNER, "01_gemini", cfg, stats=bre.lorem_ipsum_stats())
        self._assert_flight_inside(svg, parts, rp._ID_FLIGHT_BOUNDS, "lite")

    def test_identity_wings_and_direct_upload_budget(self) -> None:
        ge = rp.GlyphEngine(rp.ATLAS_PATH)
        theme = rp.THEMES["01_gemini"]
        for owner, cfg in identity_cases():
            with self.subTest(owner=owner, ribbons=cfg.ribbons):
                parts = rp._identity_parts(owner, cfg, theme, ge, {}, rp.derive_ribbons(cfg, {}, ge))
                for act in (1, 2, 3):
                    boxes = self._docked_boxes(parts, act)
                    self._assert_boxes_inside(boxes, rp._ID_SAFE, f"lite Act {act}")
                    self._assert_boxes_disjoint(boxes, f"lite Act {act}")
                for _, (left, _, right, _) in boxes:
                    self.assertTrue(right <= 106.1 or left >= 389.9, (left, right))
                for left_wing in (True, False):
                    wing = [p for p in parts if p.kind == "g" and (p.x + p.dock3 < 248) == left_wing]
                    outer, inner = (wing[0], wing[-1]) if left_wing else (wing[-1], wing[0])
                    self.assertGreater(outer.squish[0], inner.squish[0])

                for mode in ("auto", "dark"):
                    svg = rp.build_identity_signature_svg(owner, "01_gemini", cfg, signature_theme=mode)
                    self.assertLessEqual(len(svg.encode()), 197_500)
                    self.assertNotIn("<image", svg)
                    self.assertIn("--sc-rib2:#EAE7FA", svg)
                    if mode == "auto":
                        self.assertIn("--sc-rib2:#1D1A3D", svg)
                pulses = self._landing_scales(svg)
                self.assertEqual(len(pulses), 4)
                for pulse in pulses:
                    boxes = self._docked_boxes(parts, 3, pulse)
                    self._assert_boxes_inside(boxes, rp._ID_SAFE, f"lite landing {pulse}")
                    self._assert_boxes_disjoint(boxes, f"lite landing {pulse}")
                # Inspect the emitted CSS and static transforms used for these exact boxes.
                static = ET.fromstring(rp.build_identity_signature_svg(owner, "01_gemini", cfg, pose_override=3))
                for i, part in enumerate(parts):
                    name = f"{part.kind}{i}"
                    sx, sy = part.squish
                    self.assertLess(sx, .79)
                    self.assertTrue(1.09 <= sy <= 1.15)
                    track = re.search(rf"@keyframes {name}{{((?:[^{{}}]|\{{[^{{}}]*\}})*)\}}", svg)
                    assert track is not None
                    self.assertIn(f"transform:scale({sx:g},{sy:g});translate:{part.dock3:g}px", track[1])
                    node = static.find(f'.//*[@class="{name}"]')
                    assert node is not None
                    x, y, ax, ay, ox, oy = map(float, re.findall(r"-?[\d.]+", node.attrib["transform"]))
                    self.assertEqual((ax, ay), (sx, sy))
                    self.assertAlmostEqual(x + ox, part.dock3)
                    self.assertAlmostEqual(y + oy, 0)
                    self.assertEqual((-ox, -oy), (round(part.x, 1), round(part.y, 1)))

    def test_signature_showcase_retina_density(self) -> None:
        root = ET.parse(REPO_ROOT / "examples/01_gemini_signature.svg")
        images = root.findall(".//{*}image")
        self.assertEqual(len(images), 48)
        for image in images:
            key = image.attrib["id"]
            with self.subTest(key=key):
                w, h, _ = webp_coverage(base64.b64decode(image.attrib["href"].split(",")[1]))
                density = min(w / float(image.attrib["width"]), h / float(image.attrib["height"]))
                self.assertGreaterEqual(density, 1.02 if key.startswith("sig_sv") else 1.35)

    def test_signature_popout_clears_canvas_for_whole_exposure(self) -> None:
        import build_readme_examples as bre

        raw = rp.build_signature_svg(bre.LOREM_OWNER, "01_gemini", bre.lorem_ipsum_stats(),
                                     bre.LOREM_SYNC_DATE, bre.lorem_ipsum_config(quality=100))
        example = (REPO_ROOT / "examples/01_gemini_signature.svg").read_text(encoding="utf-8")
        holds = {"s1", "s2_body", "s2_crystal", "s3"}
        idles = {f"s{act}_i{i}" for act, count in enumerate((2, 3, 3), 1) for i in range(count)}
        cels = {f"sv{act}_{j:02d}" for act in (1, 2, 3) for j in range(12)}
        for quality, svg in ((25, example), (100, raw)):
            root = ET.fromstring(svg)
            tracks = keyframe_tracks(root.findtext("{*}style") or "")
            self.assertIn("sigTravel 13500ms cubic-bezier(.33333,0,.66667,1)", svg)
            stops = re.findall(r"([\d.,%]+)\{([^}]+)\}", tracks["sigTravel"])
            # CSS interpolates translate and transform independently.
            def axis(pattern: str) -> list[tuple[float, float]]:
                return [(float(pct), float(value[1])) for times, rule in stops if (value := re.search(pattern, rule))
                        for pct in re.findall(r"([\d.]+)%", times)]

            xs, ys = axis(r"translate:([-\d.]+)px"), axis(r"translateY\(([-\d.]+)px")
            uses = {u.attrib["href"][5:]: u for u in root.findall('.//*[@class="sig-travel"]/{*}use')}
            images = {im.attrib["id"][4:]: im for im in root.findall(".//{*}image")}
            self.assertEqual(set(uses), cels)
            self.assertEqual(set(images), holds | idles | cels)
            for key, image in images.items():
                with self.subTest(quality=quality, layer=key):
                    data = base64.b64decode(image.attrib["href"].split(",")[1])
                    w, h, (l, t, r, b) = webp_coverage(data)
                    x, y, width, height = (float(image.attrib[k]) for k in ("x", "y", "width", "height"))
                    if quality == 100:
                        master = rp.CHARS_DIR / "01_gemini" / "sig_cels" / f"{key}.webp"
                        self.assertTrue(data == master.read_bytes(), "raw tier re-encoded a master")
                        self.assertGreater(min(l, t, w - r), 0, "silhouette already cut at bake time")
                        self.assertGreaterEqual(min(w / width, h / height), 1.49 if key in cels else 1.94)
                    left, top, right = x + l * width / w, y + t * height / h, x + r * width / w
                    if key in cels:
                        events = re.findall(r"([\d.]+)%\s*\{\s*visibility: (visible|hidden)", tracks["svis_" + key])
                        start = next(float(p) for p, state in events if state == "visible")
                        end = next((float(p) for p, state in events if state == "hidden" and float(p) > start), 100.)
                        dx0, dx1 = travel_range(xs, start, end)
                        dy0, _ = travel_range(ys, start, end)
                        origin = uses[key].attrib
                        left += float(origin["x"]) + dx0
                        right += float(origin["x"]) + dx1
                        top += float(origin["y"]) + dy0
                        self.assertGreaterEqual(y + b * height / h + float(origin["y"]) + dy0, 178.5)
                    elif key == "s2_crystal":
                        left, top, right = left - 1, top - 4, right + 4
                    else:
                        self.assertLess(top, 20)
                        if key.startswith("s1"):
                            self.assertGreater(right, 610)
                            self.assertLessEqual(right, 677.5)
                        elif key.startswith("s2"):
                            self.assertLess(left, 24)
                            self.assertGreaterEqual(left, 2.5)
                        else:
                            self.assertAlmostEqual((left + right) / 2, 317, delta=2.5)
                    # Even a single nonzero sample at either side or the roof fails.
                    self.assertGreaterEqual(min(left, 680 - right, top), 2, (left, top, right))

    def test_signature_header_and_all_data_blocks_clear_the_silhouette(self) -> None:
        import build_readme_examples as bre

        theme, ge = rp.THEMES["01_gemini"], rp.GlyphEngine(rp.ATLAS_PATH)
        stats = bre.lorem_ipsum_stats()
        sig_dir = rp.CHARS_DIR / "01_gemini" / "sig_cels"
        meta = json.loads((sig_dir / "meta.json").read_text(encoding="utf-8"))
        svg = (REPO_ROOT / "examples/01_gemini_signature.svg").read_text(encoding="utf-8")
        layouts = [rp._sig_build_header(owner, cfg, theme, ge, {}, rp.derive_ribbons(cfg, stats, ge),
                                        "var(--sc-ink1)", "var(--sc-ink2)", "var(--sc-muted)")[0]
                   for owner, cfg in identity_cases()]
        blocks = rp._sig_build_data_blocks(
            bre.LOREM_OWNER, stats, bre.LOREM_SYNC_DATE, theme, ge, {}, "var(--sc-bg)", "var(--sc-alt)",
            "var(--sc-ink1)", "var(--sc-ink2)", "var(--sc-muted)", "var(--sc-lv1)", "var(--sc-strip-bg)",
            "var(--sc-strip-fg)", "var(--sc-streak-fg)",
        )
        self.assertEqual(len(blocks), 42)
        for act in (1, 2, 3):
            pulses = [(1., 1.), *self._landing_scales(svg)] if act == 3 else [(1., 1.)]
            ink = [box for parts in layouts for pulse in pulses for _, box in self._docked_boxes(parts, act, pulse)]
            for block in blocks:
                if block.act != act:
                    continue
                left, right = {1: (36, 354), 2: (314, 598), 3: (34, 164) if block.side == "L" else (470, 598)}[act]
                self.assertTrue(left <= block.x0 < block.x1 <= right)
                ink.append((block.x0, block.y0, block.x1, block.y1))
            for key, (x, y, width, height) in meta.items():
                if not key.startswith(f"s{act}"):
                    continue
                w, h, (l, t, r, b) = webp_coverage((sig_dir / f"{key}.webp").read_bytes())
                # Even the full alpha bounding box must clear every block, including
                # both extrema of the independent crystal's float.
                x0, x1 = x + l * width / w, x + r * width / w
                y0, y1 = y + t * height / h, y + b * height / h
                if key == "s2_crystal":
                    x0, x1, y0, y1 = x0 - 1, x1 + 4, y0 - 4, y1 + 1
                for left, top, right, bottom in ink:
                    self.assertTrue(x1 <= left or right <= x0 or y1 <= top or bottom <= y0,
                                    f"{key} overlaps ink at {(left, top, right, bottom)}")

    def test_character_alpha_masks_never_touch_resting_ink(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Optional Pillow dependency not installed (alpha-mask audit needs WebP decoding)")

        import build_readme_examples as bre

        theme = rp.THEMES["01_gemini"]
        ge = rp.GlyphEngine(rp.ATLAS_PATH)
        st = bre.lorem_ipsum_stats()
        cfg = bre.lorem_ipsum_config()
        sig_dir = rp.CHARS_DIR / "01_gemini" / "sig_cels"
        # Audit the actual WebP rows at their native resolution, including the
        # independent crystal strip, both breeze poses and the static composites.
        svg = rp.build_identity_signature_svg(bre.LOREM_OWNER, "01_gemini", cfg, stats=st)
        strips = json.loads((sig_dir / "id_strips.json").read_text(encoding="utf-8"))
        b64s = re.findall(r'data:image/webp;base64,([^"]+)', svg)
        self.assertEqual(len(b64s), 3)
        self.assertEqual(set(strips["hold_rows"]), {"p1", "p2", "p3", "p1_i1", "p2_i2", "p3_i2"})

        def alpha(b64: str) -> Image.Image:
            return Image.open(io.BytesIO(base64.b64decode(b64))).getchannel("A")

        def strip_row(im: Image.Image, layer: str, row: int) -> Image.Image:
            h = strips[f"{layer}_th"]
            y = row * (h + strips[f"{layer}_pad"])
            return im.crop((0, y, im.width, y + h))

        holds = alpha(b64s[1])
        self.assertGreaterEqual(holds.width / strips["hold_w"], 1.35)
        self.assertGreaterEqual(strips["hold_th"] / 142, 1.35)
        crystal = strip_row(alpha(b64s[0]), "crys", 1)
        layouts = [rp._identity_parts(owner, config, theme, ge, {}, rp.derive_ribbons(config, {}, ge))
                   for owner, config in identity_cases()]
        for act in (1, 2, 3):
            pulses = [(1., 1.)]
            if act == 3:
                pulses.extend(self._landing_scales(svg))
            boxes = [box for layout in layouts for pulse in pulses for box in self._docked_boxes(layout, act, pulse)]
            layers = [(key, strip_row(holds, "hold", row), strips["hold_row_x0s"][str(row)], strips["hold_w"])
                      for key, row in strips["hold_rows"].items() if key.startswith(f"p{act}")]
            layers.append(("static", alpha(strips["static_holds_b64"][str(act)]),
                           strips["static_hold_x0s"][str(act)], strips["hold_w"]))
            if act == 2:
                layers.append(("crystal", crystal, strips["crys_x0"], strips["crys_w"]))
            for key, tile, x0, width in layers:
                bounds = tile.getbbox()
                self.assertIsNotNone(bounds, f"empty Act {act} {key}")
                assert bounds is not None
                self.assertGreater(bounds[1], 0, f"clipped Act {act} {key}")
                self.assertLess(bounds[1] * 142 / tile.height, 42, f"Act {act} {key} stays below the roof")
                if key != "crystal":
                    self.assertAlmostEqual(bounds[3] * 142 / tile.height, 136, delta=1)
                    if act == 1:
                        self.assertGreater(x0 + bounds[2] * width / tile.width, 478)
                    if act == 2:
                        self.assertLess(x0 + bounds[0] * width / tile.width, 18)
                # Include both extrema of the floating stars' travel in a single crop.
                bob = 3 if key == "crystal" else 0
                if act == 3:
                    band = tile.crop((0, math.floor(52 * tile.height / 142), tile.width, math.ceil(128 * tile.height / 142)))
                    x1, _, x2, _ = band.getbbox()
                    self.assertAlmostEqual((x2 - x1) * width / tile.width, 277, delta=2)
                    self.assertAlmostEqual(x0 + (x1 + x2) / 2 * width / tile.width, 248, delta=2)
                for kind, (l, t, r, b) in boxes:
                    crop = (math.floor((l - x0) * tile.width / width), math.floor((t - bob) * tile.height / 142),
                            math.ceil((r - x0) * tile.width / width), math.ceil((b + bob) * tile.height / 142))
                    self.assertIsNone(tile.crop(crop).getbbox(), f"Act {act} {key} overlaps {kind} at {crop}")

    def test_signature_transition_colors_match_adjacent_holds(self) -> None:
        """Decode the actual showcase WebPs, including the daily signature's second encode."""
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("NumPy and Pillow required to audit the embedded WebP colors")

        def decode(data: str):
            return np.asarray(Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA"), dtype=np.int16)

        def skin(frame):
            r, g, b, a = frame.transpose(2, 0, 1)
            return frame[(a == 255) & (r > 240) & (g > 185) & (b > 160) & (r - b > 18), :3]

        def check(holds, cels):
            # Pool by visible skin area. A back view may show only a few fingertips.
            count = len(cels) // 3
            for i in range(3):
                target = (skin(holds[i]).mean(0) + skin(holds[(i + 1) % 3]).mean(0)) / 2
                samples = np.vstack([skin(frame) for frame in cels[i * count:(i + 1) * count]])
                self.assertGreater(len(samples), 500)
                np.testing.assert_allclose(samples.mean(0), target, atol=2.5, err_msg=f"Act {i + 1} flight")

        daily = (REPO_ROOT / "examples/01_gemini_signature.svg").read_text(encoding="utf-8")
        frames = dict(re.findall(r'id="sig_(s[^"]+)"[^>]*?data:image/webp;base64,([^"]+)', daily))
        check([decode(frames[k]) for k in ("s1", "s2_body", "s3")],
              [decode(frames[f"sv{act}_{j:02}"]) for act in (1, 2, 3) for j in range(12)])
        lite = (REPO_ROOT / "examples/01_gemini_signature_lite.svg").read_text(encoding="utf-8")
        _, holds, cels = re.findall(r'data:image/webp;base64,([^"]+)', lite)
        strips = json.loads((rp.CHARS_DIR / "01_gemini/sig_cels/id_strips.json").read_text(encoding="utf-8"))

        def rows(image, layer, count):
            h = strips[layer + "_th"]
            step = h + strips[layer + "_pad"]
            return [image[i * step:i * step + h] for i in range(1, count + 1)]

        check(rows(decode(holds), "hold", 3), rows(decode(cels), "cel", 12))

    def test_cel_tone_preserves_edges_whites_and_shadows(self) -> None:
        try:
            import numpy as np
            import bake_signature_cels as bake
        except ImportError:
            self.skipTest("Optional cel baking dependencies unavailable")
        pixels = np.array([[[249, 212, 205, a] for a in (0, 127, 254, 255)] +
                           [[255, 255, 255, 255], [48, 30, 24, 255]]], dtype=np.uint8)
        original = pixels.copy()
        bake._match_cel_tone(pixels, np.array([253, 222, 212]))
        np.testing.assert_array_equal(pixels[0, 3], [253, 222, 212, 255])
        np.testing.assert_array_equal(pixels[0, :3], original[0, :3])
        np.testing.assert_array_equal(pixels[0, 4:], original[0, 4:])

    def test_http_json_retries_transient_tls_timeout_and_fails_fast_on_404(self) -> None:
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

    def test_quality_tier_monotonic_scaling_and_validation(self) -> None:
        for bad_q in (0, 19, 101, True, False, "50", 50.0):
            with self.assertRaises(ValueError):
                rp.validate_quality(bad_q)
            with self.assertRaises(ValueError):
                rp.ProfileConfig(quality=bad_q)  # type: ignore[arg-type]

        with tempfile.TemporaryDirectory() as td:
            p_ok = Path(td) / "ok.toml"
            p_ok.write_text("quality = 75\n", encoding="utf-8")
            self.assertEqual(rp.load_profile_config(p_ok).quality, 75)
            p_bad = Path(td) / "bad.toml"
            p_bad.write_text("quality = 10\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                rp.load_profile_config(p_bad)

        st = sample_stats("ada-lovelace")
        d = dt.date(2026, 12, 25)
        svg_25 = rp.build_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=25))
        svg_50 = rp.build_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=50))
        svg_100 = rp.build_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=100))
        b25, b50, b100 = len(svg_25.encode("utf-8")), len(svg_50.encode("utf-8")), len(svg_100.encode("utf-8"))
        self.assertLess(b25, b50)
        self.assertLess(b50, b100)
        self.assertLess(b50, 5_242_880, "Default quality=50 must stay safely below GitHub Camo's 5 MiB ceiling")

        sig_25 = rp.build_signature_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=25))
        sig_50 = rp.build_signature_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=50))
        sig_99 = rp.build_signature_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=99))
        sig_100 = rp.build_signature_svg("ada-lovelace", "01_gemini", st, d, rp.ProfileConfig(quality=100))
        self.assertLess(len(sig_25.encode("utf-8")), len(sig_50.encode("utf-8")))
        self.assertLess(len(sig_50.encode("utf-8")), len(sig_99.encode("utf-8")))
        self.assertLess(len(sig_99.encode("utf-8")), len(sig_100.encode("utf-8")))

    def test_readme_lorem_ipsum_examples_valid_and_within_budget(self) -> None:
        import build_readme_examples as bre

        st = bre.lorem_ipsum_stats()
        cfg = bre.lorem_ipsum_config("01_gemini")
        self.assertEqual(st["owner"], "lorem-ipsum")
        self.assertEqual(len(st["top_repos"]), 4)
        self.assertEqual(sum(w for _, w in st["languages"]), 1_000_000)
        self.assertEqual(cfg.character, "01_gemini")
        self.assertEqual(cfg.quality, 25)

        p_svg_path = REPO_ROOT / "examples/01_gemini_profile.svg"
        sig_svg_path = REPO_ROOT / "examples/01_gemini_signature.svg"
        s_svg_path = REPO_ROOT / "examples/01_gemini_signature_lite.svg"
        self.assertTrue(p_svg_path.is_file())
        self.assertTrue(sig_svg_path.is_file())
        self.assertTrue(s_svg_path.is_file())

        p_bytes = p_svg_path.read_bytes()
        sig_bytes = sig_svg_path.read_bytes()
        s_bytes = s_svg_path.read_bytes()
        self.assertLessEqual(len(p_bytes), 2_200_000)
        self.assertGreater(len(p_bytes), 1_000_000)
        self.assertLessEqual(len(sig_bytes), 720 * 1024)
        self.assertGreater(len(sig_bytes), 200_000)
        self.assertLessEqual(len(s_bytes), 197_500)

        p_txt = p_bytes.decode("utf-8")
        sig_txt = sig_bytes.decode("utf-8")
        s_txt = s_bytes.decode("utf-8")
        p_root = ET.fromstring(p_txt)
        sig_root = ET.fromstring(sig_txt)
        s_root = ET.fromstring(s_txt)
        self.assertEqual(p_root.attrib["viewBox"], "0 0 1040 430")
        self.assertEqual(sig_root.attrib["viewBox"], "0 0 680 180")
        self.assertEqual(s_root.attrib["viewBox"], "0 0 548 142")
        self.assertIn("lorem-ipsum // GitHub Profile", p_txt)
        self.assertIn("lorem-ipsum // GitHub Signature", sig_txt)
        self.assertIn("lorem-ipsum // GitHub Identity Signature", s_txt)
        self.assertNotIn("<image", s_txt)
        home_lc = str(Path.home()).lower()
        for forbidden in ("dsssyc", home_lc):
            self.assertNotIn(forbidden, p_txt.lower())
            self.assertNotIn(forbidden, sig_txt.lower())
            self.assertNotIn(forbidden, s_txt.lower())

        for readme_name in ("README.md", "README.en.md"):
            rd = (REPO_ROOT / readme_name).read_text(encoding="utf-8")
            self.assertIn("./examples/01_gemini_profile.svg", rd)
            self.assertIn("./examples/01_gemini_signature.svg", rd)
            self.assertIn("./examples/01_gemini_signature_lite.svg", rd)


if __name__ == "__main__":
    unittest.main()
