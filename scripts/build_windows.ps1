param(
    [string]$Python = "python",
    [string]$Name = "网址媒体下载器"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "[1/3] 安装构建依赖..."
& $Python -m pip install -r requirements-dev.txt

Write-Host "[2/3] 运行离线安全测试..."
& $Python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "测试未通过" }

Write-Host "[3/3] 获取 FFmpeg 并打包..."
$ffmpeg = & $Python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
if (-not (Test-Path $ffmpeg)) { throw "未找到 FFmpeg：$ffmpeg" }

& $Python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name $Name `
    --icon "assets/app.ico" `
    --add-binary "$ffmpeg;." `
    --collect-all yt_dlp `
    --collect-all curl_cffi `
    --hidden-import brotli `
    --hidden-import mutagen `
    --hidden-import Cryptodome `
    --hidden-import websockets `
    --hidden-import bs4 `
    --hidden-import lxml `
    --hidden-import PIL.Image `
    --hidden-import PIL.ImageTk `
    --hidden-import certifi `
    --exclude-module imageio_ffmpeg `
    --exclude-module numpy `
    --exclude-module pytest `
    --exclude-module yt_dlp.test `
    --distpath dist --workpath build/pyinstaller --specpath build/pyinstaller `
    "网址媒体下载器-源码.py"

Write-Host "完成：dist/$Name.exe"
