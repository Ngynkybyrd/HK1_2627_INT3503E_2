# Script kiểm thử 4 lớp bảo vệ của Bai2_Security bằng curl thật trên HTTPS (self-signed).
$ErrorActionPreference = "Stop"
$BaseUrl = "https://127.0.0.1:5002"

Write-Output "=========================================================="
Write-Output "BAI 2 - KIEM THU 4 LOP BAO VE BANG CURL (HTTPS)"
Write-Output "=========================================================="

Write-Output "`n[1] LOP 4 (JWT) - Goi POST /api/items KHONG co token (ky vong: 401)"
'{"name":"book"}' | curl.exe -s -k -i -X POST "$BaseUrl/api/items" `
  -H "Content-Type: application/json" `
  --data-binary '@-'

Write-Output "`n`n[2] LOP 4 (JWT) - Goi POST /api/items voi token SAI chu ky (ky vong: 401)"
'{"name":"book"}' | curl.exe -s -k -i -X POST "$BaseUrl/api/items" `
  -H "Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIiwiZXhwIjo5OTk5OTk5OTk5fQ.invalid-signature" `
  -H "Content-Type: application/json" `
  --data-binary '@-'

Write-Output "`n`n[3] DANG NHAP lay JWT hop le (Alice & Bob)"
$aliceLogin = '{"email":"alice@example.edu","password":"AlicePass#2026"}' | curl.exe -s -k -X POST "$BaseUrl/api/auth/login" `
  -H "Content-Type: application/json" `
  --data-binary '@-' | ConvertFrom-Json
$aliceToken = $aliceLogin.access_token
Write-Output "Alice token OK (prefix): $($aliceToken.Substring(0, 32))..."

$bobLogin = '{"email":"bob@example.edu","password":"BobPass#2026"}' | curl.exe -s -k -X POST "$BaseUrl/api/auth/login" `
  -H "Content-Type: application/json" `
  --data-binary '@-' | ConvertFrom-Json
$bobToken = $bobLogin.access_token
Write-Output "Bob token OK (prefix):   $($bobToken.Substring(0, 32))..."

Write-Output "`n[4] LOP 2 (Talisman Security Headers) - GET /api/me (ky vong: 200 + HSTS, CSP, nosniff, DENY, no-store)"
curl.exe -s -k -i "$BaseUrl/api/me" `
  -H "Authorization: Bearer $aliceToken"

Write-Output "`n`n[5] LOP 4 (Input Validation & Anti Mass-Assignment) - POST /api/items du lieu sai (ky vong: 400)"
'{"name":"","price":-10,"owner_id":999}' | curl.exe -s -k -i -X POST "$BaseUrl/api/items" `
  -H "Authorization: Bearer $aliceToken" `
  -H "Content-Type: application/json" `
  --data-binary '@-'

Write-Output "`n`n[6] CRUD hop le - POST /api/items voi token + JSON hop le (ky vong: 201)"
'{"name":"Designing APIs","quantity":2,"price":180000}' | curl.exe -s -k -i -X POST "$BaseUrl/api/items" `
  -H "Authorization: Bearer $aliceToken" `
  -H "Content-Type: application/json" `
  --data-binary '@-'

Write-Output "`n`n[7] CHONG BOLA (OWASP API1) - Bob thu doc item #1 cua Alice (ky vong: 403)"
curl.exe -s -k -i "$BaseUrl/api/items/1" `
  -H "Authorization: Bearer $bobToken"

Write-Output "`n`n[8] LOP 3 (Rate Limit) - Gui lien tiep POST /api/items vuot 10 req/phut (ky vong: 201 -> 429 + Retry-After)"
for ($i = 3; $i -le 11; $i++) {
    $payload = "{`"name`":`"Item $i`",`"quantity`":1,`"price`":10000}"
    $status = $payload | curl.exe -s -k -o NUL -w "%{http_code}" -X POST "$BaseUrl/api/items" `
      -H "Authorization: Bearer $aliceToken" `
      -H "Content-Type: application/json" `
      --data-binary '@-'
    Write-Output "  Request #$i (Alice) -> HTTP $status"
}

Write-Output "`nChi tiet response khi bi chan rate-limit (request #12):"
'{"name":"Item 12","quantity":1,"price":10000}' | curl.exe -s -k -i -X POST "$BaseUrl/api/items" `
  -H "Authorization: Bearer $aliceToken" `
  -H "Content-Type: application/json" `
  --data-binary '@-'
Write-Output ""
