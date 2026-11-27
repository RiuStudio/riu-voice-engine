# Riu Voice Engine

Giọng đọc tiếng Việt chạy trên máy (VieNeu-TTS v3 Turbo, torch-free ONNX) — thay thế
CIT Voice Studio (giữ nguyên HTTP contract của CIT), tự chạy khi mở máy, **không cần cài đặt**.
Hướng dẫn cài cho người dùng cuối: [`docs/riu-voice-engine-cai-dat.md`](../../docs/riu-voice-engine-cai-dat.md).

## Cấu trúc

```
app/              server FastAPI + Settings UI + từ điển phát âm
  main.py         CLI: python -m app.main --port 8001 --data-dir <dir>
  api.py          contract CIT + /api/dictionary + /settings
  normalize.py    chuẩn hoá văn bản + áp từ điển (whole-word tiếng Việt)
  tts.py          wrapper vieneu, sinh cue theo câu
data/             settings.json, dictionary.json, logs (tạo khi chạy)
runtime/          Python portable (chỉ có trong bản zip phát hành)
scripts/          install / stop / uninstall / supervise / build-portable
                  (mỗi thứ có bản .ps1 cho Windows và .sh cho macOS/Linux)
setup.sh                    macOS/Linux: cài + chạy (--stop / --uninstall)
Riu Voice Engine.bat        Windows: chạy lần đầu
Riu Voice Engine.command    macOS/Linux: bấm đúp, gọi setup.sh
moistdata/        Mo tu dien · Mo cai dat · Tat engine · Go cai dat
                  (.bat cho Windows, .command cho macOS/Linux)
```

## Build

| Lệnh | Ra bản |
| --- | --- |
| `pwsh scripts/build-portable.ps1` (Windows) | `dist/Riu-Voice-Engine-v<ver>-win-x64.zip` |
| `bash scripts/build-portable.sh` (macOS Apple chip) | `…-macos-arm64.zip` |
| `PY_TARGET=macos-x64 bash scripts/build-portable.sh` (macOS Intel) | `…-macos-x64.zip` |
| `bash scripts/build-portable.sh` (Linux) | `…-linux-x64.zip` |

**Mỗi bản phải build trên đúng hệ điều hành đó.** Runtime là binary native (Mach-O trên
macOS, ELF trên Linux, PE trên Windows) nên `pip` không cài được chéo; script sẽ báo lỗi
rõ ràng nếu bạn thử. `.github/workflows/voice-engine.yml` chạy đủ 4 target trên runner
tương ứng (macOS arm64/x64, Windows, Ubuntu) và đính kèm zip vào GitHub Release khi tag
`voice-engine-v*`.

Build script tự bỏ `gradio` (~76 MB) và `librosa` cùng cây `numba/llvmlite/scipy/
scikit-learn/pandas` (~420 MB) — engine headless không dùng, đã chứng minh bằng
`app/tests/test_no_gradio.py` và `test_no_librosa.py`. Zip hiện tại: Windows **83 MB**,
Linux **149 MB** (Linux nặng hơn vì `sea_g2p` — bộ chuyển chữ sang âm vị tiếng Việt — 67 MB).

## Chạy khi phát triển

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # hoặc .venv/bin/pip
python -m app.main --port 8001 --data-dir ./data
```

Mở http://127.0.0.1:8001/settings.

## Test

```bash
python app/tests/test_normalize.py       # từ điển + chuẩn hoá (không cần model)
python app/tests/test_api.py             # contract HTTP (engine giả, không cần model)
python app/tests/test_no_regex_fallback.py
```

## API (khớp CIT Voice Studio — client RiuStudio không cần đổi)

| Method | Path | Ghi chú |
| --- | --- | --- |
| GET | `/health` | `ok`, `ready`, `device`, `dictionaryRevision` |
| GET | `/voices` | `{ value: [{id, name, language, gender, description}] }` |
| POST | `/api/tts/generate-with-subtitles` | `{text, voice_id, speed}` → `{audio_base64, cues, duration_seconds, sample_rate}` |
| GET/POST/PUT/DELETE | `/api/dictionary[/{id}]` | CRUD từ điển |
| POST | `/api/dictionary/import` · `apply-preview` · `reset` | CSV/TXT/JSON |
| GET | `/api/dictionary/export` | CSV, UTF-8 BOM |
| POST | `/api/tts/preview` | WAV thô, `use_dictionary` |
| GET/POST | `/settings/api` | voice, speed, device, port |
| GET | `/api/engine/status` · POST `/api/engine/autostart` · `shutdown` | chỉ loopback |

`cues[].text` luôn là **câu gốc** — từ điển chỉ đổi cách đọc, không đổi phụ đề.

### CORS (bắt buộc cho studio)

RiuStudio gọi thẳng engine từ trình duyệt (trang HTTPS → `127.0.0.1`), nên **mọi response phải có
`Access-Control-Allow-Origin`**, nếu không Chrome chặn trước khi app đọc được `/health`, `/voices`
hay audio. `create_app()` gắn `CORSMiddleware` cho hai nhóm origin:

- **Loopback**, mọi cổng: `127.0.0.1`, `localhost`, `*.localhost` (dev server, studio chạy local).
- **Studio đã deploy**, khớp chính xác: mặc định `https://riustudio.samlution.com` và
  `https://app.xuongreel.com`. Đổi domain thì đặt `RIU_ALLOWED_ORIGINS` (danh sách phân tách bằng
  dấu phẩy, ví dụ `RIU_ALLOWED_ORIGINS=https://studio.example.com`) — biến này **cộng thêm** vào
  danh sách mặc định.

Site ngoài internet không được cấp. Preflight `OPTIONS` trả 200. Cùng danh sách đó được dùng cho
`_require_loopback` (autostart/cleanup/shutdown), nếu không studio deploy sẽ đọc được `/health`
nhưng bị 403 khi điều khiển engine.
`test_api.py::test_cors_grants_own_origins_only` và `test_origin_guard_matches_cors_allowlist`
khoá hành vi này — một bản build thiếu CORS sẽ khiến "Kiểm tra kết nối" báo không kết nối được
dù `/health` vẫn 200 khi mở trực tiếp bằng trình duyệt.

### Dữ liệu (data dir)

Mặc định `<thư mục cài>/data`. Đặt `RIU_DATA_DIR` để tách dữ liệu ra chỗ khác (ví dụ dưới
`%LOCALAPPDATA%`) mà không phải sửa `Riu Voice Engine.bat`.

## Build bản phát hành

```powershell
pwsh scripts/build-portable.ps1        # → dist/Riu-Voice-Engine-v<ver>-win-x64.zip
```
```bash
./scripts/build-portable.sh            # macOS / Linux (tự nhận kiến trúc)
```

Zip chứa `runtime/` (python-build-standalone) + `app/` + scripts. Không có `.exe`
unsigned, không cần quyền admin.

## Tự khởi động

- **Windows**: `scripts/install.ps1` tạo shortcut trong thư mục Startup trỏ
  `wscript.exe data/start-engine.vbs` → chạy ẩn, không nháy cmd.
- **macOS**: `scripts/install.sh` ghi `~/Library/LaunchAgents/com.riu.voiceengine.plist`
  (`RunAtLoad`, `KeepAlive`).
- **Linux**: `~/.config/autostart/riu-voice-engine.desktop`.

`scripts/supervise.py` giữ engine sống, chống chạy trùng (pid + port guard).
