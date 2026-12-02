# Crea el stack y espera hasta que todo responda. Requisito: aws sts get-caller-identity debe funcionar.
param([string]$Stack = 'anthonygala', [string]$Region = 'us-east-1', [string]$KeyName = 'vockey', [string]$InstanceProfile = 'LabInstanceProfile', [int]$MaxMin = 35)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    aws sts get-caller-identity --query Account --output text
    if ($LASTEXITCODE) { throw 'Sin credenciales AWS: pega las de AWS Details en ~/.aws/credentials' }
    $t0 = Get-Date
    aws cloudformation create-stack --stack-name $Stack --region $Region --template-body file://cloudformation.yaml --on-failure DO_NOTHING --parameters "ParameterKey=KeyName,ParameterValue=$KeyName" "ParameterKey=InstanceProfile,ParameterValue=$InstanceProfile"
    if ($LASTEXITCODE) { throw 'No se pudo crear el stack' }
    do {
        Start-Sleep 20
        $status = aws cloudformation describe-stacks --stack-name $Stack --region $Region --query 'Stacks[0].StackStatus' --output text
        Write-Host ('[{0:mm\:ss}] CloudFormation: {1}' -f ((Get-Date) - $t0), $status)
        if ($status -match 'FAILED|ROLLBACK') {
            aws cloudformation describe-stack-events --stack-name $Stack --region $Region --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" --output table
            throw "El stack fallo: $status"
        }
    } until ($status -eq 'CREATE_COMPLETE')
    $o = @{}
    (aws cloudformation describe-stacks --stack-name $Stack --region $Region --query 'Stacks[0].Outputs' --output json | ConvertFrom-Json) | ForEach-Object { $o[$_.OutputKey] = $_.OutputValue }
    $pending = [System.Collections.ArrayList]@('Frontend', 'PrometheusTargets', 'Grafana', 'SwaggerBackend1', 'SwaggerBackend2')
    while ($pending.Count) {
        foreach ($k in @($pending)) {
            try { Invoke-WebRequest $o[$k] -TimeoutSec 5 -UseBasicParsing | Out-Null; $pending.Remove($k); Write-Host ('[{0:mm\:ss}] OK {1}' -f ((Get-Date) - $t0), $k) -ForegroundColor Green } catch { }
        }
        if (((Get-Date) - $t0).TotalMinutes -gt $MaxMin) { throw "Aun no responde: $($pending -join ', '). Revisa /var/log/avsa-bootstrap.log en el master" }
        if ($pending.Count) { Start-Sleep 10 }
    }
    Write-Host ('TODO ARRIBA en {0:mm\:ss}' -f ((Get-Date) - $t0)) -ForegroundColor Green
    $o.GetEnumerator() | Sort-Object Name | Format-Table -AutoSize
} finally { Pop-Location }
