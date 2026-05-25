$version = "1.0.0"

Write-Host "Building project version: $version..."

New-Item -ItemType Directory -Path "build" -Force
Compress-Archive -Path "AutoFuz.py", "LICENSE", "README.md" -DestinationPath "build\AutoFuz-$version.zip" -Force

Write-Host "Finished building project!"