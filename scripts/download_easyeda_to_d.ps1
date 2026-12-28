#Requires -Version 5.1
<#
  BadEject EasyEDA v2 MCP Rebuild Instruction & v1 Reference Downloader
  Downloads the rebuild instruction plus ALL original v1 EasyEDA/KiCad/firmware
  reference files into D:\AI\PCB1\BadEject
#>

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRawBase = 'https://raw.githubusercontent.com/SFWWWW/BadEject/main'
$TargetRoot  = 'D:\AI\PCB1\BadEject'
$OutputDir   = Join-Path $TargetRoot 'v2_mcp_output'

$Files = @(
    @{ Remote = 'hardware/easyeda/EASYEDA_MCP_REBUILD_INSTRUCTION.md'; Local = 'EASYEDA_MCP_REBUILD_INSTRUCTION.md' }
    @{ Remote = 'hardware/easyeda/README.md';                          Local = 'README.md' }
    @{ Remote = 'firmware/ejector_esp32s3/include/pin_config.h';       Local = 'reference_v1\pin_config.h' }
    @{ Remote = 'hardware/easyeda/BadEject_Carrier_v1.epro';           Local = 'reference_v1\BadEject_Carrier_v1.epro' }
    @{ Remote = 'hardware/easyeda/bom_jlcpcb.csv';                     Local = 'reference_v1\bom_jlcpcb.csv' }
    @{ Remote = 'hardware/easyeda/cpl_jlcpcb.csv';                     Local = 'reference_v1\cpl_jlcpcb.csv' }
    @{ Remote = 'hardware/easyeda/badeject_easyeda_schematic.png';     Local = 'reference_v1\badeject_easyeda_schematic.png' }
    @{ Remote = 'hardware/easyeda/badeject_easyeda_pcb.png';           Local = 'reference_v1\badeject_easyeda_pcb.png' }
    @{ Remote = 'hardware/carrier_pcb_phase1/badeject_schematic_block.png'; Local = 'reference_v1\badeject_schematic_block.png' }
    @{ Remote = 'hardware/easyeda/std_edition/BadEject_Carrier_v1_SCH_Std.json';   Local = 'reference_v1\std_edition\BadEject_Carrier_v1_SCH_Std.json' }
    @{ Remote = 'hardware/easyeda/std_edition/BadEject_Carrier_v1_PCB_Std.json';   Local = 'reference_v1\std_edition\BadEject_Carrier_v1_PCB_Std.json' }
    @{ Remote = 'hardware/easyeda/std_edition/BadEject_Carrier_v1_EasyEDA_Std.zip'; Local = 'reference_v1\std_edition\BadEject_Carrier_v1_EasyEDA_Std.zip' }
    @{ Remote = 'hardware/carrier_pcb_phase1/badeject_carrier_v1.kicad_pro'; Local = 'reference_v1\kicad\badeject_carrier_v1.kicad_pro' }
    @{ Remote = 'hardware/carrier_pcb_phase1/badeject_carrier_v1.kicad_sch'; Local = 'reference_v1\kicad\badeject_carrier_v1.kicad_sch' }
    @{ Remote = 'hardware/carrier_pcb_phase1/badeject_carrier_v1.kicad_pcb'; Local = 'reference_v1\kicad\badeject_carrier_v1.kicad_pcb' }
)

Write-Host '============================================================' -ForegroundColor Cyan
Write-Host '  BadEject EasyEDA v2 MCP 指令书与 v1 参考文件一键下载脚本' -ForegroundColor Cyan
Write-Host "  目标目录: $TargetRoot" -ForegroundColor Cyan
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host ''

New-Item -ItemType Directory -Path $TargetRoot -Force | Out-Null
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

$HasCurl = $null -ne (Get-Command curl.exe -ErrorAction SilentlyContinue)
$FailList = New-Object System.Collections.Generic.List[string]

foreach ($item in $Files) {
    $Url = "$RepoRawBase/$($item.Remote)"
    $Dst = Join-Path $TargetRoot $item.Local
    $Parent = Split-Path -Parent $Dst
    if (-not (Test-Path $Parent)) {
        New-Item -ItemType Directory -Path $Parent -Force | Out-Null
    }

    Write-Host "[下载] $Dst"
    $Ok = $false

    if ($HasCurl) {
        & curl.exe -fL --retry 3 --connect-timeout 15 -sS -o "$Dst" "$Url"
        if ($LASTEXITCODE -eq 0 -and (Test-Path $Dst) -and ((Get-Item $Dst).Length -gt 0)) {
            $Ok = $true
        } else {
            Write-Host '  [重试] curl.exe 失败，回退到 Invoke-WebRequest...' -ForegroundColor Yellow
        }
    }

    if (-not $Ok) {
        try {
            Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 -Uri $Url -OutFile $Dst
            if ((Test-Path $Dst) -and ((Get-Item $Dst).Length -gt 0)) {
                $Ok = $true
            }
        } catch {
            Write-Host "  [异常] $($_.Exception.Message)" -ForegroundColor Red
        }
    }

    if ($Ok) {
        $Size = (Get-Item $Dst).Length
        Write-Host "  [校验] OK ($Size bytes)" -ForegroundColor Green
    } else {
        Write-Host "  [失败] 无法下载或文件为空: $($item.Remote)" -ForegroundColor Red
        $FailList.Add($item.Remote)
    }
}

Write-Host ''
Write-Host '============================================================' -ForegroundColor Cyan
if ($FailList.Count -eq 0) {
    Write-Host "[完成] 全部 $($Files.Count) 个文件已下载并校验通过！" -ForegroundColor Green
    Write-Host "       指令书: $TargetRoot\EASYEDA_MCP_REBUILD_INSTRUCTION.md" -ForegroundColor Green
    Write-Host "       参考目录: $TargetRoot\reference_v1" -ForegroundColor Green
    Write-Host "       MCP 输出目录: $OutputDir" -ForegroundColor Green
    Write-Host '============================================================' -ForegroundColor Cyan
    Start-Process explorer.exe $TargetRoot
    exit 0
} else {
    Write-Host "[警告] 共 $($FailList.Count) 个文件失败，请检查网络或代理后重试：" -ForegroundColor Red
    foreach ($f in $FailList) {
        Write-Host "       - $f" -ForegroundColor Red
    }
    Write-Host '============================================================' -ForegroundColor Cyan
    exit 1
}
