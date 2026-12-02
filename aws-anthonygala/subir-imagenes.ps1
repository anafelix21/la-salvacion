# Construye y sube las 4 imagenes. Requisito: docker login -u anthonygala
param([string]$DockerUser = 'anthonygala', [string]$Tag = '2.0', [switch]$SoloSubir)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot)
try {
    $builds = [ordered]@{
        "$DockerUser/avsa-backend:$Tag"   = 'ASE251S4_T08-be'
        "$DockerUser/avsa-analytics:$Tag" = 'ASE251S4_T08_ba'
        "$DockerUser/avsa-frontend:$Tag"  = 'ASE251S4_T08-fe'
        "$DockerUser/avsa-db-init:$Tag"   = 'aws-anthonygala/db-init'
    }
    foreach ($image in $builds.Keys) {
        if (-not $SoloSubir) {
            docker build --platform linux/amd64 -t $image $builds[$image]
            if ($LASTEXITCODE) { throw "Fallo el build de $image" }
            if ($image -like '*avsa-frontend*') {
                docker tag $image avsa-frontend-base:local
                docker build --platform linux/amd64 -t $image --build-arg BASE=avsa-frontend-base:local -f aws-anthonygala/docker/frontend.Dockerfile aws-anthonygala/docker
                if ($LASTEXITCODE) { throw "Fallo el build de $image" }
            }
        }
        docker push $image
        if ($LASTEXITCODE) { throw "Fallo el push de $image. Ejecuta: docker login -u $DockerUser" }
    }
    Write-Host "LISTO: 4 imagenes en https://hub.docker.com/u/$DockerUser" -ForegroundColor Green
} finally { Pop-Location }
