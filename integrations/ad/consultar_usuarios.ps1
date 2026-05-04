param(
    [Parameter(Mandatory = $false)]
    [string]$UsuariosJson,

    [Parameter(Mandatory = $false)]
    [string]$UsuariosBase64,

    [Parameter(Mandatory = $false)]
    [string]$AdServer = "",

    [Parameter(Mandatory = $false)]
    [string]$VpnGroup = "Printi_Acesso"
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$grupoVpn = $VpnGroup
$adArgs = @{}
if (-not [string]::IsNullOrWhiteSpace($AdServer)) {
    $adArgs["Server"] = $AdServer
}

function New-ErrorPayload {
    param(
        [string]$UsuarioAd,
        [string]$Message
    )

    return @{
        success = $false
        usuario_ad = $UsuarioAd
        user_found = $false
        ad_status = "ERRO"
        vpn_status = "NP"
        is_enabled = $false
        is_in_printi_acesso = $false
        already_in_desired_state = $false
        message = $Message
    }
}

function Get-UsuariosPayload {
    if (-not [string]::IsNullOrWhiteSpace($UsuariosBase64)) {
        $json = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($UsuariosBase64))
        return [string[]]($json | ConvertFrom-Json)
    }

    if (-not [string]::IsNullOrWhiteSpace($UsuariosJson)) {
        return [string[]]($UsuariosJson | ConvertFrom-Json)
    }

    throw "Nenhum payload de usuarios foi informado."
}

try {
    $usuarios = Get-UsuariosPayload
    Import-Module ActiveDirectory
    $results = New-Object System.Collections.Generic.List[object]

    foreach ($usuario in $usuarios) {
        $usuarioAd = [string]$usuario
        if ([string]::IsNullOrWhiteSpace($usuarioAd)) {
            $results.Add((New-ErrorPayload -UsuarioAd $usuarioAd -Message "Usuario AD vazio."))
            continue
        }

        try {
            $user = Get-ADUser -Identity $usuarioAd -Properties SamAccountName, Enabled, MemberOf @adArgs
            if (-not $user) {
                throw "Usuario nao encontrado no AD"
            }

            $isInPrintiAcesso = $false
            $groups = @(
                $user.MemberOf |
                ForEach-Object {
                    if ($_ -match '^CN=([^,]+)') {
                        $matches[1]
                    }
                }
            )
            if ($groups -contains $grupoVpn) {
                $isInPrintiAcesso = $true
            }

            $adStatus = if ([bool]$user.Enabled) { "LIBERADO" } else { "BLOQUEADO" }
            $vpnStatus = if ($isInPrintiAcesso) { if ([bool]$user.Enabled) { "LIBERADA" } else { "BLOQUEADA" } } else { "NP" }

            $results.Add(@{
                success = $true
                usuario_ad = $user.SamAccountName
                user_found = $true
                ad_status = $adStatus
                vpn_status = $vpnStatus
                is_enabled = [bool]$user.Enabled
                is_in_printi_acesso = $isInPrintiAcesso
                already_in_desired_state = $false
                message = "Consulta AD em lote realizada com sucesso"
            })
        }
        catch {
            $results.Add((New-ErrorPayload -UsuarioAd $usuarioAd -Message $_.Exception.Message))
        }
    }

    $results | ConvertTo-Json -Compress
}
catch {
    @(
        (New-ErrorPayload -UsuarioAd "" -Message $_.Exception.Message)
    ) | ConvertTo-Json -Compress
}
