#!/usr/bin/env bash
# Build a minimal VSIX without pulling @vscode/vsce (works offline).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
VERSION="$(python3 -c 'import json;print(json.load(open("'"$ROOT"'/package.json"))["version"])')"
OUT="$ROOT/dist/spark-inline-$VERSION.vsix"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/extension/lib" "$ROOT/dist"
cp "$ROOT/package.json" "$ROOT/extension.js" "$ROOT/README.md" "$STAGE/extension/"
cp "$ROOT"/lib/*.js "$STAGE/extension/lib/"
cat > "$STAGE/extension.vsixmanifest" <<XML
<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Language="en-US" Id="spark-inline" Version="$VERSION" Publisher="badhope" />
    <DisplayName>Spark Inline Edit</DisplayName>
    <Description xml:space="preserve">选中代码用自然语言改；模型只给 diff，接受后才落盘。</Description>
    <Categories>Programming Languages,Other</Categories>
  </Metadata>
  <Installation>
    <InstallationTarget Id="Microsoft.VisualStudio.Code" />
  </Installation>
  <Dependencies />
  <Assets>
    <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true" />
  </Assets>
</PackageManifest>
XML
cat > "$STAGE/[Content_Types].xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="json" ContentType="application/json" />
  <Default Extension="js" ContentType="application/javascript" />
  <Default Extension="md" ContentType="text/markdown" />
  <Default Extension="vsixmanifest" ContentType="text/xml" />
</Types>
XML
( cd "$STAGE" && zip -q -r "$OUT" . )
echo "$OUT"
