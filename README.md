# 🎙️ Voice Extractor & Transcriber WebUI

[![Version](https://img.shields.io/badge/Version-v0.2.0_(Dev)-blue.svg)](./CHANGELOG.md)
[![Python](https://img.shields.io/badge/Python-3.10%20--%203.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![CUDA](https://img.shields.io/badge/GPU-NVIDIA%20CUDA-76B900.svg?logo=nvidia&logoColor=white)](https://developer.nvidia.com/cuda-zone)
[![Platform](https://img.shields.io/badge/OS-Windows%2010%2F11-0078D6.svg?logo=windows&logoColor=white)](#)

動画・音声ファイルから **「声（Vocal）」と「背景音・BGM・環境ノイズ」を高精度に分離** し、映像と同期させながらリアルタイムで試聴・音量ミキシング、さらに **ローカル GPU による文字起こし（TXT / SRT 字幕）と無劣化 MP4 書き出し** までをブラウザ上で完結できる WebUI ツールです。

[Irodori-TTS](https://github.com/fxty2006/Irodori-TTS-Enhanced-Plus) の参照音声話者ファイル（`.speaker.safetensors`）を作成する際の補助ツール（動画・音声素材からのクリーンな声抽出およびテキスト文字起こし）として、完全ローカル環境（API 課金なし・独立仮想環境 `.venv`）で動作するよう開発しています。

> [!NOTE]
> 本ツールは **現在開発中（`v0.2.0` Development Preview）** です。仕様や画面構成は今後のアップデートで変更される場合があります。変更履歴は [CHANGELOG.md](./CHANGELOG.md) をご覧ください。

---

## 🖼️ 画面プレビュー

![Voice Extractor & Transcriber WebUI 画面プレビュー (Dark)](./docs/images/webui_overview_dark.png)

<details>
<summary>☀️ ライトテーマ表示を確認する</summary>

![Voice Extractor & Transcriber WebUI 画面プレビュー (Light)](./docs/images/webui_overview_light.png)

</details>

---

## ✨ 主な機能

### 🎛️ AI 音声分離・ノイズ除去
- **UVR MDX-NET Inst HQ 5**（`onnx2torch` による GPU 推論・STFT/iSTFT オーバーラップ加算）を用いた高音質な声抽出
- **Hybrid Demucs (`hdemucs_high`)** による 4-Stem 音源分離も選択可能
- STFT スペクトルゲーティングによる定常ノイズ除去（単体適用／音声分離との併用）と 0〜100% の強度調整

### 🎬 映像同期リアルタイムミキサー ＆ 字幕プレビュー
- 元動画の音声を自動ミュートし、分離後の **トラック A（声）** と **トラック B（背景音/BGM）** を映像と同期再生
- 全4プレイヤー `[⏮] [▶/⏸] [⏹]` 統一、Web Audio API による遅延のないリアルタイム音量スライダー（0%〜150%、95〜105% スナップ吸着）・ミュート・ソロ再生
- Canvas 波形表示・クリックシーク、**動画字幕オーバーレイ（`OFF` / `日本語訳` / `原文` / `2段`）**、および **字幕ごと全画面表示**（無操作 2.5 秒で操作バー自動非表示）
- ライト / ダーク / システム自動テーマ切替

### 📝 オンデマンド文字起こし ＆ 完全ローカル日本語翻訳
- **3層モデル管理（外部 JSON カタログ / 無料 Hugging Face 検索 / 手動配置スキャン）** に対応し、**勝手な自動ダウンロードは一切行いません**
- **Whisper モデル選択式**（`large-v3-turbo` / `large-v3` / `medium` / `small` 等、`faster-whisper` 優先／`openai-whisper` フォールバック）
- 用途別プロンプトプリセット、Silero VAD 無音カット無効化、**タイムスタンプ直接編集＆全体一括補正（`±0.1s` / `±0.5s`）**、**SRT 字幕生成**
- **掛け声・吐息の非言語音補完オプション（初期値 OFF・任意依存 `setup_asr_aux.bat`）**: `SenseVoice` または音声 LLM（`.safetensors`）で Whisper の空白区間のみ非破壊補完
- **完全ローカル日本語翻訳（有料 API・Ollama 不要）**: `NLLB-200-distilled-600M`（CT2 INT8）＋任意 `.gguf` ローカル LLM（`setup_gguf.bat`・折りたたみ詳細設定 UI 付き）、VRAM 自動スワップ／常駐制御

### 💾 プロジェクト保存・再開 ＆ 明示的保存・無劣化出力
- ヘッダーの **「💾 プロジェクト」** から作業状態（編集後テキスト・翻訳・タイムスタンプ補正・波形・設定）を軽量 JSON（`projects/`）へ保存／再開（参照中 Temp は自動保護、履歴削除時に安全ガード付きで関連 Temp を同時削除可）
- 分離時点では一時領域 `temp_preview/` にのみ生成し、未処理・対象外の保存ボタンは暗転制御
- **24bit / 48kHz PCM WAV**、映像無劣化コピーの **音声差し替え MP4**、**映像のみ無音 MP4**、**TXT / SRT / 日本語訳 TXT・SRT / 2段字幕 SRT** 出力
- `%date%` / `%time%` / `%filename%` / `%mode%` 変数対応の保存パス設定（`config.json` 永続化）と一括保存ボタン

### 🛡️ 独立仮想環境 ＆ パス隔離
- プロジェクトフォルダ直下の `.venv` のみを使用し、他プロジェクトやシステム環境を汚染しません
- `PIP_CACHE_DIR` / `TORCH_HOME` / `HF_HOME` / `TEMP` / `TMP` をすべてアプリ内の `.cache/` へ固定

---

## 🔄 処理ワークフロー

```mermaid
flowchart LR
    A["1. 動画・音声入力<br/>(MP4 / WAV 等)"] --> B["2. AI 分離 / ノイズ除去<br/>(MDX-NET / Demucs)"]
    B --> C["temp_preview/ へ一時出力"]
    C --> D["3. 映像同期プレビュー<br/>Web Audio ミキサー微調整"]
    C --> E["4. トラックA 文字起こし<br/>(Whisper large-v3-turbo)"]
    D --> F["5. 明示的本保存<br/>(WAV / MP4 / TXT / SRT)"]
    E --> F
```

---

## 📁 対応フォーマットと FFmpeg の役割

- **動画入力**：`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`
  - **動画出力**：音声差し替え MP4（映像ストリーム無劣化コピー＋選択音声）／映像のみ無音 MP4
- **音声入力**：`.wav`, `.mp3`, `.flac`, `.m4a`, `.aac`, `.ogg`
  - **音声出力**：24bit / 48kHz ステレオ PCM WAV（トラック A / トラック B / ミックス）
- **テキスト出力**：文字起こしテキスト（`.txt`）／タイムスタンプ付き字幕（`.srt`）

> [!IMPORTANT]
> **`.wav` を含む全フォーマットの読み込み・書き出しに FFmpeg を使用します。**  
> 本ツールはアップロードされた動画・音声をすべて内部で `ffmpeg` を用いて **48kHz / ステレオ / 16bit PCM WAV** へ統一正規化してから分離・プレビュー処理を行います。  
> PC 本体に FFmpeg が未導入の場合でも、`setup_venv.bat` により専用 `.venv` 内へ **`static-ffmpeg`** が自動配備されるため別途インストール不要で動作します（既にシステムへ導入済みの環境では既存の FFmpeg を優先使用します）。万一どちらも利用できない環境では、画面右上のステータスバッジが赤色で **`「ffmpeg未検出（PATHを確認してください）」`** と表示され、ファイル読込時にエラー停止します。

---

## 💻 動作要件（System Requirements）

- **OS**：Windows 10 / Windows 11 (64-bit) ※起動バッチ（`.bat`）は Windows 向けです
- **GPU**：**NVIDIA GPU（CUDA 対応、VRAM 8GB 以上推奨）**
  - 未搭載環境でも自動的に CPU モードへフォールバックしますが、実用速度には NVIDIA GPU を強く推奨します
- **GPU ドライバ / CUDA**：CUDA 12.8 以降に対応した最新の NVIDIA ドライバ（目安：570.xx 以降）
  - **CUDA Toolkit 単体のシステムインストールは不要です**（`setup_venv.bat` が専用 `.venv` 内に CUDA 版 PyTorch と CUDA 12 ランタイム DLL を直接導入します）
- **Python**：Python 3.10 〜 3.12 (64-bit、**3.12 推奨**)
  - 保存先フォルダ選択ダイアログ用に標準同梱の `tkinter` が含まれていること
- **FFmpeg / FFprobe**：**自動対応**
  - システム導入済みの場合は優先使用し、未導入環境では `setup_venv.bat` が専用 `.venv` 内に `static-ffmpeg` を自動導入します
- **空きディスク容量**：約 8GB 〜 10GB 以上（`.venv` 約 5〜6GB ＋ AI モデル重み 約 2GB ＋ 一時プレビュー領域）
- **ネットワーク**：初回セットアップ時および初回モデルダウンロード時のみ必要（モデル取得完了後は **完全オフライン動作可能**）
- **ブラウザ**：Google Chrome / Microsoft Edge / Firefox 等の最新モダンブラウザ（Web Audio API 対応）

---

## 🚀 インストール・起動・更新手順

### 1. 初回インストール（任意のドライブ・フォルダに配置可能）

インストール先フォルダの外（`C:\Users\...\AppData` 等）へキャッシュや一時ファイルを一切出さないポータブル設計のため、**C ドライブ直下（`C:\VoiceExtractorTranscriberWebUI`）でも D ドライブ直下（`D:\VoiceExtractorTranscriberWebUI`）でも、お好みの場所へ自由に配置して動作します**（システムドライブの容量を圧迫したくない場合は D ドライブ等への配置が便利です）。

```bat
cd /d D:\
git clone https://github.com/fxty2006/VoiceExtractorTranscriberWebUI.git
cd VoiceExtractorTranscriberWebUI
setup_venv.bat
```

`setup_venv.bat` を実行すると、配置したフォルダの直下に専用仮想環境 `.venv` が構築され、PyTorch（CUDA）・`onnx` / `onnx2torch`・`faster-whisper` 等の必要パッケージ導入、`static-ffmpeg` の自動確認（システム未導入時）、および分離モデル `UVR-MDX-NET-Inst_HQ_5.onnx` の取得が行われます。

### 2. 起動方法

1. フォルダ内の **`run_webui.bat`** をダブルクリックします。
2. コンソール起動と同時にブラウザで `http://127.0.0.1:7865` が自動的に開きます。

### 3. 最新版へのアップデート

本リポジトリを `git clone` で導入している場合は、フォルダ内の **`update.bat`** をダブルクリックするだけで最新コードの取得（`git pull`）と `.venv` パッケージの差分同期を自動実行できます（ユーザー設定 `config.json` や `models/`、`outputs/` は `.gitignore` 除外のため上書きされません）。

手動で更新する場合は、フォルダ内で以下を実行します：

```bat
cd /d D:\VoiceExtractorTranscriberWebUI
git pull
```

---

## 🧠 AI モデルについて（選定理由・VRAM 目安・フォールバック）

### 1. 音声分離：`UVR MDX-NET Inst HQ 5`（既定モデル）
- **採用理由**：ボーカル／声と BGM・環境音の分離において、声の輪郭削れやミュージカルノイズ（水音のような揺らぎ）が極めて少なく、セリフ・歌声ともにトップクラスの分離精度を持つため既定モデルとして採用しています。
- **VRAM 目安（8GB / 16GB 環境での動作）**：モデル重み自体が約 59MB と軽量であり、音声全体を一度に読み込まず **約 5.94 秒ごとの小チャンク分割** で GPU 推論する設計のため、ピーク VRAM 使用量は **約 1.5GB 〜 2.5GB 程度** に収まります。**VRAM 8GB や 16GB の環境でもそのまま最推奨モデルとして快適に動作します。**
- **自動取得と手動配置フォールバック**：
  - `setup_venv.bat` 実行時に、公式配布元（`TRvlvr/model_repo`）から `models/mdx_net/UVR-MDX-NET-Inst_HQ_5.onnx` へ自動ダウンロードを試みます。
  - **外部配布先の URL 変更やネットワークエラー等で自動取得に失敗した場合** は、セットアップ自体は続行されますので、別途モデルファイルを入手して以下のパスへ手動配置してください：
    ```text
    VoiceExtractorTranscriberWebUI/models/mdx_net/UVR-MDX-NET-Inst_HQ_5.onnx
    ```
  - 配置前でも、UI 上の「使用分離モデル」から組み込みの **`hdemucs_high`**（Hybrid Demucs）を選択すれば音声分離を利用できます（初回実行時に `.cache/torch/` へ自動取得されます）。

### 2. 文字起こし：`Whisper large-v3-turbo`
- **採用理由**：`large-v3` 並みの高い日本語認識精度を維持しつつ、デコーダ層を軽量化して推論速度を大幅に引き上げたモデルであり、`faster-whisper`（`float16`）実行時の VRAM 消費も **約 2GB 〜 3GB 程度** とコンパクトなため採用しています。分離モデルと合わせても **VRAM 8GB / 16GB 環境でそのまま動作します**。
- **現状仕様と自動フォールバック**：
  - `v0.2.0` より、Step 4 のモデル選択欄および「📖 ガイド・🔎 検索」モーダルから `large-v3-turbo` / `large-v3` / `medium` / `small` や手動配置 CT2 モデルを選択できます（勝手な自動ダウンロードは行わず、確認済み操作時のみ取得します）。
  - 万一 GPU の VRAM 不足等で実行時エラーが発生した際は、**自動的に CPU（`int8` 軽量推論）へフォールバックして処理を完走する安全機構** が組み込まれています。

### 3. 日本語翻訳・非言語音補完（任意オプション）
- **日本語翻訳（完全ローカル）**: 定番の **`NLLB-200-distilled-600M`（CT2 INT8）** は追加パッケージ不要で利用できます。`.gguf` 形式のローカル LLM を使う場合は、フォルダ直下の **`setup_gguf.bat`** を実行して `llama-cpp-python` を導入してください。
- **非言語音補完（ハイブリッド方式・初期値 OFF）**: `SenseVoice`（`funasr`）または音声 LLM（`.safetensors` / `transformers`）を使う場合は、フォルダ直下の **`setup_asr_aux.bat`** を実行して必要な任意パッケージを導入してください。

---

## 📖 画面の使い方（5ステップ）

### Step 1. 入力ファイル（動画 / 音声）
- 左上のドロップゾーンに対象ファイルをドラッグ＆ドロップ（またはクリックして選択）します。元音声確認用ミニプレイヤーで事前試聴できます。

![Step 1: 入力ファイル（動画 / 音声）](./docs/images/step1_input.png)

### Step 2. 分離・ノイズ除去設定
- 処理モード（①声の抽出／②環境ノイズ除去のみ／③両方同時適用）、使用モデル（`UVR MDX-NET Inst HQ 5` または `hdemucs_high`）、強度スライダーを設定し、**「▶ 音声分離・ノイズ除去を実行」** をクリックします。
- 処理状況はページ中央のプログレスモーダルにリアルタイム表示されます。
- **Temp フォルダの手動管理（過去プレビューの一括削除）**：
  - 音声分離を実行すると、試聴用の一時ファイルが `temp_preview/` へ保存されます。意図しない作業データの消失を防ぐため、**自動削除は行われません**。
  - パネル下部には現在の蓄積件数と合計容量（MB）が常に表示されます。作業完了後やディスク容量が気になるときに、**「🗑️ Temp内の過去プレビューを手動で一括削除」** ボタンから現在作業中以外の過去ファイルを一括削除できます（**「📂 Tempフォルダを開く」** からエクスプローラーで直接確認も可能です）。
- パネル最下部の **「🔄 全設定を出荷時初期値にリセット」** から、保存先や音量・プロンプト等の設定をいつでも初期状態へ戻せます。

![Step 2: 分離・ノイズ除去設定](./docs/images/step2_separate.png)

### Step 3. プレビュー ＆ ミキシング微調整
- 分離完了後、トラック A（声）とトラック B（背景音/ノイズ）の波形が表示されます。
- ミュート・ソロ・音量スライダー（0%〜150%）を調整しながら、**「リアルタイム ブレンド試聴」** で映像と同期させたまま仕上がりを確認できます。

![Step 3: プレビュー ＆ ミキシング微調整](./docs/images/step3_preview_mixer.png)

### Step 4. テキスト抽出（任意・オンデマンド）
- 必要に応じて言語・タイムスタンプ・VAD 無音カット無効・認識プリセット（プロンプト語句）を選び、**「📝 トラックAの声から文字起こしを実行」** を押します。抽出結果はテキスト欄上で直接編集できます。

![Step 4: テキスト抽出（文字起こし）](./docs/images/step4_transcribe.png)

### Step 5. 保存設定 ＆ ファイル書き出し
- 保存先フォルダ・対象（声のみ／ミックス済み／背景音のみ／個別両方）・ファイル名プリフィックスを設定し、個別の保存ボタンまたは **「📦 すべて一括保存」** から本保存を実行します。

![Step 5: 保存設定 ＆ ファイル書き出し](./docs/images/step5_export.png)

### 保存パスプリフィックス変数

| 変数 | 展開例 | 説明 |
| :--- | :--- | :--- |
| `%date%` | `2026-11-26` | 保存実行日（`YYYY-MM-DD`） |
| `%time%` | `01-15-30` | 保存実行時刻（`HH-MM-SS`） |
| `%datetime%` | `2026-11-26_01-15-30` | 日時連結文字列 |
| `%filename%` | `sample_movie` | 入力ファイルの拡張子なしベース名 |
| `%mode%` | `vocal_extract` | 実行した処理モード識別子 |

---

## 🗂️ ディレクトリ構成

```text
VoiceExtractorTranscriberWebUI/
├── server.py                   # FastAPI / uvicorn 起動エントリーポイント (v0.2.0)
├── setup_venv.bat              # 専用仮想環境 (.venv) 構築・モデル/FFmpeg取得バッチ
├── setup_gguf.bat              # 任意: GGUF翻訳用 llama-cpp-python 導入バッチ
├── setup_asr_aux.bat           # 任意: 非言語音補完用 funasr / transformers 導入バッチ
├── run_webui.bat               # 環境変数隔離・ワンクリック起動バッチ
├── update.bat                  # ワンクリック更新 (git pull + .venv 依存同期) バッチ
├── requirements.txt            # 必要 Python パッケージ一覧
├── CHANGELOG.md                # バージョン別改変履歴
├── README.md                   # 本ドキュメント
├── .gitignore                  # .venv / .cache / models / temp_preview / outputs / projects / config.json 等除外
├── docs/
│   └── images/                 # README 用画面スクリーンショット
├── app/                        # バックエンドモジュール群
│   ├── paths.py                # アプリ内キャッシュ固定・FFmpeg解決
│   ├── config_manager.py       # 初期値管理・設定読込/保存/初期化 (初回変更時に config.json を自動生成)
│   ├── prefix_resolver.py      # 保存プリフィックス変数展開
│   ├── temp_manager.py         # temp_preview/ 容量監視・プロジェクト保護・手動一括削除
│   ├── project_manager.py      # プロジェクト保存・再開・履歴管理 (軽量JSON・Temp同時削除)
│   ├── model_registry.py       # 3層モデル管理・VRAM診断・無料HF検索・形式検証
│   ├── asr_models.json         # ASR / 非言語音補完モデル外部カタログ
│   ├── translator_models.json  # 翻訳モデル外部カタログ
│   ├── job_manager.py          # 非同期ジョブ・進捗状態管理
│   ├── mdx_net_engine.py       # UVR MDX-NET (onnx2torch) GPU 推論エンジン
│   ├── audio_separator.py      # 音源分離ディスパッチ・STFTノイズ除去・波形算出
│   ├── transcriber.py          # Faster-Whisper / Whisper 文字起こし・SRT生成
│   ├── asr_aux.py              # 非言語音補完ハイブリッド推論・非破壊マージ
│   ├── translator.py           # 完全ローカル翻訳 (NLLB-200 CT2 / GGUF)
│   ├── media_exporter.py       # 24bit/48kHz WAV・無劣化MP4・TXT/SRT/2段SRT 書き出し
│   └── api_routes.py           # FastAPI REST API・HTTP Range 配信
├── static/                     # フロントエンドモジュール群
│   ├── index.html              # 2カラムメイン画面
│   ├── css/style.css           # ライト / ダーク両対応スタイルシート
│   └── js/
│       ├── theme.js            # テーマ切替制御
│       ├── ui_state.js         # ボタン状態遷移・タイムスタンプ編集・パスプレビュー・Temp表示制御
│       ├── audio_video_sync.js # Web Audio API ミキサー・映像同期・字幕オーバーレイ・全画面・Canvas波形
│       ├── model_manager.js    # モデル選択・ガイド/HF検索モーダル制御
│       ├── project_manager.js  # プロジェクト保存・再開・履歴削除モーダル制御
│       └── api_client.js       # バックエンド API クライアント・進捗モーダル制御
└── tests/
    └── test_backend_modules.py # バックエンド単体・結合テスト
```

---

## 📌 バージョン情報・改変履歴

- **現在のバージョン**: **`v0.2.0`**（開発中プレビュー / 2026-12-21）
- 詳細な変更内容は **[CHANGELOG.md](./CHANGELOG.md)** を参照してください。