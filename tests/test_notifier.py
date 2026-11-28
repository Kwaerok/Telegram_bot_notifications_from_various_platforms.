from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import notifier  # noqa: E402

FAKE_TOKEN = "123456789:AAHfakefakefakefakefakefakefakefake"
# Временные файлы держим внутри репозитория: так тесты работают и в песочницах,
# где системный %TEMP% недоступен на запись.
TEST_TMP_ROOT = Path(__file__).resolve().parents[1] / ".test-tmp"


@contextlib.contextmanager
def temp_dir():
    TEST_TMP_ROOT.mkdir(parents=True, exist_ok=True)
    path = TEST_TMP_ROOT / f"case-{uuid.uuid4().hex[:8]}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


class CleanTextTests(unittest.TestCase):
    def test_strips_tags_and_unescapes(self) -> None:
        self.assertEqual(notifier.clean_text("<b>Привет</b> &amp; пока"), "Привет & пока")

    def test_collapses_whitespace(self) -> None:
        self.assertEqual(notifier.clean_text("  a \n\t  b  "), "a b")

    def test_truncates_with_ellipsis(self) -> None:
        text = notifier.clean_text("x" * 50, limit=10)
        self.assertEqual(len(text), 10)
        self.assertTrue(text.endswith("…"))

    def test_none_and_empty(self) -> None:
        self.assertEqual(notifier.clean_text(None), "")
        self.assertEqual(notifier.clean_text(""), "")


class DetectPlatformTests(unittest.TestCase):
    def test_youtube_handle(self) -> None:
        self.assertEqual(notifier.detect_platform("@somebody"), "youtube")

    def test_youtube_channel_url(self) -> None:
        self.assertEqual(
            notifier.detect_platform("https://www.youtube.com/@somebody"), "youtube"
        )

    def test_youtube_video(self) -> None:
        self.assertEqual(
            notifier.detect_platform("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "youtube_video",
        )
        self.assertEqual(notifier.detect_platform("https://youtu.be/dQw4w9WgXcQ"), "youtube_video")

    def test_twitch(self) -> None:
        self.assertEqual(notifier.detect_platform("https://twitch.tv/nix"), "twitch")

    def test_rss(self) -> None:
        self.assertEqual(notifier.detect_platform("https://example.com/rss.xml"), "rss")

    def test_unknown(self) -> None:
        self.assertIsNone(notifier.detect_platform("просто текст"))


class NormalizeTests(unittest.TestCase):
    def test_channel_id_accepts_uc_ids(self) -> None:
        value = "UC" + "a" * 22
        self.assertEqual(notifier.normalize_channel_id(value), value)

    def test_channel_id_from_url(self) -> None:
        value = "UC" + "a" * 22
        self.assertEqual(
            notifier.normalize_channel_id(f"https://www.youtube.com/channel/{value}/videos"), value
        )

    def test_channel_id_rejects_handles(self) -> None:
        self.assertEqual(notifier.normalize_channel_id("@handle"), "")
        self.assertEqual(notifier.normalize_channel_id(""), "")

    def test_login_from_url(self) -> None:
        self.assertEqual(notifier.normalize_login("https://twitch.tv/Nix/"), "nix")
        self.assertEqual(notifier.normalize_login("Nix"), "nix")


class ConfigTests(unittest.TestCase):
    def test_missing_config_raises(self) -> None:
        with temp_dir() as tmp:
            with self.assertRaises(notifier.ConfigError):
                notifier.load_config(tmp / "config.json")

    def test_defaults_are_applied(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {})
            config = notifier.load_config(path)
        self.assertEqual(config["settings"]["interval_minutes"], 10)
        self.assertTrue(config["settings"]["first_run_silent"])
        self.assertEqual(config["youtube"], [])
        self.assertEqual(config["twitch"], [])
        self.assertEqual(config["rss"], [])

    def test_bad_settings_type_raises(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"settings": {"interval_minutes": "часто"}})
            with self.assertRaises(notifier.ConfigError):
                notifier.load_config(path)

    def test_non_list_section_raises(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": "https://example.com/rss"})
            with self.assertRaises(notifier.ConfigError):
                notifier.load_config(path)

    def test_values_are_coerced(self) -> None:
        with temp_dir() as tmp:
            path = write_json(
                tmp / "config.json",
                {"settings": {"interval_minutes": "15", "first_run_silent": "false"}},
            )
            config = notifier.load_config(path)
        self.assertEqual(config["settings"]["interval_minutes"], 15)
        self.assertFalse(config["settings"]["first_run_silent"])


class SeenStoreTests(unittest.TestCase):
    def test_marks_and_persists(self) -> None:
        with temp_dir() as tmp:
            path = tmp / "seen.json"
            store = notifier.SeenStore(path)
            self.assertTrue(store.is_new("rss:x", "1"))
            store.mark("rss:x", "1")
            self.assertFalse(store.is_new("rss:x", "1"))
            store.save()

            again = notifier.SeenStore(path)
            self.assertFalse(again.is_new("rss:x", "1"))

    def test_caps_history(self) -> None:
        with temp_dir() as tmp:
            store = notifier.SeenStore(tmp / "seen.json")
            for index in range(notifier.MAX_SEEN_PER_SOURCE + 25):
                store.mark("rss:x", f"id-{index}")
            self.assertEqual(len(store.data["sources"]["rss:x"]), notifier.MAX_SEEN_PER_SOURCE)

    def test_recovers_from_broken_file(self) -> None:
        with temp_dir() as tmp:
            path = tmp / "seen.json"
            path.write_text("{ это не json", encoding="utf-8")
            store = notifier.SeenStore(path)
            self.assertEqual(store.data["sources"], {})
            self.assertTrue((tmp / "seen.json.broken").exists())

    def test_telegram_offset_roundtrip(self) -> None:
        with temp_dir() as tmp:
            path = tmp / "seen.json"
            store = notifier.SeenStore(path)
            store.set_offset(42)
            store.save()
            self.assertEqual(notifier.SeenStore(path).get_offset(), 42)


class MessageTests(unittest.TestCase):
    def test_build_message_for_video(self) -> None:
        message = notifier.build_message(
            {
                "kind": "youtube",
                "source": "Канал",
                "title": "Ролик",
                "url": "https://youtu.be/x",
            }
        )
        self.assertIn("🎬 Новое видео", message)
        self.assertIn("Канал", message)
        self.assertIn("https://youtu.be/x", message)

    def test_build_message_skips_empty_fields(self) -> None:
        message = notifier.build_message({"kind": "twitch_end", "source": "Ник"})
        self.assertEqual(message.splitlines()[0], "⚫ Стрим закончился · Ник")

    def test_is_fresh(self) -> None:
        fresh = {"published": datetime.now(timezone.utc) - timedelta(days=1)}
        old = {"published": datetime.now(timezone.utc) - timedelta(days=30)}
        self.assertTrue(notifier.is_fresh(fresh, 7))
        self.assertFalse(notifier.is_fresh(old, 7))
        self.assertTrue(notifier.is_fresh({"published": None}, 7))
        self.assertTrue(notifier.is_fresh(old, 0))


class AddSourceTests(unittest.TestCase):
    def test_adds_then_deduplicates(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": []})
            config = notifier.load_config(path)

            first = notifier.add_source_to_config(
                config, path, "rss", "https://example.com/rss.xml", "Example"
            )
            second = notifier.add_source_to_config(
                config, path, "rss", "https://example.com/rss.xml", "Example"
            )

            self.assertEqual(first, "added")
            self.assertEqual(second, "exists")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["rss"]), 1)


class CliTests(unittest.TestCase):
    def test_parse_args_defaults(self) -> None:
        args = notifier.parse_args([])
        self.assertFalse(args.dry_run)
        self.assertFalse(args.self_check)
        self.assertTrue(args.config.endswith("config.json"))

    def test_dry_run_send_returns_true(self) -> None:
        telegram = notifier.Telegram("DRY-RUN", "0", dry_run=True)
        self.assertTrue(telegram.send("привет"))

    def test_self_check_reports_missing_secrets(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": [{"url": "https://e.com/rss"}]})
            config = notifier.load_config(path)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TELEGRAM_BOT_TOKEN", None)
                os.environ.pop("TELEGRAM_CHAT_ID", None)
                self.assertEqual(notifier.self_check(config), 2)

    def test_self_check_passes_with_credentials(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": [{"url": "https://e.com/rss"}]})
            config = notifier.load_config(path)
            environment = {
                "TELEGRAM_BOT_TOKEN": FAKE_TOKEN,
                "TELEGRAM_CHAT_ID": "-1001234567890",
            }
            with mock.patch.dict(os.environ, environment, clear=False):
                self.assertEqual(notifier.self_check(config), 0)

    def test_main_stops_without_token(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": [{"url": "https://e.com/rss"}]})
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("TELEGRAM_BOT_TOKEN", None)
                os.environ.pop("TELEGRAM_CHAT_ID", None)
                self.assertEqual(notifier.main(["--config", str(path)]), 2)

    def test_main_rejects_broken_token(self) -> None:
        with temp_dir() as tmp:
            path = write_json(tmp / "config.json", {"rss": [{"url": "https://e.com/rss"}]})
            environment = {
                "TELEGRAM_BOT_TOKEN": "AAFtDLZOBbv5qAYDnZc9E1A5RiQ_41gpsr0",
                "TELEGRAM_CHAT_ID": "123456789",
            }
            with mock.patch.dict(os.environ, environment, clear=False):
                self.assertEqual(notifier.main(["--config", str(path)]), 2)


if __name__ == "__main__":
    unittest.main()
