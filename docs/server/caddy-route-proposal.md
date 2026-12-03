# Vorschlag: Caddy-Route für den TollGate-Server (zur Abstimmung mit 4AllPass)

Stand 2026-12-03. **Nichts davon ist installiert.** Das Caddyfile (`/opt/4allpass/Caddyfile`, im Container `/etc/caddy/Caddyfile`) gehört dem 4AllPass-Stack und ist für den Benutzer `daniel` nicht lesbar; die Änderung braucht root bzw. den 4AllPass-Eigentümer.

## Zielbild
Wie beim ThreadDesk-Server: TLS endet im Caddy-Container, Weiterleitung an die Docker-Bridge `172.18.0.1`. TollGate bekommt einen **Pfad-Präfix** auf der bestehenden Adresse (`https://v2202608211799501333.goodsrv.de:8443/tollgate/…`), damit kein neuer Name/DNS nötig ist.

```caddyfile
# additiver Block im bestehenden :8443-Site-Block, VOR einem evtl. Catch-all
handle_path /tollgate/* {
    reverse_proxy 172.18.0.1:8788
}
```
`handle_path` entfernt den Präfix, der Server sieht `/v1/…`. `server_url` im Client: `https://v2202608211799501333.goodsrv.de:8443/tollgate`.

## Voraussetzungen / Schritte (je nach Freigabe)
1. **Server-Bindung ändern:** `tollgate-server` von `127.0.0.1:8788` auf `172.18.0.1:8788` (Unit-Vorlage `tollgate-server.service` zeigt das bereits). Erreichbar dann nur aus der Docker-Bridge und dem Host, nicht öffentlich.
2. **Caddy:** Sicherung des Caddyfiles, Block einfügen, `caddy validate`, `caddy reload` (kein Neustart des Containers).
3. **Test von außen:** `curl https://…:8443/tollgate/v1/health` → `{"ok":true,"schema":1}`; ohne Token `/v1/providers` → 401; danach `scripts/g01_live_chain.py` bzw. erster echter Client-Abgleich von einem anderen Gerät (`provider_sync.json` mit https-URL).
4. **Rückfall:** Block entfernen, `caddy reload`; Server zurück auf 127.0.0.1.

## Zu klären mit dem 4AllPass-Eigentümer
- Existiert im :8443-Block schon ein Catch-all, der `/tollgate/*` abfangen würde?
- Stabilität der Bridge-Adresse `172.18.0.1` (ThreadDesk setzt sie bereits voraus).
- Zugriffsbegrenzung auf Caddy-Ebene (IP-Filter) gewünscht? TollGate selbst verlangt Token (reader/operator/admin), `/v1/health` ist offen und liefert nur `ok` und Schema.
- TLS-Zertifikat: das bestehende des :8443-Hosts genügt.
