#Requires -Version 5.1
<#
  setup.ps1 -- clean-slate installer for cartoon-app-v2.

  Sets up THREE isolated pieces, none of them touching global Python/Node:
    1. backend\venv          -- FastAPI backend (lightweight, no torch)
    2. ComfyUI\venv          -- ComfyUI + matched torch/torchvision/torchaudio (cu124)
                                 + ControlNet lineart + IP-Adapter face-conditioning
    3. frontend\node_modules -- React/Vite/Tailwind (local, not global npm)

  Bakes in the hard-won lessons from the first build:
    - venvs are created AND activated explicitly; we verify `Get-Command python`
      resolves to the venv's python.exe before installing anything into it.
    - torch/torchvision/torchaudio are installed as a matched cu124 triple, and
      explicitly re-pinned after ComfyUI's own requirements.txt runs (which can
      otherwise silently upgrade torch out of sync with torchvision/torchaudio).
    - large model downloads use curl.exe, not Invoke-WebRequest (which repeatedly
      dropped connections on the ~4GB checkpoint / ~1.4GB ControlNet files).
    - the checkpoint filename here MUST match backend\workflows\cartoon_workflow.json's
      "ckpt_name" field (v1-5-pruned-emaonly.safetensors) -- this script downloads
      exactly that file for that reason. If you swap checkpoints later, update both.
    - the CLIP vision file for IP-Adapter is downloaded from HF as the generic
      "model.safetensors" but MUST be renamed to match the community convention
      this node pack expects -- this script does that rename automatically by
      downloading straight to the renamed filename.

  Run from a PowerShell prompt, from the project root (no elevation needed):
      cd D:\cartoon-app-v2
      .\setup.ps1

  If PowerShell refuses to run it ("running scripts is disabled on this
  system"), either run once per session:
      Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
  or invoke it directly with:
      powershell -ExecutionPolicy Bypass -File .\setup.ps1

  Safe to re-run: every step checks whether its output already exists and
  skips if so (idempotent), except model downloads which check file size
  first and resume partial downloads.
#>

param(
    [string]$PythonCmd = "py -3.10",
    [string]$TorchVersion = "2.6.0",
    [string]$TorchVisionVersion = "0.21.0",
    [string]$TorchAudioVersion = "2.6.0",
    [string]$CudaIndex = "https://download.pytorch.org/whl/cu124",
    [string]$CheckpointUrl = "https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors",
    [string]$CheckpointName = "v1-5-pruned-emaonly.safetensors",
    [string]$ControlNetUrl = "https://huggingface.co/lllyasviel/ControlNet-v1-1/resolve/main/control_v11p_sd15_lineart.pth",
    [string]$ControlNetName = "control_v11p_sd15_lineart.pth",
    [string]$ClipVisionUrl = "https://huggingface.co/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors",
    [string]$ClipVisionName = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors",
    [string]$IPAdapterFaceUrl = "https://huggingface.co/h94/IP-Adapter/resolve/main/models/ip-adapter-plus-face_sd15.bin",
    [string]$IPAdapterFaceName = "ip-adapter-plus-face_sd15.bin",
    [switch]$SkipModelDownload,
    [switch]$SkipComfyUI,
    [switch]$SkipIPAdapter
)

$ErrorActionPreference = "Stop"
$RootDir = $PSScriptRoot

# ============================================================================
function Write-Step($msg) {
    Write-Host ""
    Write-Host "==> $msg" -ForegroundColor Cyan
}

function Assert-VenvPython($ExpectedVenvDir) {
    # Hard-won lesson: verify python actually resolves INTO the venv before
    # installing anything, rather than assuming activation worked. This is
    # what caught packages silently landing in the global Python during the
    # first build.
    $resolved = (Get-Command python).Source
    $expected = Join-Path $ExpectedVenvDir "Scripts\python.exe"
    if ($resolved -ne $expected) {
        throw ("python resolved to '$resolved', expected the venv's '$expected'. " +
               "Activation did not take effect -- aborting before anything installs globally.")
    }
    Write-Host "  verified: python -> $resolved" -ForegroundColor DarkGray
}

function Test-CurlAvailable {
    if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) {
        throw "curl.exe not found. Windows 10/11 ships it at C:\Windows\System32\curl.exe -- ensure it's on PATH."
    }
}

function Get-LargeFile($Url, $OutFile, $MinBytes) {
    if ((Test-Path $OutFile) -and ((Get-Item $OutFile).Length -ge $MinBytes)) {
        Write-Host "  already present: $OutFile" -ForegroundColor DarkGray
        return
    }
    Write-Host "  downloading $Url" -ForegroundColor DarkGray
    Write-Host "  -> $OutFile" -ForegroundColor DarkGray
    # curl.exe, NOT Invoke-WebRequest -- IWR repeatedly dropped connections on
    # these multi-GB files during the first build. -C - resumes partial downloads.
    & curl.exe -L --fail --retry 5 --retry-delay 5 -C - -o $OutFile $Url
    if ($LASTEXITCODE -ne 0) {
        throw "curl.exe failed downloading $Url (exit $LASTEXITCODE)"
    }
    if ((Get-Item $OutFile).Length -lt $MinBytes) {
        throw "$OutFile downloaded but is smaller than expected ($MinBytes bytes) -- likely truncated/corrupt. Delete it and re-run setup.ps1 to retry."
    }
}

# ============================================================================
Write-Step "1/8 Prerequisite checks"
# ============================================================================
$missing = @()

try {
    $pyVersionOutput = Invoke-Expression "$PythonCmd --version" 2>&1
    if ($LASTEXITCODE -ne 0 -or -not ($pyVersionOutput -match "3\.10")) {
        $missing += "Python 3.10 (expected '$PythonCmd --version' to report 3.10.x, got: $pyVersionOutput)"
    } else {
        Write-Host "  OK: $pyVersionOutput" -ForegroundColor DarkGray
    }
} catch {
    $missing += "Python 3.10 (command '$PythonCmd' failed to run -- install Python 3.10 with the 'py' launcher option checked)"
}

foreach ($tool in @("git", "node", "npm", "ffmpeg", "ffprobe", "curl.exe")) {
    if (Get-Command $tool -ErrorAction SilentlyContinue) {
        Write-Host "  OK: $tool found" -ForegroundColor DarkGray
    } else {
        $missing += $tool
    }
}

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Write-Host "  OK: nvidia-smi found (GPU driver installed)" -ForegroundColor DarkGray
} else {
    Write-Warning "nvidia-smi not found -- NVIDIA drivers may not be installed. ComfyUI will fail to use the GPU without them."
}

if ($missing.Count -gt 0) {
    Write-Host ""
    Write-Host "Missing prerequisites:" -ForegroundColor Red
    $missing | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    throw "Install the missing prerequisites above, then re-run setup.ps1."
}

# ============================================================================
Write-Step "2/8 Backend venv (FastAPI, no torch)"
# ============================================================================
$BackendDir = Join-Path $RootDir "backend"
$BackendVenv = Join-Path $BackendDir "venv"

if (-not (Test-Path $BackendVenv)) {
    Write-Host "  creating venv at $BackendVenv"
    Invoke-Expression "$PythonCmd -m venv `"$BackendVenv`""
} else {
    Write-Host "  venv already exists at $BackendVenv" -ForegroundColor DarkGray
}

& "$BackendVenv\Scripts\Activate.ps1"
Assert-VenvPython $BackendVenv

python -m pip install --upgrade pip
pip install -r (Join-Path $BackendDir "requirements.txt")

deactivate

# ============================================================================
if (-not $SkipComfyUI) {

    Write-Step "3/8 Clone ComfyUI + ControlNet preprocessor nodes"
    $ComfyDir = Join-Path $RootDir "ComfyUI"

    if (-not (Test-Path $ComfyDir)) {
        git clone https://github.com/comfyanonymous/ComfyUI.git $ComfyDir
    } else {
        Write-Host "  ComfyUI already cloned at $ComfyDir" -ForegroundColor DarkGray
    }

    $AuxDir = Join-Path $ComfyDir "custom_nodes\comfyui_controlnet_aux"
    if (-not (Test-Path $AuxDir)) {
        git clone https://github.com/Fannovel16/comfyui_controlnet_aux.git $AuxDir
    } else {
        Write-Host "  comfyui_controlnet_aux already present" -ForegroundColor DarkGray
    }

    $IPAdapterDir = Join-Path $ComfyDir "custom_nodes\ComfyUI_IPAdapter_plus"
    if (-not $SkipIPAdapter) {
        if (-not (Test-Path $IPAdapterDir)) {
            git clone https://github.com/cubiq/ComfyUI_IPAdapter_plus.git $IPAdapterDir
        } else {
            Write-Host "  ComfyUI_IPAdapter_plus already cloned" -ForegroundColor DarkGray
        }
    } else {
        Write-Host "  -SkipIPAdapter set, not cloning ComfyUI_IPAdapter_plus" -ForegroundColor Yellow
    }

    # ------------------------------------------------------------------------
    Write-Step "4/8 ComfyUI venv + matched torch/torchvision/torchaudio (cu124)"
    # ------------------------------------------------------------------------
    $ComfyVenv = Join-Path $ComfyDir "venv"

    if (-not (Test-Path $ComfyVenv)) {
        Write-Host "  creating venv at $ComfyVenv"
        Invoke-Expression "$PythonCmd -m venv `"$ComfyVenv`""
    } else {
        Write-Host "  venv already exists at $ComfyVenv" -ForegroundColor DarkGray
    }

    & "$ComfyVenv\Scripts\Activate.ps1"
    Assert-VenvPython $ComfyVenv

    python -m pip install --upgrade pip

    Write-Host "  installing matched torch/torchvision/torchaudio triple ($TorchVersion / $TorchVisionVersion / $TorchAudioVersion, cu124)"
    # Lesson learned: installing these together in one pip call is not enough --
    # ComfyUI's requirements.txt (installed next) can silently upgrade torch alone
    # and desync the three, causing a DLL load crash (WinError 127) on startup.
    # We reinstall explicitly afterward to re-pin them.
    pip install `
        torch==$TorchVersion `
        torchvision==$TorchVisionVersion `
        torchaudio==$TorchAudioVersion `
        --index-url $CudaIndex

    Write-Host "  installing ComfyUI requirements.txt"
    pip install -r (Join-Path $ComfyDir "requirements.txt")

    Write-Host "  re-pinning torch/torchvision/torchaudio to the matched triple (in case requirements.txt bumped one of them)"
    pip install `
        torch==$TorchVersion `
        torchvision==$TorchVisionVersion `
        torchaudio==$TorchAudioVersion `
        --index-url $CudaIndex `
        --force-reinstall --no-deps

    Write-Host "  installing comfyui_controlnet_aux requirements"
    $AuxReq = Join-Path $AuxDir "requirements.txt"
    if (Test-Path $AuxReq) {
        pip install -r $AuxReq
    }

    if ((-not $SkipIPAdapter) -and (Test-Path $IPAdapterDir)) {
        Write-Host "  installing ComfyUI_IPAdapter_plus requirements"
        $IPAdapterReq = Join-Path $IPAdapterDir "requirements.txt"
        if (Test-Path $IPAdapterReq) {
            pip install -r $IPAdapterReq
        }
    }

    Write-Host "  re-pinning torch/torchvision/torchaudio ONE more time (IP-Adapter's requirements.txt can also bump them)"
    pip install `
        torch==$TorchVersion `
        torchvision==$TorchVisionVersion `
        torchaudio==$TorchAudioVersion `
        --index-url $CudaIndex `
        --force-reinstall --no-deps

    Write-Host "  verifying torch/torchvision/torchaudio versions match and CUDA is visible:"
    python -c "import torch, torchvision, torchaudio; print(f'torch={torch.__version__} torchvision={torchvision.__version__} torchaudio={torchaudio.__version__}'); print(f'cuda available: {torch.cuda.is_available()}')"

    deactivate

    # ------------------------------------------------------------------------
    Write-Step "5/8 Download SD1.5 checkpoint + ControlNet lineart model"
    # ------------------------------------------------------------------------
    if (-not $SkipModelDownload) {
        Test-CurlAvailable

        $CheckpointsDir = Join-Path $ComfyDir "models\checkpoints"
        $ControlNetDir = Join-Path $ComfyDir "models\controlnet"
        New-Item -ItemType Directory -Force -Path $CheckpointsDir | Out-Null
        New-Item -ItemType Directory -Force -Path $ControlNetDir | Out-Null

        # ~4.3GB checkpoint. Filename MUST match cartoon_workflow.json's ckpt_name.
        Get-LargeFile -Url $CheckpointUrl -OutFile (Join-Path $CheckpointsDir $CheckpointName) -MinBytes 3500000000

        # ~1.4GB ControlNet lineart model.
        Get-LargeFile -Url $ControlNetUrl -OutFile (Join-Path $ControlNetDir $ControlNetName) -MinBytes 1000000000

        Write-Host "  verifying checkpoint filename matches workflow JSON..."
        $WorkflowPath = Join-Path $BackendDir "workflows\cartoon_workflow.json"
        $workflowJson = Get-Content $WorkflowPath -Raw | ConvertFrom-Json
        $expectedCkpt = $workflowJson.'4'.inputs.ckpt_name
        if ($expectedCkpt -ne $CheckpointName) {
            Write-Warning "Workflow JSON expects ckpt_name '$expectedCkpt' but this script downloaded '$CheckpointName'. Update one to match the other before running ComfyUI."
        } else {
            Write-Host "  OK: workflow JSON ckpt_name matches downloaded file ($CheckpointName)" -ForegroundColor Green
        }
    } else {
        Write-Host "  -SkipModelDownload set, skipping (download manually into ComfyUI\models\checkpoints and \controlnet)" -ForegroundColor Yellow
    }

    # ------------------------------------------------------------------------
    Write-Step "6/8 IP-Adapter face-conditioning models (CLIP vision + IP-Adapter face)"
    # ------------------------------------------------------------------------
    if (-not $SkipIPAdapter) {
        if (-not $SkipModelDownload) {
            Test-CurlAvailable

            $ClipVisionDir = Join-Path $ComfyDir "models\clip_vision"
            $IPAdapterModelsDir = Join-Path $ComfyDir "models\ipadapter"
            New-Item -ItemType Directory -Force -Path $ClipVisionDir | Out-Null
            New-Item -ItemType Directory -Force -Path $IPAdapterModelsDir | Out-Null

            # ~2.5GB CLIP vision encoder. Downloaded straight to the RENAMED
            # filename ($ClipVisionName) -- HF serves this as the generic
            # "model.safetensors", but ComfyUI_IPAdapter_plus's community
            # convention (and our workflow JSON's CLIPVisionLoader node)
            # expects it named CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors.
            Get-LargeFile -Url $ClipVisionUrl -OutFile (Join-Path $ClipVisionDir $ClipVisionName) -MinBytes 2000000000

            # ~98MB IP-Adapter "plus face" model (SD1.5).
            Get-LargeFile -Url $IPAdapterFaceUrl -OutFile (Join-Path $IPAdapterModelsDir $IPAdapterFaceName) -MinBytes 80000000

            Write-Host "  verifying IP-Adapter filenames match workflow JSON..."
            $workflowJson2 = Get-Content (Join-Path $BackendDir "workflows\cartoon_workflow.json") -Raw | ConvertFrom-Json
            $expectedClipVision = $workflowJson2.'15'.inputs.clip_name
            $expectedIPAdapterFile = $workflowJson2.'16'.inputs.ipadapter_file

            if ($expectedClipVision -ne $ClipVisionName) {
                Write-Warning "Workflow JSON expects clip_name '$expectedClipVision' but this script downloaded '$ClipVisionName'. Update one to match the other."
            } else {
                Write-Host "  OK: CLIP vision filename matches workflow JSON ($ClipVisionName)" -ForegroundColor Green
            }
            if ($expectedIPAdapterFile -ne $IPAdapterFaceName) {
                Write-Warning "Workflow JSON expects ipadapter_file '$expectedIPAdapterFile' but this script downloaded '$IPAdapterFaceName'. Update one to match the other."
            } else {
                Write-Host "  OK: IP-Adapter filename matches workflow JSON ($IPAdapterFaceName)" -ForegroundColor Green
            }
        } else {
            Write-Host "  -SkipModelDownload set, skipping IP-Adapter model downloads" -ForegroundColor Yellow
        }
    } else {
        Write-Host "  -SkipIPAdapter set, skipping IP-Adapter models entirely (Phase 1 denoise/ControlNet/seed tuning still works without this)" -ForegroundColor Yellow
    }

} else {
    Write-Step "3-6/8 Skipped (-SkipComfyUI set)"
    Write-Host "  Point backend\.env's COMFY_URL at your existing/remote ComfyUI instance instead." -ForegroundColor Yellow
}

# ============================================================================
Write-Step "7/8 Frontend (isolated node_modules, nothing global)"
# ============================================================================
$FrontendDir = Join-Path $RootDir "frontend"
Push-Location $FrontendDir
try {
    npm install
} finally {
    Pop-Location
}

if (-not (Test-Path (Join-Path $FrontendDir ".env"))) {
    Copy-Item (Join-Path $FrontendDir ".env.example") (Join-Path $FrontendDir ".env")
}
if (-not (Test-Path (Join-Path $BackendDir ".env"))) {
    Copy-Item (Join-Path $BackendDir ".env.example") (Join-Path $BackendDir ".env")
}

# ============================================================================
Write-Step "8/8 Done"
# ============================================================================
Write-Host ""
Write-Host "Setup complete. Start the three services in separate terminals:" -ForegroundColor Green
Write-Host ""
Write-Host "  1) ComfyUI:"
Write-Host "     cd ComfyUI; .\venv\Scripts\Activate.ps1; python main.py"
Write-Host ""
Write-Host "  2) Backend:"
Write-Host "     cd backend; .\venv\Scripts\Activate.ps1; uvicorn app.main:app --reload"
Write-Host ""
Write-Host "  3) Frontend:"
Write-Host "     cd frontend; npm run dev"
Write-Host ""
Write-Host "Then open the frontend URL (usually http://localhost:5173) in your browser." -ForegroundColor Green
Write-Host "If VRAM is tight with IP-Adapter added, try KSAMPLER_STEPS=15 in backend\.env" -ForegroundColor DarkGray
Write-Host "before dropping STYLIZE_MAX_EDGE from 512 to 448. See README.md for more." -ForegroundColor DarkGray
