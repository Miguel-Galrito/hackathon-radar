<#
.SYNOPSIS
  Plano B da Fase 5 (D64): o pipeline diário no PC do Miguel, em vez do GitHub Actions.

.DESCRIPTION
  Para usar se as fontes bloquearem os IPs do GitHub (a página de saúde mostra-o:
  HTTP 403/429 ou 0 itens só no Actions). Corre o mesmo que o daily.yml, mas com a
  base local (out/radar.db, privada, fora do git):

    ingest (Go, no WSL) → extração → Sheet → página + saúde → (opcional) publicar

  Com -Publish, a pasta out/site vai para o ramo gh-pages (só a página pública e a
  de saúde, que já são públicas) e faz push. Antes disso, uma vez:
    1. Settings → Pages → Source: "Deploy from a branch", ramo gh-pages, pasta /.
    2. Desligar o cron do Actions, para não haver duas bases: gh workflow disable daily.yml
  O -Publish ainda não foi experimentado [?]: na primeira vez, corre-o à mão e vê o push.

  Agendar todos os dias às 07:30 (uma vez, numa PowerShell normal):
    $a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + (Resolve-Path scripts\plano-b.ps1) + '" -Publish')
    $t = New-ScheduledTaskTrigger -Daily -At 07:30
    $s = New-ScheduledTaskSettingsSet -StartWhenAvailable
    Register-ScheduledTask -TaskName "hackathon-radar-diario" -Action $a -Trigger $t -Settings $s
  O -StartWhenAvailable corre a tarefa quando o PC liga, se às 07:30 estava desligado.
  Para parar: Unregister-ScheduledTask -TaskName "hackathon-radar-diario"

  O registo de cada corrida fica em out\plano-b.log.

  Segredos: os mesmos do uso local (o .env na raiz, o perfil.yaml e o token do Kaggle
  em %USERPROFILE%\.kaggle). Este script não lê nem imprime nenhum.

.EXAMPLE
  # Só a página e a saúde a partir de uma base que já existe (sem rede):
  .\scripts\plano-b.ps1 -Db out\f5-saude.db -Out out\f5-site -SkipIngest -SkipExtract -SkipSheet
#>
param(
    [string]$Db = "out\radar.db",
    [string]$Out = "out\site",
    [switch]$SkipIngest,
    [switch]$SkipExtract,
    [switch]$SkipSheet,
    [switch]$Publish
)

# "Continue" e não "Stop": no PowerShell 5.1, o stderr de um programa redirecionado
# vira um erro e pararia o script. Cada passo é julgado pelo código de saída.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
function Resolve-RadarPath([string]$Path) {
    if ([IO.Path]::IsPathRooted($Path)) { return $Path }
    return Join-Path $root $Path
}
$dbPath = Resolve-RadarPath $Db
$outPath = Resolve-RadarPath $Out
$failed = @()
New-Item -ItemType Directory -Force (Join-Path $root "out") | Out-Null
Start-Transcript -Path (Join-Path $root "out\plano-b.log") -Append | Out-Null

function Invoke-Step([string]$Name, [scriptblock]$Body) {
    Write-Host "== $Name"
    & $Body
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "$Name terminou com o código $LASTEXITCODE"
        $script:failed += $Name
    }
}

if (-not $SkipIngest) {
    # O Go só existe no WSL. O token do Kaggle fica onde já está (D60).
    $kaggle = (wsl.exe -e wslpath -a "$env:USERPROFILE\.kaggle").Trim()
    $wslDb = (wsl.exe -e wslpath -a $dbPath).Trim()
    Invoke-Step "ingest" {
        wsl.exe --cd "$root" -e bash -ic "KAGGLE_CONFIG_DIR='$kaggle' go run ./go/cmd/radar ingest --db '$wslDb'"
    }
}
if (-not (Test-Path $dbPath)) {
    Write-Warning "a base $dbPath não existe"
    Stop-Transcript | Out-Null
    exit 1
}

Push-Location (Join-Path $root "py")
try {
    if (-not $SkipExtract) {
        Invoke-Step "extração" { uv run radar-py extract --db "$dbPath" }
    }
    if (-not $SkipSheet) {
        Invoke-Step "sheet" { uv run radar-py sheet --db "$dbPath" }
    }
    # A página pública e a de saúde (saude.html) saem do mesmo comando.
    Invoke-Step "página" { uv run radar-py site --db "$dbPath" --out "$outPath" }
}
finally {
    Pop-Location
}

if ($Publish) {
    if ($failed -contains "página") {
        Write-Warning "a página falhou; não se publica"
        Stop-Transcript | Out-Null
        exit 1
    }
    $pub = Join-Path $root "out\gh-pages"
    if (-not (Test-Path $pub)) {
        git -C $root fetch origin gh-pages 2>$null
        if ($LASTEXITCODE -eq 0) { git -C $root worktree add $pub gh-pages }
        else { git -C $root worktree add --orphan -b gh-pages $pub }
    }
    git -C $pub pull --ff-only 2>$null
    Get-ChildItem $pub -Force | Where-Object { $_.Name -ne ".git" } | Remove-Item -Recurse -Force
    Get-ChildItem $outPath -Force | Copy-Item -Destination $pub -Recurse -Force
    git -C $pub add -A
    git -C $pub diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git -C $pub commit -m "Página de $(Get-Date -Format yyyy-MM-dd) (plano B, D64)"
        git -C $pub push origin gh-pages
    }
    else {
        Write-Host "a página não mudou; nada a publicar"
    }
}

Stop-Transcript | Out-Null
if ($failed.Count -gt 0) {
    Write-Warning ("passos com falha: " + ($failed -join ", ") + ". Vê $Out\saude.html.")
    exit 1
}
