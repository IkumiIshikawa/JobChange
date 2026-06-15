#!/bin/bash
# セットアップスクリプト
set -e

echo "=== Instagram Reels 日本語字幕ツール セットアップ ==="
echo ""

# Python パッケージのインストール
echo "[1/3] Pythonパッケージをインストール..."
pip install -q yt-dlp openai-whisper anthropic

echo "[2/3] ffmpegのインストール確認..."
if command -v ffmpeg &> /dev/null; then
    echo "  ✅ ffmpeg は既にインストール済みです"
else
    echo "  ffmpegをインストール中..."
    if command -v apt-get &> /dev/null; then
        sudo apt-get install -y ffmpeg
    elif command -v brew &> /dev/null; then
        brew install ffmpeg
    else
        echo "  ⚠ ffmpegを手動でインストールしてください: https://ffmpeg.org/download.html"
        echo "    (字幕付き動画の生成に必要。翻訳テキストの出力のみなら不要)"
    fi
fi

echo "[3/3] Anthropic APIキーの確認..."
if [ -z "$ANTHROPIC_API_KEY" ]; then
    echo ""
    echo "  ⚠ ANTHROPIC_API_KEY が設定されていません。"
    echo "  以下のコマンドを実行してAPIキーを設定してください:"
    echo ""
    echo "    export ANTHROPIC_API_KEY='your-api-key-here'"
    echo ""
    echo "  APIキーの取得: https://console.anthropic.com/"
    echo ""
    echo "  .envファイルに書いておくと便利です:"
    echo "    echo \"ANTHROPIC_API_KEY='your-key'\" > .env"
    echo "    source .env"
else
    echo "  ✅ ANTHROPIC_API_KEY は設定済みです"
fi

echo ""
echo "=== セットアップ完了 ==="
echo ""
echo "使い方:"
echo "  python reels_translator.py <InstagramリールのURL>"
echo ""
echo "オプション:"
echo "  --no-video  動画を生成せず翻訳テキストのみ出力"
echo "  --no-blur   ウォーターマークのぼかしをスキップ"
echo ""
echo "例:"
echo "  python reels_translator.py https://www.instagram.com/reel/xxxxx/"
echo "  python reels_translator.py https://www.instagram.com/reel/xxxxx/ --no-video"
