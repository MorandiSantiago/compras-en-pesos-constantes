# Compara el modelo abierto en Power BI Desktop con el control de Python, por línea, artículo y proveedor.
# Antes: abrir powerbi/Compras.pbip y correr
#   python -m ajuste calcular --salida resultados
# -Actualizar pide además al modelo que recargue los datos.
param([switch]$Actualizar)
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot
$pbi = Get-Process PBIDesktop | Where-Object MainWindowTitle -like '*Compras*' | Select-Object -First 1
if (-not $pbi) { throw 'Abrí primero powerbi/Compras.pbip en Power BI Desktop.' }
$motor = Get-CimInstance Win32_Process -Filter "Name='msmdsrv.exe' AND ParentProcessId=$($pbi.Id)"
$puerto = (Get-NetTCPConnection -OwningProcess $motor.ProcessId -State Listen | Select-Object -First 1).LocalPort
$dll = Get-Item "$env:ProgramFiles\Microsoft.NET\ADOMD.NET\*\Microsoft.AnalysisServices.AdomdClient.dll" -ErrorAction Ignore | Select-Object -Last 1
if (-not $dll) { throw 'Falta ADOMD.NET, el cliente de Microsoft para consultar el modelo.' }
Add-Type -Path $dll.FullName
$cn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$puerto"
$cn.Open()
function Invoke-Dax($texto) {
    $c = $cn.CreateCommand(); $c.CommandText = $texto
    $r = $c.ExecuteReader()
    while ($r.Read()) {
        $fila = [ordered]@{}
        for ($i = 0; $i -lt $r.FieldCount; $i++) { $fila[($r.GetName($i) -replace '^.*\[|\]$', '')] = $r.GetValue($i) }
        [pscustomobject]$fila
    }
    $r.Close()
}
try {
    if ($Actualizar) {
        $base = (Invoke-Dax 'SELECT [CATALOG_NAME] FROM $SYSTEM.DBSCHEMA_CATALOGS')[0].CATALOG_NAME
        $c = $cn.CreateCommand()
        $c.CommandText = '{"refresh":{"type":"full","objects":[{"database":"' + $base + '"}]}}'
        $t = Measure-Command { [void]$c.ExecuteNonQuery() }
        "Actualización: {0:n1} s" -f $t.TotalSeconds
    }
    $fallas = 0
    # Compara una consulta con un CSV del control: textos iguales y números con la tolerancia indicada.
    function Compare-Control($nombre, $dax, $archivo, $claves, $textos, $numeros, $tolerancia) {
        $control = @{}
        Import-Csv (Join-Path $raiz "resultados/$archivo") | ForEach-Object { $f = $_; $control[($claves | ForEach-Object { $f.$_ }) -join '|'] = $f }
        $modelo = @(Invoke-Dax $dax)
        $distintas = @($modelo | Where-Object {
            $m = $_; $c = $control[($claves | ForEach-Object { $m.$_ }) -join '|']
            -not $c -or
            @($textos | Where-Object { $c.$_ -ne $m.$_ }).Count -or
            @($numeros | Where-Object {
                if ($c.$_ -eq '' -or $m.$_ -is [DBNull]) { -not ($c.$_ -eq '' -and $m.$_ -is [DBNull]) }
                else { [math]::Abs([double]::Parse($c.$_, [cultureinfo]::InvariantCulture) - [double]$m.$_) -gt $tolerancia }
            }).Count
        })
        Write-Host "${nombre}: Power BI $($modelo.Count) | control $($control.Count) | distintas $($distintas.Count)"
        if ($distintas.Count) { $distintas | Select-Object -First 10 | Format-Table -AutoSize | Out-Host }
        if ($distintas.Count -or $modelo.Count -ne $control.Count) { $script:fallas++ }
    }
    Compare-Control 'Líneas' 'EVALUATE SELECTCOLUMNS(Compras, "id_linea", Compras[id_linea], "marca", Compras[marca], "periodo", Compras[periodo], "importe", Compras[importe], "importe_constante", Compras[importe_constante], "importe_usd", Compras[importe_usd])' `
        'lineas.csv' @('id_linea') @('marca', 'periodo') @('importe', 'importe_constante', 'importe_usd') 0.000001
    Compare-Control 'Artículos' 'EVALUATE FILTER(SELECTCOLUMNS(SUMMARIZE(Compras, Compras[cuit_proveedor], Compras[articulo]), "cuit_proveedor", Compras[cuit_proveedor], "articulo", Compras[articulo], "nominal", [Aumento nominal], "real", [Aumento real]), NOT ISBLANK([real]))' `
        'articulos.csv' @('cuit_proveedor', 'articulo') @() @('nominal', 'real') 0.00000002
    Compare-Control 'Proveedores' 'EVALUATE SELECTCOLUMNS(Proveedores, "cuit_proveedor", Proveedores[cuit_proveedor], "nominal", [Aumento nominal], "real", [Aumento real], "gasto", [Aumento del gasto], "clase", SWITCH([Clasificación], "Por encima", "POR_ENCIMA", "Por debajo", "POR_DEBAJO", "En línea", "EN_LINEA", "SIN_COMPARACION"))' `
        'proveedores.csv' @('cuit_proveedor') @('clase') @('nominal', 'real', 'gasto') 0.00000002
    Compare-Control 'Sobrecosto' 'EVALUATE SELECTCOLUMNS(Proveedores, "cuit_proveedor", Proveedores[cuit_proveedor], "sobrecosto", [Sobrecosto real])' `
        'proveedores.csv' @('cuit_proveedor') @() @('sobrecosto') 0.01
    'Totales:'
    Invoke-Dax 'EVALUATE ROW("Nominal", [Aumento nominal], "Real", [Aumento real], "Gasto", [Aumento del gasto], "Por encima", [Proveedores por encima], "Sobrecosto de esos", [Sobrecosto de los que están por encima], "Mes base", [Mes base], "Sin índice", [Líneas sin índice])' | Format-List
    if ($fallas) { exit 1 }
}
finally { $cn.Close() }
