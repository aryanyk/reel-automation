from __future__ import annotations

import argparse
import glob
import os
import subprocess
import tempfile
from pathlib import Path

import requests
import yt_dlp

TELEGRAM_API = "https://api.telegram.org"
MAX_TELEGRAM_BYTES = 49_000_000  # Keep a little below Telegram's 50 MB Bot API limit.


def telegram_call(method: str, data: dict, video_path: Path | None = None) -> dict:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    url = f"{TELEGRAM_API}/bot{token}/{method}"

    if video_path:
        with video_path.open("rb") as video:
            response = requests.post(
                url,
                data=data,
                files={"video": (video_path.name, video, "video/mp4")},
                timeout=(30, 600),
            )
    else:
        response = requests.post(url, json=data, timeout=30)

    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram API request failed"))
    return payload


def notify(chat_id: str, message: str, reply_to: str | None = None) -> None:
    data = {"chat_id": chat_id, "text": message}
    if reply_to:
        data["reply_parameters"] = {"message_id": int(reply_to)}
    telegram_call("sendMessage", data)


def download_video(url: str, output_dir: Path) -> Path:
    options = {
        "format": "bv*+ba/b",
        "outtmpl": str(output_dir / "source.%(ext)s"),
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        "js_runtimes": {"node": {}},
    }

    with yt_dlp.YoutubeDL(options) as downloader:
        downloader.download([url])

    candidates = [
        Path(p) for p in glob.glob(str(output_dir / "source.*"))
        if not p.endswith((".part", ".json", ".jpg", ".webp", ".description"))
    ]
    candidates = [p for p in candidates if p.is_file() and p.stat().st_size > 0]
    if not candidates:
        raise RuntimeError("yt-dlp finished but no downloaded video file was found.")
    return max(candidates, key=lambda p: p.stat().st_size)


def encode_vertical(source: Path, output: Path, crf: int) -> None:
    command = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(source),
        "-map", "0:v:0", "-map", "0:a?",
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=increase,"
        "crop=1080:1920,setsar=1",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-map_metadata", "0",
        "-movflags", "+faststart",
        str(output),
    ]
    subprocess.run(command, check=True)


def process(url: str, chat_id: str, reply_to: str | None) -> None:
    notify(chat_id, "⏳ Downloading your video…", reply_to)

    with tempfile.TemporaryDirectory(prefix="reel-job-") as temp:
        workdir = Path(temp)
        source = download_video(url, workdir)
        output = workdir / "reel_9x16.mp4"

        notify(chat_id, "🎬 Converting to 9:16…", reply_to)
        encode_vertical(source, output, crf=23)

        if output.stat().st_size > MAX_TELEGRAM_BYTES:
            notify(chat_id, "The first export is too large for Telegram. Compressing it further…", reply_to)
            encode_vertical(source, output, crf=28)

        if output.stat().st_size > MAX_TELEGRAM_BYTES:
            raise RuntimeError(
                "The processed video is still over Telegram's 50 MB upload limit. "
                "This can happen with longer or high-bitrate videos."
            )

        notify(chat_id, "⬆️ Uploading the processed video…", reply_to)
        telegram_call(
            "sendVideo",
            {
                "chat_id": chat_id,
                "caption": "Done — converted to 9:16 (1080 × 1920).",
                "supports_streaming": True,
            },
            video_path=output,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--chat-id", required=True)
    parser.add_argument("--reply-to")
    args = parser.parse_args()

    try:
        process(args.url, args.chat_id, args.reply_to)
    except Exception as exc:
        # Keep the user-facing message useful without dumping credentials or full tracebacks.
        try:
            notify(args.chat_id, f"❌ Could not process this link:\n{str(exc)[:700]}", args.reply_to)
        finally:
            raise


if __name__ == "__main__":
    main()
