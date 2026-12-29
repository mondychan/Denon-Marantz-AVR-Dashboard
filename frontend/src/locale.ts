const cs:Record<string,string>={
  'Favorite apps':'Oblíbené aplikace','Launch':'Spustit',
  'Compact remote':'Kompaktní ovladač','Close':'Zavřít',
  'Controls':'Ovládání','Speakers':'Reproduktory','Audio':'Zvuk','Audio / EQ':'Zvuk / EQ',
  'Main Zone':'Hlavní zóna','Zone 2':'Zóna 2','Zones 2 / 3':'Zóny 2 / 3',
  'Remote':'Ovladač','Screen':'Obraz','Apps':'Aplikace','Input Source':'Zdroj signálu',
  'Customize inputs':'Upravit vstupy','Connected':'Připojeno','Disconnected':'Odpojeno',
  'Mute':'Ztlumit','Unmute':'Obnovit zvuk','Settings & system health':'Nastavení a stav systému',
  'Start page':'Úvodní stránka','Key repeat':'Opakování tlačítek','Haptics':'Vibrace',
  'Refresh':'Obnovit','Export local settings':'Export nastavení','Restore':'Obnovit ze souboru',
  'TV profiles & diagnostics':'Profily TV a diagnostika','Run diagnostics':'Spustit diagnostiku',
  'Reconnect':'Znovu připojit','Wake TV':'Probudit TV','Open Google Play':'Otevřít Google Play',
  'Edit quick keys':'Upravit rychlá tlačítka','Add a key':'Přidat tlačítko','Hide':'Skrýt',
  'Rename':'Přejmenovat','Remove':'Odebrat','Remote only':'Pouze Remote','ADB only':'Pouze ADB',
  'Receiver options':'Možnosti receiveru','Audio profiles':'Zvukové profily',
  'Signal, HDMI & speaker configuration':'Signál, HDMI a reproduktory','Read receiver':'Načíst z receiveru',
  'Receiver limits & polling':'Limity receiveru a intervaly dotazů','Save settings':'Uložit nastavení',
  'Speaker Levels':'Úrovně reproduktorů','Reset All':'Vynulovat vše','Reset':'Vynulovat',
  'Paste':'Vložit','Save current':'Uložit aktuální','Restore previous':'Vrátit předchozí'
}
export const language=typeof window!=='undefined'&&window.localStorage.language==='cs'?'cs':'en'
if(typeof document!=='undefined')document.documentElement.lang=language
export function t(label:string){return language==='cs'?cs[label]??label:label}
