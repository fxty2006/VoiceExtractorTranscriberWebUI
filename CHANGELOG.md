# Changelog

All notable changes to **Voice Extractor & Transcriber WebUI** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.2.0] - 2026-12-21

完全ローカル日本語翻訳（NLLB-200 / 任意 GGUF＋折りたたみ詳細設定）、3層モデル管理＆無料 Hugging Face 検索（自動 DL 禁止）、タイムスタンプ編集・字幕オーバーレイ＆全画面プレビュー、プロジェクト保存・再開（軽量 JSON＋Temp 保護／履歴削除時同時削除）、および掛け声・吐息の非言語音補完オプション（ハイブリッド方式）を追加した機能拡張リリース。

### Added
- **操作性・タイムスタンプ微調整・全画面字幕プレビュー（Phase 2）**
  - 全4プレイヤー（元ファイル・トラックA・トラックB・リアルタイムブレンド試聴）を `[⏮] [▶/⏸] [⏹]` の 3 ボタン構成へ統一
  - テキスト欄での `[MM:SS.xx --> MM:SS.xx]` 直接編集および全体タイミング一括補正バー（`-0.5s` / `-0.1s` / `0.0s リセット` / `+0.1s` / `+0.5s`、0秒未満クランプ）
  - 同期映像モニター上の字幕オーバーレイ（`OFF` / `日本語訳` / `原文` / `2段`）および音声のみモード向け字幕帯
  - 字幕ごと全画面表示ボタン（下部ミニ操作バー付き・再生中無操作 2.5 秒で操作 UI とカーソルを自動フェードアウト）
- **統一モデル管理基盤・無料 Hugging Face Hub 検索（Phase 3）**
  - 外部 JSON カタログ（`app/asr_models.json` / `app/translator_models.json`）、無料 Hugging Face Hub 検索、およびローカル手動配置スキャンの 3 層管理（`app/model_registry.py`、`static/js/model_manager.js`）
  - 勝手なダウンロード禁止（`local_files_only=True`・確認ダイアログ `confirmed=True` 必須）、補助ファイル（`mmproj` / `imatrix` / `lora` / `adapter` 等）・分割パート・極小 GGUF の 2 段構えガード、非対応／破損モデルのグレーアウト保護
  - GPU VRAM 自動診断バナー、`faster-whisper` モデル選択、`🧹 メモリ解放` ボタン（`/api/models/unload`）
- **完全ローカル日本語翻訳 ＆ GGUF 詳細設定（Phase 4）**
  - `app/translator.py`（`NLLB-200-distilled-600M` CT2 INT8 および任意 `.gguf` ローカル LLM、`create_chat_completion()` 適用・出力整形・VRAM 自動スワップ／常駐・OOM CPU フォールバック）
  - Step 4 日本語翻訳ボタン、目立つ自動翻訳チェック（初期値 OFF）、日本語訳編集欄、Step 5 の `_transcript_ja.txt` / `_subtitles_ja.srt` / `_subtitles_bilingual.srt` 出力対応
  - GGUF 翻訳の折りたたみ詳細設定 UI（システムプロンプト・`temperature`・`repeat_penalty`・`max_tokens`、`config.json` 永続化・標準文挿入・初期値リセット）
  - 任意導入バッチ `setup_gguf.bat`（`llama-cpp-python`）
- **プロジェクト保存・再開・履歴管理（軽量 JSON 方式）**
  - `app/project_manager.py` / `static/js/project_manager.js` およびヘッダー右側 `💾 プロジェクト` モーダル
  - 作業状態・編集後テキスト・翻訳・タイムスタンプ補正・波形データ・各種設定を `projects/<project_id>.json` に保存／復元（重い動画・WAV はコピーせず参照）
  - 保存済みプロジェクトが参照中の `temp_preview/<session_id>/` を一括削除から自動保護し、履歴削除時は安全ガード（共有参照・現在作業中は保持）付きで関連 Temp フォルダを同時削除
- **掛け声・吐息の非言語音補完オプション（Phase 5・ハイブリッド方式）**
  - `app/asr_aux.py`: Whisper の既存時刻・本文を破壊せず、空白区間（無音除外付き）のみ `SenseVoice`（`funasr`）または音声 LLM（`Qwen2-Audio` 等 `.safetensors` / `transformers`）で補完・マージ（初期値 OFF・任意依存 `setup_asr_aux.bat`）

### Changed
- **エラー通知改善**: UI エラートーストを自動消去なし（`📋 コピー` / `✕ 閉じる` 付き）へ変更し、バックグラウンドジョブ例外を CMD へ詳細出力（`_log_job_error()`）
- **バージョン更新**: `server.py` / `static/index.html` / `README.md` を `v0.2.0` へ更新
- **`.gitignore` 更新**: 保存済み作業履歴 JSON（`projects/`）を Git 管理対象から除外

### Fixed
- ダークテーマ時に数値入力欄（`input[type="number"]`）の背景が白く浮く表示不具合を修正（`static/css/style.css`）
- `job_manager.create_job("model_download")` の引数漏れ、DL モーダル・トーストの重なり順、DL ボタン幅の崩れを修正

---

## [0.1.1] - 2026-12-20

セットアップ／アップデート時の Python 検出・GPU 世代別 PyTorch 導入・CUDA DLL 競合に関する不具合を修正し、VRAM 容量に応じた文字起こし `compute_type` 自動選択を追加したメンテナンスリリース。

### Fixed
- `setup_venv.bat`: `py -3.12` 未導入環境でエラー文言を誤検出する不具合を修正（探索順 `D:\Python312` → `py -3.12` → `3.11` → `3.10` → `python` に加え、`if exist` による実在検証を追加）
- `setup_venv.bat`: Python バージョン（3.10〜3.12 / 64-bit）の検証と、非対応時の Python 3.12 (64-bit) 導入案内・URL 表示を追加
- `setup_venv.bat` / `update.bat`: `--extra-index-url` による CPU 版 PyTorch 誤導入および Pascal 世代（GTX 1060 等の `sm_6x`）非対応問題を修正し、`nvidia-smi` の Compute Capability に応じた `--index-url` 排他指定（`6.x` → `cu124` / `7.0+` → `cu128` / GPU なし → CPU）の2段階導入へ変更
- `setup_venv.bat` / `update.bat`: `torch` と `ctranslate2` の CUDA DLL バージョン不一致（`WinError 127`）を解消するため、不要な `nvidia-cublas-cu12` / `nvidia-cuda-runtime-cu12` 個別導入を廃止し、`torch\lib` の CUDA DLL 3点（`cublas64_12.dll` / `cublasLt64_12.dll` / `cudart64_12.dll`）のみをコピー統一・`nvblas64_12.dll` を削除する処理に変更

### Changed
- `app/transcriber.py`: `faster-whisper` の CUDA `compute_type` を自動判定化（VRAM 5.5GB 以上：`float16` → `bfloat16` → `float32` → `int8_float32` → `int8`、5.5GB 未満：`float16` → `bfloat16` → `int8_float32` → `int8` → `float32`）

---

## [0.1.0] - 2026-11-26 (Development Preview / 初回公開版)

ローカルGPU（NVIDIA CUDA）を活用した動画・音声からの声抽出、定常ノイズ除去、映像同期リアルタイム試聴、オンデマンド文字起こし、無劣化動画・24bit WAV 書き出し機能を備えた開発中プレビュー版を初回公開。

### Added (主な機能・実装内容)
- **音声分離・ノイズ除去エンジン**
  - `UVR-MDX-NET-Inst_HQ_5`（`onnx2torch` による PyTorch GPU 推論・STFT/iSTFT オーバーラップ加算パイプライン）を標準分離モデルとして統合
  - `torchaudio` Hybrid Demucs (`hdemucs_high`) による4-Stem音源分離に対応
  - STFT スペクトルゲーティングによる環境・定常ノイズ除去モード、および分離＋ノイズ除去の併用モードを実装
  - バックグラウンドジョブ管理とページ内モーダルによるリアルタイム進捗プログレスバー表示
- **同期映像プレビュー ＆ Web Audio リアルタイムミキサー**
  - 動画ファイル入力時のミュート済み同期映像モニター表示（音声トラックA/Bおよびミックス試聴と同期再生・シーク）
  - トラックA（声）・トラックB（背景音/ノイズ）の Canvas 波形描画、クリックシーク、ミュート・ソロ再生、0%〜150% 音量バランススライダー（95〜105% スナップ吸着・100%クリックリセット対応）
- **オンデマンド文字起こし（ローカル推論）**
  - `faster-whisper` 優先（`openai-whisper` フォールバック）による Whisper `large-v3-turbo` ローカル推論（GPU VRAM 不足時は自動 CPU `int8` フォールバック対応）
  - 認識プロンプトプリセット 5種（笑い声・感情・相槌／吐息・喘ぎ・叫び／掛け声・アクション／標準会話／カスタム）と常時表示プロンプト編集欄
  - タイムスタンプ付与・SRT 字幕形式生成
  - Silero VAD 無音カット無効化オプション（短い掛け声・単発音の拾得精度向上）
- **保存・書き出し・設定永続化**
  - `IrodoriTTS` 方式の保存先ベースフォルダ＋プリフィックス変数展開（`%date%`, `%time%`, `%datetime%`, `%filename%`, `%mode%`）
  - 24bit/48kHz PCM WAV 出力（トラックA / トラックB / ミックス）、音声差し替え MP4 出力（映像無劣化コピー）、映像のみ無音 MP4 出力、TXT / SRT 出力、および同一タイムスタンプでの全ファイル一括保存ボタン
  - `config.json`（`defaults` / `saved` 2層構造）による各種設定・音量バランス・ミュート状態の永続化と出荷時初期値リセットボタン
  - `temp_preview/` の件数・容量可視化と手動一括削除／フォルダを開く機能
  - ライト / ダーク / システム自動追従テーマ切替、UIヘッダー上への `v0.1.0` バージョンバッジ表示
- **独立仮想環境・公開整備**
  - プロジェクト直下 `.venv` への専用仮想環境構築スクリプト（`setup_venv.bat`）の汎用化（`D:\Python312` 優先・システム Python フォールバック、キャッシュ・一時ディレクトリのプロジェクト内隔離、`onnx` / `onnx2torch` 同梱、`UVR-MDX-NET-Inst_HQ_5.onnx` 自動取得＋失敗時手動案内）
  - `static-ffmpeg` を導入し、システムに FFmpeg が未導入の環境でも専用 `.venv` 内へ FFmpeg / FFprobe を自動配備するフォールバックを実装（既存環境ではシステム FFmpeg を優先）
  - ワンクリックで `git pull` と `.venv` 依存パッケージ同期を行う `update.bat` を追加
  - `README.md`（出荷時初期値クリーン全体プレビュー・5ステップ個別パネル画像・動作要件・モデル解説・使い方）および `CHANGELOG.md` の整備

### Changed
- アプリケーションのバージョン番号を初回開発中プレビューとして `1.0.0`（内部仮値）から `0.1.0` へ変更。
- 出荷時初期設定（`SYSTEM_DEFAULT_CONFIG` / UI 初期選択）を、初回利用者向けに `output_dir: "outputs"`、認識プリセット先頭 `standard`（通常・標準会話）、プロンプト欄空欄へ変更。
- `.gitignore` に未使用見本 `config.example.json` を追加し、公開リポジトリから除外（設定初期値は `app/config_manager.py` で一元管理し、実行時の設定変更で `config.json` が自動生成される仕様を明文化）。