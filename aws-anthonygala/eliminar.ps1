# Borra TODO el stack, incluidas las bases de datos (sin copia de seguridad).
param([string]$Stack = 'anthonygala', [string]$Region = 'us-east-1')
if ((Read-Host "Se borrara '$Stack' con sus datos. Escribe el nombre del stack para confirmar") -ne $Stack) { Write-Host 'Cancelado'; return }
aws cloudformation delete-stack --stack-name $Stack --region $Region
aws cloudformation wait stack-delete-complete --stack-name $Stack --region $Region
if ($LASTEXITCODE) { Write-Host 'No termino el borrado: revisa la consola' -ForegroundColor Red } else { Write-Host 'Eliminado' -ForegroundColor Green }
