#!/usr/bin/env python3
"""
Instagram Reels → 日本語字幕付き動画 自動変換ツール
使い方: python reels_translator.py <Instagram URL>
"""

import sys
import os
import json
import subprocess
import tempfile
import re
from pathlib import Path
from datetime import timedelta

# --- 設定 ---
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OUTPUT_DIR = Path("output")

# ウォーターマークぼかし対象領域 (x:y:幅:高さ) ピクセル単位
# Instagramはだいたい左下にアカウント名が入る
WATERMARK_REGIONS = [
    "0:ih-120:iw/2:80",   # 左下（アカウント名エリア）
    "0:0:200:60",          # 左上（任意のロゴエリア）
]


def check_dependencies():
    missing = []
    for cmd in ["yt-dlp", "ffmpeg", "ffprobe"]:
        if subprocess.run(["which", cmd], capture_output=True).returncode != 0:
            missing.append(cmd)
    try:
        import whisper
    except ImportError:
        missing.append("openai-whisper (pip install openai-whisper)")
    try:
        import anthropic
    except ImportError:
        missing.append("anthropic (pip install anthropic)")
    return missing


def download_reel(url: str, output_dir: Path) -> Path:
    print(f"[1/5] 動画をダウンロード中: {url}")
    output_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(output_dir / "%(id)s.%(ext)s")
    result = subprocess.run(
        [
            "yt-dlp",
            "--no-warnings",
            "-f", "mp4/best",
            "-o", out_template,
            "--print", "filename",
            "--no-simulate",
            url,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ダウンロード失敗:\n{result.stderr}")

    # ダウンロードされたファイルを探す
    for line in result.stdout.strip().splitlines():
        p = Path(line.strip())
        if p.exists() and p.suffix in (".mp4", ".webm", ".mkv"):
            print(f"  → {p}")
            return p

    # フォールバック: output_dirの最新ファイル
    files = sorted(output_dir.glob("*.*"), key=lambda f: f.stat().st_mtime, reverse=True)
    if files:
        return files[0]
    raise FileNotFoundError("ダウンロードされたファイルが見つかりません")


def transcribe_audio(video_path: Path, language: str = None) -> list[dict]:
    print("[2/5] 音声を文字起こし中 (Whisper)...")
    import whisper

    model = whisper.load_model("base")
    options = {}
    if language:
        options["language"] = language

    result = model.transcribe(str(video_path), **options)
    segments = result["segments"]
    detected_lang = result.get("language", "不明")
    print(f"  → 検出言語: {detected_lang}  セグメント数: {len(segments)}")
    return segments


def translate_segments(segments: list[dict]) -> list[dict]:
    print("[3/5] 日本語に翻訳中 (Claude)...")
    if not ANTHROPIC_API_KEY:
        raise RuntimeError(
            "ANTHROPIC_API_KEY が設定されていません。\n"
            "export ANTHROPIC_API_KEY='your-key' を実行してください。"
        )

    import anthropic

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    # テキストをまとめて翻訳（コスト削減）
    texts = [seg["text"].strip() for seg in segments]
    numbered = "\n".join(f"{i+1}. {t}" for i, t in enumerate(texts))

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": (
                    "以下は動画の字幕テキストです。子育て系のInstagramリール動画の内容です。\n"
                    "各行を自然な日本語に翻訳してください。\n"
                    "番号はそのまま残し、翻訳結果のみ返してください。\n"
                    "例: 1. こんにちは\n\n"
                    + numbered
                ),
            }
        ],
    )

    translated_lines = message.content[0].text.strip().splitlines()
    translated_texts = []
    for line in translated_lines:
        m = re.match(r"^\d+\.\s*(.+)$", line.strip())
        if m:
            translated_texts.append(m.group(1))

    # 翻訳数がセグメント数と合わない場合のフォールバック
    if len(translated_texts) != len(segments):
        print(f"  ⚠ 翻訳行数({len(translated_texts)})とセグメント数({len(segments)})が不一致。調整します。")
        while len(translated_texts) < len(segments):
            translated_texts.append("")
        translated_texts = translated_texts[: len(segments)]

    translated = []
    for seg, jp_text in zip(segments, translated_texts):
        translated.append(
            {
                "start": seg["start"],
                "end": seg["end"],
                "original": seg["text"].strip(),
                "japanese": jp_text,
            }
        )

    print(f"  → 翻訳完了: {len(translated)} 件")
    return translated


def seconds_to_srt_time(secs: float) -> str:
    td = timedelta(seconds=secs)
    total_seconds = int(td.total_seconds())
    ms = int((secs - int(secs)) * 1000)
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def create_srt(translated: list[dict], srt_path: Path):
    print(f"[4/5] SRTファイルを生成: {srt_path}")
    lines = []
    for i, seg in enumerate(translated, 1):
        start = seconds_to_srt_time(seg["start"])
        end = seconds_to_srt_time(seg["end"])
        lines.append(f"{i}")
        lines.append(f"{start} --> {end}")
        lines.append(seg["japanese"])
        lines.append("")
    srt_path.write_text("\n".join(lines), encoding="utf-8")


def print_translation_text(translated: list[dict]):
    print("\n" + "=" * 50)
    print("日本語訳:")
    print("=" * 50)
    for seg in translated:
        start = seconds_to_srt_time(seg["start"])
        end = seconds_to_srt_time(seg["end"])
        print(f"[{start} → {end}]")
        print(f"  原文: {seg['original']}")
        print(f"  日本語: {seg['japanese']}")
        print()


def create_video_with_subtitles(
    video_path: Path,
    srt_path: Path,
    output_path: Path,
    blur_watermarks: bool = True,
):
    print(f"[5/5] 字幕付き動画を生成中: {output_path}")

    # フィルターチェーンを構築
    filter_parts = []

    if blur_watermarks:
        for region in WATERMARK_REGIONS:
            filter_parts.append(f"delogo=x={region.split(':')[0]}:y={region.split(':')[1]}:w={region.split(':')[2]}:h={region.split(':')[3]}:show=0")

    # 字幕フィルター（フォントは日本語対応のものを使用）
    srt_escaped = str(srt_path).replace(":", "\\:")
    subtitle_filter = (
        f"subtitles={srt_escaped}:force_style='"
        "FontName=NotoSansCJK-Regular,FontSize=18,"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
        "BackColour=&H80000000,Outline=2,Shadow=1,"
        "Alignment=2,MarginV=20'"
    )
    filter_parts.append(subtitle_filter)

    filter_chain = ",".join(filter_parts)

    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vf", filter_chain,
        "-c:v", "libx264",
        "-c:a", "aac",
        "-preset", "fast",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  ⚠ ffmpegエラー: {result.stderr[-500:]}")
        print("  → 字幕なし動画のコピーを試みます")
        # フォールバック: 字幕なしでコピー
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(video_path), "-c", "copy", str(output_path)],
            check=True,
        )
    else:
        print(f"  → 完成: {output_path}")


def save_json(translated: list[dict], json_path: Path):
    json_path.write_text(
        json.dumps(translated, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"  → 翻訳データ保存: {json_path}")


def main():
    if len(sys.argv) < 2:
        print("使い方: python reels_translator.py <Instagram URL>")
        print("例:     python reels_translator.py https://www.instagram.com/reel/xxxxx/")
        sys.exit(1)

    url = sys.argv[1]
    make_video = "--no-video" not in sys.argv
    blur_wm = "--no-blur" not in sys.argv

    # 依存関係チェック
    missing = check_dependencies()
    if missing:
        print("⚠ 以下のパッケージ/ツールが必要です:")
        for m in missing:
            print(f"  - {m}")
        print("\nセットアップ方法: bash setup.sh")
        sys.exit(1)

    OUTPUT_DIR.mkdir(exist_ok=True)

    try:
        # 1. ダウンロード
        video_path = download_reel(url, OUTPUT_DIR / "downloads")

        # 2. 文字起こし
        segments = transcribe_audio(video_path)

        # 3. 翻訳
        translated = translate_segments(segments)

        # 4. SRTファイル生成
        base_name = video_path.stem
        srt_path = OUTPUT_DIR / f"{base_name}_ja.srt"
        create_srt(translated, srt_path)

        # 翻訳テキストを表示
        print_translation_text(translated)

        # JSONで保存
        save_json(translated, OUTPUT_DIR / f"{base_name}_translation.json")

        # 5. 動画生成（ffmpegがある場合）
        if make_video:
            ffmpeg_available = subprocess.run(["which", "ffmpeg"], capture_output=True).returncode == 0
            if ffmpeg_available:
                output_video = OUTPUT_DIR / f"{base_name}_ja.mp4"
                create_video_with_subtitles(video_path, srt_path, output_video, blur_wm)
            else:
                print("\n[5/5] ffmpegがインストールされていないため動画生成をスキップします。")
                print(f"  SRTファイルはこちら: {srt_path}")
                print("  ffmpegインストール後に再実行すると字幕付き動画を生成できます。")

        print("\n✅ 完了!")
        print(f"  出力フォルダ: {OUTPUT_DIR.absolute()}")

    except KeyboardInterrupt:
        print("\n中断されました")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ エラー: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
